"""CampusTrade agent-service 入口。"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import agent as agent_module
from . import rate_limit
from . import session_api, session_store
from . import tools as tools_module
from .auth import AuthenticatedUser, get_current_user
from .session_store import init_db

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


app = FastAPI(title="CampusTrade Agent Service", version="0.1.0", lifespan=lifespan)
app.include_router(session_api.router)


class ChatRequest(BaseModel):
    conversation_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=2000)
    item_id: int | None = Field(default=None, ge=1)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "agent-service",
        "message": "CampusTrade agent-service is running",
    }


def _friendly_error(err: Exception) -> str:
    try:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            NotFoundError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:
        return "服务暂时不可用，请稍后重试。"
    if isinstance(err, (AuthenticationError, PermissionDeniedError)):
        return "模型服务鉴权失败，请检查 .env 的 OPENAI_API_KEY 是否正确。"
    if isinstance(err, NotFoundError):
        return "模型名不正确，请检查 .env 的 OPENAI_MODEL。"
    if isinstance(err, APITimeoutError):
        return "模型响应超时，请稍后重试。"
    if isinstance(err, APIConnectionError):
        return "连不上模型服务，请检查网络和 .env 的 OPENAI_BASE_URL。"
    if isinstance(err, RateLimitError):
        return "模型服务限流或余额不足，请稍后重试或检查账户。"
    return "服务内部错误，请稍后重试。"


def _empty_evidence_answer(answer: str) -> dict:
    return {"answer": answer, "tool_trace": [], "sources": [], "items": []}


@app.post("/api/agent/chat")
def chat(
    req: ChatRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    # JWT 验签成功之后、任何会话/商品/模型处理之前：只按验签后的 user_id 计数。
    rate_limit.enforce_chat_rate_limit(current_user.user_id)
    msg = req.message.strip()
    if session_store.get_conversation(current_user.user_id, req.conversation_id) is None:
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
    except Exception as e:
        return _empty_evidence_answer(_friendly_error(e))

    # 启用 checkpointer 后 result 是整条线程；只截取本轮新增消息来生成 tool_trace。
    new_messages = result.get("messages", [])[previous_count:]
    turn = agent_module.extract_turn_evidence(new_messages)
    session_store.touch_conversation(current_user.user_id, req.conversation_id)
    return {
        "answer": turn["answer"] or "抱歉，没有生成回复。",
        "tool_trace": turn["tool_trace"],
        "sources": turn["sources"],
        "items": turn["items"],
    }
