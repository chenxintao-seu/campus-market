"""CampusTrade agent-service 入口。"""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import agent as agent_module
from . import chat_errors, idempotency, rate_limit
from . import session_api, session_store
from . import tools as tools_module
from .auth import AuthenticatedUser, get_current_user
from .session_store import init_db

logger = logging.getLogger(__name__)


#用 FastAPI 的 lifespan 在启动时调用 init_db()，再挂载路由。
@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    agent_module.start_agent()
    try:
        yield
    finally:
        agent_module.close_agent()
        rate_limit.close_client()
        idempotency.close_client()


app = FastAPI(title="CampusTrade Agent Service", version="0.1.0", lifespan=lifespan)
app.include_router(session_api.router)


@app.exception_handler(chat_errors.ChatApiError)
async def chat_api_error_handler(_: Request, exc: chat_errors.ChatApiError) -> JSONResponse:
    # 只给新路径（带 request_id）的错误加上 code；旧的 HTTPException 形状不动。
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
    )


class ChatRequest(BaseModel):
    conversation_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=2000)
    item_id: int | None = Field(default=None, ge=1)
    # Day 13：可选。不传或 null 时完全走旧契约。
    request_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=idempotency.REQUEST_ID_PATTERN,
    )


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "agent-service",
        "message": "CampusTrade agent-service is running",
    }


def _friendly_error(err: Exception) -> str:
    # 旧路径继续返回这句中文文字（HTTP 200）；新路径使用 classify_model_error 的 code。
    return chat_errors.classify_model_error(err).detail


def _empty_evidence_answer(answer: str) -> dict:
    return {"answer": answer, "tool_trace": [], "sources": [], "items": []}


def _chat_core(
    req: ChatRequest,
    user_id: int,
    msg: str,
    structured_errors: bool,
) -> dict:
    """原有 chat 主体：归属校验、取页面上下文、调用图、汇总本轮证据。"""
    if session_store.get_conversation(user_id, req.conversation_id) is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    page_context = None
    if req.item_id is not None:
        try:
            page_item = tools_module.fetch_public_item(req.item_id)
        except tools_module.PublicItemNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except tools_module.PublicItemError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        page_context = tools_module.build_page_context(page_item)

    if not msg:
        return _empty_evidence_answer("请先输入要咨询的问题。")

    thread_config = {"configurable": {"thread_id": req.conversation_id}}
    previous_count = 0
    invoke_kwargs = {}
    if page_context:
        invoke_kwargs["context"] = {"page_context": page_context}
    try:
        with agent_module.chat_lock:
            graph = agent_module.get_agent()
            before = graph.get_state(thread_config)
            previous_count = len((before.values or {}).get("messages", []))
            result = graph.invoke(
                {"messages": [{"role": "user", "content": msg}]},
                thread_config,
                **invoke_kwargs,
            )
    except Exception as exc:
        if structured_errors:
            info = chat_errors.classify_model_error(exc)
            raise chat_errors.ChatApiError(info.status_code, info.code, info.detail) from None
        # 旧客户端：完全保留原来的 200 + 文字答案形状。
        return _empty_evidence_answer(_friendly_error(exc))

    # 启用 checkpointer 后 result 是整条线程；只截取本轮新增消息来生成 tool_trace。
    new_messages = result.get("messages", [])[previous_count:]
    turn = agent_module.extract_turn_evidence(new_messages)
    session_store.touch_conversation(user_id, req.conversation_id)
    return {
        "answer": turn["answer"] or "抱歉，没有生成回复。",
        "tool_trace": turn["tool_trace"],
        "sources": turn["sources"],
        "items": turn["items"],
    }


@app.post("/api/agent/chat")
def chat(
    req: ChatRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    # JWT 验签成功之后、任何会话/商品/模型处理之前：只按验签后的 user_id 计数。
    rate_limit.enforce_chat_rate_limit(current_user.user_id)
    msg = req.message.strip()
    request_id = req.request_id
    claim_id: str | None = None

    if request_id is not None:
        fingerprint = idempotency.payload_fingerprint(
            conversation_id=req.conversation_id,
            message=msg,
            item_id=req.item_id,
        )
        try:
            decision = idempotency.begin(current_user.user_id, request_id, fingerprint)
        except idempotency.IdempotencyUnavailable:
            raise chat_errors.ChatApiError(
                503,
                "IDEMPOTENCY_UNAVAILABLE",
                "幂等保护服务暂不可用，请稍后重试。",
            ) from None

        if decision.kind == "replay":
            if decision.result is None:
                raise chat_errors.ChatApiError(
                    503, "IDEMPOTENCY_UNAVAILABLE", "幂等保护服务暂不可用，请稍后重试。"
                )
            return decision.result
        if decision.kind == "pending":
            raise chat_errors.ChatApiError(
                409, "IDEMPOTENCY_IN_PROGRESS", "相同请求正在处理中，请稍后重试。"
            )
        if decision.kind == "conflict":
            raise chat_errors.ChatApiError(
                409,
                "IDEMPOTENCY_MISMATCH",
                "同一 request_id 已用于不同的请求内容，请重新发送。",
            )
        if decision.kind == "claimed":
            claim_id = decision.claim_id
        # fail_open 的 bypass 没有占位，直接继续；默认 fail_closed 不会走到这里。

    try:
        response = _chat_core(req, current_user.user_id, msg, request_id is not None)
    except Exception:
        if claim_id is not None:
            if not idempotency.release(current_user.user_id, request_id, claim_id):
                logger.warning("chat-idempotency RELEASE_NOT_SAVED claim expired or lost")
        raise

    if claim_id is not None:
        saved = idempotency.complete(current_user.user_id, request_id, claim_id, response)
        if not saved:
            logger.warning("chat-idempotency COMPLETE_NOT_SAVED claim expired or lost")
    return response
