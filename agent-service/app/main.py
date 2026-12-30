"""CampusTrade agent-service 入口。"""
import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel, Field

from . import agent as agent_module
from . import admin_knowledge_api, chat_errors, config, feedback_api, idempotency, internal_conversations_api, knowledge_admin, rate_limit
from . import session_api, session_store
from . import streaming as sse
from . import tools as tools_module
from .auth import AuthenticatedUser, get_access_token, get_current_user
from .session_store import init_db

logger = logging.getLogger(__name__)
_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


#用 FastAPI 的 lifespan 在启动时调用 init_db()，再挂载路由。
@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    knowledge_admin.init_db()
    knowledge_admin.start_worker()
    agent_module.start_agent()
    try:
        yield
    finally:
        knowledge_admin.stop_worker()
        await agent_module.close_async_agent()
        agent_module.close_agent()
        rate_limit.close_client()
        idempotency.close_client()


app = FastAPI(title="CampusTrade Agent Service", version="0.1.0", lifespan=lifespan)
app.include_router(session_api.router)
app.include_router(feedback_api.router)
app.include_router(admin_knowledge_api.router)
app.include_router(internal_conversations_api.router)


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


class RegenerateRequest(BaseModel):
    conversation_id: str = Field(..., min_length=1, max_length=64)
    message_id: str = Field(..., min_length=1, max_length=256)
    item_id: int | None = Field(default=None, ge=1)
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


def _require_conversation(user_id: int, conversation_id: str) -> None:
    if session_store.get_conversation(user_id, conversation_id) is None:
        raise HTTPException(status_code=404, detail="会话不存在")


def _effective_item_id(user_id: int, conversation_id: str, item_id: int | None) -> int | None:
    """本轮显式 item_id 优先；否则用会话保存的 id。显式覆盖不写回会话。"""
    if item_id is not None:
        return item_id
    return session_store.get_context_item_id(user_id, conversation_id)


def _page_context_for(effective_item_id: int | None) -> str | None:
    if effective_item_id is None:
        return None
    try:
        page_item = tools_module.fetch_public_item(effective_item_id)
    except tools_module.PublicItemNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except tools_module.PublicItemError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    return tools_module.build_page_context(page_item)


def _agent_context(
    page_context: str | None,
    access_token: str,
    conversation_id: str,
    request_id: str | None,
) -> dict:
    """单轮 graph.invoke/astream 的运行时 context；不写 checkpoint，也不拼进用户消息。

    authorization 只在写工具开关打开时提供给 propose_reservation 的工具运行时；
    模型、系统提示和 checkpoint 都拿不到它。
    """
    context: dict = {}
    if page_context:
        context["page_context"] = page_context
    if config.RESERVATION_WRITE_ENABLED:
        context["authorization"] = "Bearer " + access_token
        context["conversation_id"] = conversation_id
        if request_id:
            context["proposal_request_id"] = request_id
    return context


def _claim_or_replay(
    user_id: int, request_id: str | None, fingerprint: str | None
) -> tuple[str | None, dict | None]:
    """返回 (本次 claim_id, 已完成重放结果)。不必区分无 request_id 与 fail_open bypass。"""
    if request_id is None:
        return None, None
    assert fingerprint is not None
    try:
        decision = idempotency.begin(user_id, request_id, fingerprint)
    except idempotency.IdempotencyUnavailable:
        raise chat_errors.ChatApiError(
            503, "IDEMPOTENCY_UNAVAILABLE", "幂等保护服务暂不可用，请稍后重试。"
        ) from None
    if decision.kind == "replay":
        if decision.result is None:
            raise chat_errors.ChatApiError(
                503, "IDEMPOTENCY_UNAVAILABLE", "幂等保护服务暂不可用，请稍后重试。"
            )
        return None, decision.result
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
        return decision.claim_id, None
    return None, None


def _release_claim(user_id: int, request_id: str, claim_id: str | None) -> None:
    if claim_id is None:
        return
    if not idempotency.release(user_id, request_id, claim_id):
        logger.warning("chat-idempotency RELEASE_NOT_SAVED claim expired or lost")


def _complete_claim(
    user_id: int, request_id: str, claim_id: str | None, response: dict
) -> None:
    if claim_id is None:
        return
    if not idempotency.complete(user_id, request_id, claim_id, response):
        logger.warning("chat-idempotency COMPLETE_NOT_SAVED claim expired or lost")


def _chat_core(
    req: ChatRequest,
    user_id: int,
    msg: str,
    structured_errors: bool,
    effective_item_id: int | None = None,
    access_token: str = "",
) -> dict:
    """原有 chat 主体：归属校验、取上下文、调用图、汇总本轮证据。"""
    _require_conversation(user_id, req.conversation_id)
    page_context = _page_context_for(effective_item_id)

    if not msg:
        return _empty_evidence_answer("请先输入要咨询的问题。")

    thread_config = {"configurable": {"thread_id": req.conversation_id}}
    previous_count = 0
    context = _agent_context(page_context, access_token, req.conversation_id, req.request_id)
    invoke_kwargs = {"context": context} if context else {}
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
    response = {
        "answer": turn["answer"] or "抱歉，没有生成回复。",
        "tool_trace": turn["tool_trace"],
        "sources": turn["sources"],
        "items": turn["items"],
    }
    if turn.get("proposals"):
        response["proposals"] = turn["proposals"]
    return response


@app.post("/api/agent/chat")
def chat(
    req: ChatRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    access_token: str = Depends(get_access_token),
) -> dict:
    # JWT 验签成功之后、任何会话/商品/模型处理之前：只按验签后的 user_id 计数。
    rate_limit.enforce_chat_rate_limit(current_user.user_id)
    msg = req.message.strip()
    _require_conversation(current_user.user_id, req.conversation_id)
    effective_item_id = _effective_item_id(current_user.user_id, req.conversation_id, req.item_id)
    claim_id: str | None = None

    if req.request_id is not None:
        fingerprint = idempotency.payload_fingerprint(
            conversation_id=req.conversation_id,
            message=msg,
            item_id=effective_item_id,
        )
        claim_id, replay = _claim_or_replay(
            current_user.user_id, req.request_id, fingerprint
        )
        if replay is not None:
            return replay

    try:
        response = _chat_core(
            req, current_user.user_id, msg, req.request_id is not None, effective_item_id,
            access_token=access_token,
        )
    except Exception:
        _release_claim(current_user.user_id, req.request_id or "", claim_id)
        raise

    _complete_claim(current_user.user_id, req.request_id or "", claim_id, response)
    return response


async def _encoded_sse_events(events):
    async for event, data in events:
        yield sse.encode_sse(event, data)


async def _replay_sse_events(result: dict):
    answer = result.get("answer")
    if isinstance(answer, str) and answer:
        yield "delta", {"delta": answer}
    yield "evidence", {
        "sources": result.get("sources", []) or [],
        "items": result.get("items", []) or [],
    }
    yield "done", result


def _sse_response(events) -> StreamingResponse:
    return StreamingResponse(
        _encoded_sse_events(events),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


async def _acquire_chat_lock() -> None:
    """在线程池里等开启同步接口用的 threading.Lock；取消时补释放，避免丢锁。"""
    loop = asyncio.get_running_loop()
    future = loop.run_in_executor(None, agent_module.chat_lock.acquire)
    try:
        await asyncio.shield(future)
    except asyncio.CancelledError:
        def release_when_ready(done):
            try:
                if not done.cancelled() and done.exception() is None and done.result():
                    agent_module.chat_lock.release()
            except Exception:
                logger.warning("chat-stream LOCK_RELEASE_FAILED")

        future.add_done_callback(release_when_ready)
        raise


async def _rollback_to(graph, snapshot) -> None:
    """把上一个完整快照写成新头；旧者仍留在 checkpoint 分支历史中。"""
    if snapshot is None:
        return
    try:
        raw_messages = (snapshot.values or {}).get("messages", [])
        if not raw_messages:
            # 第一轮之前没有 checkpoint 可拷；直接删这次失败线程，回到真正的空历史。
            thread_id = (snapshot.config or {}).get("configurable", {}).get("thread_id")
            checkpointer = getattr(graph, "checkpointer", None)
            if thread_id and checkpointer is not None and hasattr(checkpointer, "adelete_thread"):
                await checkpointer.adelete_thread(thread_id)
                return
        await graph.aupdate_state(snapshot.config, {})
    except Exception as exc:
        logger.warning("chat-stream ROLLBACK_FAILED error=%s", type(exc).__name__)


def _stream_error_payload(exc: Exception) -> dict:
    if isinstance(exc, chat_errors.ChatApiError):
        return {"detail": exc.detail, "code": exc.code, "status": exc.status_code}
    if isinstance(exc, HTTPException):
        return {
            "detail": exc.detail if isinstance(exc.detail, str) else "请求失败",
            "code": "STREAM_ERROR",
            "status": exc.status_code,
        }
    info = chat_errors.classify_model_error(exc)
    return {"detail": info.detail, "code": info.code, "status": info.status_code}


def _tool_events(mode: str, data, summaries: dict[str, str]):
    """产出 tool 进度 (event, data)；只使用公开工具名、参数摘要和结果摘要。"""
    if not isinstance(data, dict):
        return
    for node, update in data.items():
        if not isinstance(update, dict):
            continue
        update_messages = update.get("messages") or []
        if node == "model":
            for message in update_messages:
                if not isinstance(message, AIMessage):
                    continue
                for tool_call in getattr(message, "tool_calls", None) or []:
                    if not isinstance(tool_call, dict):
                        continue
                    name = str(tool_call.get("name") or "?")
                    call_id = tool_call.get("id")
                    summary = agent_module._summarize_args(tool_call.get("args") or {})
                    if isinstance(call_id, str) and call_id:
                        summaries[call_id] = summary
                    payload = {
                        "call_id": call_id,
                        "tool": name,
                        "phase": "started",
                        "status": "running",
                        "args_summary": summary,
                    }
                    yield "tool", payload
        elif node == "tools":
            for message in update_messages:
                if not isinstance(message, ToolMessage):
                    continue
                call_id = getattr(message, "tool_call_id", None)
                status = agent_module._tool_status(message) or "unknown"
                summary = summaries.get(call_id, "") if isinstance(call_id, str) else ""
                payload = {
                    "call_id": call_id,
                    "tool": getattr(message, "name", "?"),
                    "phase": "finished",
                    "status": status,
                    "args_summary": summary,
                    "result_summary": agent_module._summarize(str(getattr(message, "content", ""))),
                }
                yield "tool", payload


async def _stream_chat_events(*, user_id, conversation_id, msg, page_context, request_id, claim_id,
                              access_token=""):
    graph = None
    before_snapshot = None
    lock_acquired = False
    state_committed = False
    claim_settled = False
    try:
        await _acquire_chat_lock()
        lock_acquired = True
        graph = await agent_module.get_async_agent()
        thread_config = {"configurable": {"thread_id": conversation_id}}
        before_snapshot = await graph.aget_state(thread_config)
        if getattr(before_snapshot, "next", None):
            raise chat_errors.ChatApiError(
                409, "TURN_IN_PROGRESS", "上一轮尚未完成，请先重试或重新生成。",
            )
        previous_count = len((before_snapshot.values or {}).get("messages", []))
        if not msg:
            result = _empty_evidence_answer("请先输入要咨询的问题。")
            if claim_id is not None:
                _complete_claim(user_id, request_id, claim_id, result)
                claim_settled = True
            state_committed = True
            async for event in _replay_sse_events(result):
                yield event
            return

        context = _agent_context(page_context, access_token, conversation_id, request_id or None)
        invoke_kwargs = {"context": context} if context else {}
        summaries: dict[str, str] = {}
        async for mode, data in graph.astream(
            {"messages": [{"role": "user", "content": msg}]},
            thread_config,
            stream_mode=["messages", "updates"],
            **invoke_kwargs,
        ):
            if mode == "messages":
                message, metadata = data
                if (
                    isinstance(metadata, dict)
                    and metadata.get("langgraph_node") == "model"
                    and isinstance(message, AIMessage)
                ):
                    delta = sse.message_text_delta(message)
                    if delta:
                        yield "delta", {"delta": delta}
            elif mode == "updates":
                for event, payload in _tool_events(mode, data, summaries):
                    yield event, payload

        final_state = await graph.aget_state(thread_config)
        all_messages = (final_state.values or {}).get("messages", [])
        new_messages = all_messages[previous_count:]
        turn = agent_module.extract_turn_evidence(new_messages)
        result = {
            "answer": turn["answer"] or "抱歉，没有生成回复。",
            "tool_trace": turn["tool_trace"],
            "sources": turn["sources"],
            "items": turn["items"],
        }
        if turn.get("proposals"):
            result["proposals"] = turn["proposals"]
        assistant_message_id = sse.latest_visible_assistant_id(new_messages)
        user_message_id = sse.latest_new_user_id(new_messages)
        session_store.touch_conversation(user_id, conversation_id)
        state_committed = True
        if claim_id is not None:
            _complete_claim(user_id, request_id, claim_id, result)
            claim_settled = True
        yield "evidence", {"sources": result["sources"], "items": result["items"]}
        done = dict(result)
        if assistant_message_id:
            done["message_id"] = assistant_message_id
        if user_message_id:
            done["user_message_id"] = user_message_id
        yield "done", done
    except (asyncio.CancelledError, GeneratorExit):
        if not state_committed and before_snapshot is not None:
            await _rollback_to(graph, before_snapshot)
        if claim_id is not None and not claim_settled and not state_committed:
            _release_claim(user_id, request_id, claim_id)
        raise
    except Exception as exc:
        if not state_committed and before_snapshot is not None:
            await _rollback_to(graph, before_snapshot)
        if claim_id is not None and not claim_settled and not state_committed:
            _release_claim(user_id, request_id, claim_id)
        yield "error", _stream_error_payload(exc)
    finally:
        if lock_acquired:
            agent_module.chat_lock.release()


@app.post("/api/agent/chat/stream")
async def chat_stream(
    req: ChatRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    access_token: str = Depends(get_access_token),
):
    rate_limit.enforce_chat_rate_limit(current_user.user_id)
    msg = req.message.strip()
    _require_conversation(current_user.user_id, req.conversation_id)
    effective_item_id = _effective_item_id(current_user.user_id, req.conversation_id, req.item_id)
    claim_id: str | None = None
    if req.request_id is not None:
        fingerprint = idempotency.payload_fingerprint(
            conversation_id=req.conversation_id,
            message=msg,
            item_id=effective_item_id,
        )
        claim_id, replay = _claim_or_replay(current_user.user_id, req.request_id, fingerprint)
        if replay is not None:
            return _sse_response(_replay_sse_events(replay))
    try:
        page_context = _page_context_for(effective_item_id)
    except Exception:
        _release_claim(current_user.user_id, req.request_id or "", claim_id)
        raise
    return _sse_response(
        _stream_chat_events(
            user_id=current_user.user_id,
            conversation_id=req.conversation_id,
            msg=msg,
            page_context=page_context,
            request_id=req.request_id or "",
            claim_id=claim_id,
            access_token=access_token,
        )
    )


async def _regenerate_events(*, user_id, conversation_id, message_id, page_context, request_id, claim_id,
                             access_token=""):
    graph = None
    previous_latest = None
    lock_acquired = False
    state_committed = False
    claim_settled = False
    try:
        await _acquire_chat_lock()
        lock_acquired = True
        graph = await agent_module.get_async_agent()
        try:
            baseline, previous_latest = await agent_module.afind_regeneration_snapshot(
                conversation_id, message_id, graph=graph
            )
        except agent_module.RegenerationTargetError as exc:
            raise chat_errors.ChatApiError(409, "REGENERATE_NOT_LATEST", str(exc)) from None

        thread_config = {"configurable": {"thread_id": conversation_id}}
        previous_count = len((baseline.values or {}).get("messages", []))
        context = _agent_context(page_context, access_token, conversation_id, request_id or None)
        invoke_kwargs = {"context": context} if context else {}
        summaries: dict[str, str] = {}
        async for mode, data in graph.astream(
            None,
            baseline.config,
            stream_mode=["messages", "updates"],
            **invoke_kwargs,
        ):
            if mode == "messages":
                message, metadata = data
                if (
                    isinstance(metadata, dict)
                    and metadata.get("langgraph_node") == "model"
                    and isinstance(message, AIMessage)
                ):
                    delta = sse.message_text_delta(message)
                    if delta:
                        yield "delta", {"delta": delta}
            elif mode == "updates":
                for event, payload in _tool_events(mode, data, summaries):
                    yield event, payload

        final_state = await graph.aget_state(thread_config)
        all_messages = (final_state.values or {}).get("messages", [])
        new_messages = all_messages[previous_count:]
        turn = agent_module.extract_turn_evidence(new_messages)
        result = {
            "answer": turn["answer"] or "抱歉，没有生成回复。",
            "tool_trace": turn["tool_trace"],
            "sources": turn["sources"],
            "items": turn["items"],
        }
        if turn.get("proposals"):
            result["proposals"] = turn["proposals"]
        new_message_id = sse.latest_visible_assistant_id(new_messages)
        if new_message_id:
            result["message_id"] = new_message_id
        result["replaced_message_id"] = message_id
        session_store.touch_conversation(user_id, conversation_id)
        state_committed = True
        if claim_id is not None:
            _complete_claim(user_id, request_id, claim_id, result)
            claim_settled = True
        yield "evidence", {"sources": result["sources"], "items": result["items"]}
        yield "done", result
    except (asyncio.CancelledError, GeneratorExit):
        if not state_committed and previous_latest is not None:
            await _rollback_to(graph, previous_latest)
        if claim_id is not None and not claim_settled and not state_committed:
            _release_claim(user_id, request_id, claim_id)
        raise
    except Exception as exc:
        if not state_committed and previous_latest is not None:
            await _rollback_to(graph, previous_latest)
        if claim_id is not None and not claim_settled and not state_committed:
            _release_claim(user_id, request_id, claim_id)
        yield "error", _stream_error_payload(exc)
    finally:
        if lock_acquired:
            agent_module.chat_lock.release()


def _regenerate_preflight(req: RegenerateRequest, user_id: int):
    rate_limit.enforce_chat_rate_limit(user_id)
    _require_conversation(user_id, req.conversation_id)
    effective_item_id = _effective_item_id(user_id, req.conversation_id, req.item_id)
    claim_id: str | None = None
    if req.request_id is not None:
        fingerprint = idempotency.regenerate_fingerprint(
            conversation_id=req.conversation_id,
            message_id=req.message_id,
            item_id=effective_item_id,
        )
        claim_id, replay = _claim_or_replay(user_id, req.request_id, fingerprint)
        if replay is not None:
            return None, None, claim_id, replay
    try:
        page_context = _page_context_for(effective_item_id)
    except Exception:
        _release_claim(user_id, req.request_id or "", claim_id)
        raise
    return page_context, effective_item_id, claim_id, None


@app.post("/api/agent/chat/regenerate/stream")
async def chat_regenerate_stream(
    req: RegenerateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    access_token: str = Depends(get_access_token),
):
    page_context, _, claim_id, replay = _regenerate_preflight(req, current_user.user_id)
    if replay is not None:
        return _sse_response(_replay_sse_events(replay))
    return _sse_response(
        _regenerate_events(
            user_id=current_user.user_id,
            conversation_id=req.conversation_id,
            message_id=req.message_id,
            page_context=page_context,
            request_id=req.request_id or "",
            claim_id=claim_id,
            access_token=access_token,
        )
    )


@app.post("/api/agent/chat/regenerate")
async def chat_regenerate(
    req: RegenerateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    access_token: str = Depends(get_access_token),
):
    page_context, _, claim_id, replay = _regenerate_preflight(req, current_user.user_id)
    if replay is not None:
        return replay
    done = None
    error = None
    async for event, data in _regenerate_events(
        user_id=current_user.user_id,
        conversation_id=req.conversation_id,
        message_id=req.message_id,
        page_context=page_context,
        request_id=req.request_id or "",
        claim_id=claim_id,
        access_token=access_token,
    ):
        if event == "done":
            done = data
        elif event == "error":
            error = data
    if error is not None:
        raise chat_errors.ChatApiError(
            int(error.get("status", 502)), str(error.get("code", "STREAM_ERROR")), str(error.get("detail", "请求失败"))
        )
    if done is None:
        raise HTTPException(status_code=500, detail="重新生成没有返回结果")
    return done
