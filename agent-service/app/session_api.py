"""会话元数据 API：全部接口都只用验签后的 current_user。"""
import base64
import binascii
import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from . import agent as agent_module
from . import session_store
from . import tools as tools_module
from .auth import AuthenticatedUser, get_current_user

router = APIRouter(prefix="/api/agent/conversations", tags=["conversations"])
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=session_store.MAX_TITLE_LENGTH)


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=session_store.MAX_TITLE_LENGTH)


class ConversationResponse(BaseModel):
    conversation_id: str
    title: str
    created_at: str
    updated_at: str


class ConversationListResponse(BaseModel):
    conversations: list[ConversationResponse]


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    message_id: str | None = None
    tool_trace: list[dict] | None = None
    sources: list[dict] | None = None
    items: list[dict] | None = None
    # Day 16：仅当本轮工具真的创建了提案时才出现，旧响应的字段集合保持不变。
    proposals: list[dict] | None = None


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[HistoryMessage]
    next_cursor: str | None = None


class ConversationContextUpdate(BaseModel):
    item_id: int = Field(..., ge=1)


class ConversationContextResponse(BaseModel):
    conversation_id: str
    context_item_id: int | None
    available: bool
    item: dict[str, Any] | None


_CURSOR_VERSION = 1
_MAX_PAGE_LIMIT = 100


def _encode_cursor(conversation_id: str, before: int) -> str:
    raw = json.dumps(
        {"v": _CURSOR_VERSION, "conversation_id": conversation_id, "before": before},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str, conversation_id: str, history_length: int) -> int:
    """只接受本会话、本版本、边界仍存在的序号游标；不是授权凭证。"""
    try:
        padding = "=" * ((4 - len(cursor) % 4) % 4)
        raw = base64.urlsafe_b64decode((cursor + padding).encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError, binascii.Error, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="cursor 无效") from None
    if (
        not isinstance(payload, dict)
        or payload.get("v") != _CURSOR_VERSION
        or payload.get("conversation_id") != conversation_id
        or type(payload.get("before")) is not int
        or not 0 <= payload["before"] <= history_length
    ):
        raise HTTPException(status_code=400, detail="cursor 无效")
    return payload["before"]


def _context_response(
    conversation_id: str,
    item_id: int | None,
    item: dict | None = None,
) -> ConversationContextResponse:
    return ConversationContextResponse(
        conversation_id=conversation_id,
        context_item_id=item_id,
        available=item is not None,
        item=tools_module.public_item_card(item) if item is not None else None,
    )


def _to_response(conversation: session_store.Conversation) -> ConversationResponse:
    return ConversationResponse(
        conversation_id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def _bad_title(err: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))


def _not_found() -> HTTPException:
    # 不存在与不属于当前用户统一 404，避免暴露别人的 conversation_id。
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

# 定义 4 个路由；处理函数只接收 current_user: CurrentUser，
# 再用 current_user.user_id 调用第 2 步的数据层
@router.post("", status_code=status.HTTP_201_CREATED, response_model=ConversationResponse)
def create_conversation(#创建会话，成功返回201
    current_user: CurrentUser,
    req: ConversationCreate | None = None,
) -> ConversationResponse:
    title = (
        req.title if req is not None and req.title is not None else session_store.DEFAULT_TITLE
    )
    try:
        conversation = session_store.create_conversation(current_user.user_id, title)
    except ValueError as err:
        raise _bad_title(err) from None
    return _to_response(conversation)

#只列出当前登录用户自己的会话，最近更新的在前，成功返回200
@router.get("", response_model=ConversationListResponse)
def list_conversations(current_user: CurrentUser) -> ConversationListResponse:
    rows = session_store.list_conversations(current_user.user_id)
    return ConversationListResponse(conversations=[_to_response(row) for row in rows])

#取自己某个会话的完整可见历史；不是自己的会话与不存在一样返回404
@router.get(
    "/{conversation_id}/messages",
    response_model=ConversationHistoryResponse,
    response_model_exclude_unset=True,
)
def get_history(
    conversation_id: str,
    current_user: CurrentUser,
    include_evidence: bool = False,
    limit: int | None = Query(default=None, ge=1, le=_MAX_PAGE_LIMIT),
    cursor: str | None = None,
) -> ConversationHistoryResponse:
    if session_store.get_conversation(current_user.user_id, conversation_id) is None:
        raise _not_found()
    if limit is None:
        if cursor is not None:
            raise HTTPException(status_code=422, detail="cursor 只能和 limit 一起使用")
        with agent_module.chat_lock:
            history = agent_module.get_visible_history(
                conversation_id, include_evidence=include_evidence
            )
        return ConversationHistoryResponse(
            conversation_id=conversation_id,
            messages=[HistoryMessage(**item) for item in history],
        )

    with agent_module.chat_lock:
        history = agent_module.get_visible_history(
            conversation_id,
            include_evidence=include_evidence,
            include_message_id=True,
        )
    before = (
        len(history)
        if cursor is None
        else _decode_cursor(cursor, conversation_id, len(history))
    )
    start = max(0, before - limit)
    page = history[start:before]
    next_cursor = _encode_cursor(conversation_id, start) if start > 0 else None
    return ConversationHistoryResponse(
        conversation_id=conversation_id,
        messages=[HistoryMessage(**item) for item in page],
        next_cursor=next_cursor,
    )


@router.get("/{conversation_id}/context", response_model=ConversationContextResponse)
def get_conversation_context(
    conversation_id: str,
    current_user: CurrentUser,
) -> ConversationContextResponse:
    if session_store.get_conversation(current_user.user_id, conversation_id) is None:
        raise _not_found()
    with agent_module.chat_lock:
        item_id = session_store.get_context_item_id(current_user.user_id, conversation_id)
        if item_id is None:
            return _context_response(conversation_id, None)
        try:
            item = tools_module.fetch_public_item(item_id)
        except tools_module.PublicItemNotFound:
            # 保留 id，让用户看到“已失效”并主动清除；不静默改数据库。
            return _context_response(conversation_id, item_id, None)
        except tools_module.PublicItemError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
    return _context_response(conversation_id, item_id, item)


@router.put("/{conversation_id}/context", response_model=ConversationContextResponse)
def put_conversation_context(
    conversation_id: str,
    req: ConversationContextUpdate,
    current_user: CurrentUser,
) -> ConversationContextResponse:
    # 锁内做归属、公开校验、写入，保证取消/切换/并发保存不会留下半状态。
    with agent_module.chat_lock:
        if session_store.get_conversation(current_user.user_id, conversation_id) is None:
            raise _not_found()
        try:
            item = tools_module.fetch_public_item(req.item_id)
        except tools_module.PublicItemNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except tools_module.PublicItemError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        if not session_store.set_context_item_id(current_user.user_id, conversation_id, req.item_id):
            raise _not_found()
    return _context_response(conversation_id, req.item_id, item)


@router.delete("/{conversation_id}/context", response_model=ConversationContextResponse)
def delete_conversation_context(
    conversation_id: str,
    current_user: CurrentUser,
) -> ConversationContextResponse:
    with agent_module.chat_lock:
        if not session_store.clear_context_item_id(current_user.user_id, conversation_id):
            raise _not_found()
    return _context_response(conversation_id, None)


#用自己的会话编号改标题，body 如 {"title":"新标题"}，成功返回200
@router.patch("/{conversation_id}", response_model=ConversationResponse)
def rename_conversation(
    conversation_id: str,
    req: ConversationRename,
    current_user: CurrentUser,
) -> ConversationResponse:
    try:
        updated = session_store.rename_conversation(
            current_user.user_id, conversation_id, req.title
        )
    except ValueError as err:
        raise _bad_title(err) from None
    if updated is None:
        raise _not_found()
    return _to_response(updated)

#删除自己的会话成功返回204
@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_conversation(conversation_id: str, current_user: CurrentUser) -> Response:
    with agent_module.chat_lock:
        if session_store.get_conversation(current_user.user_id, conversation_id) is None:
            raise _not_found()
        agent_module.delete_thread(conversation_id)
        if not session_store.delete_conversation(current_user.user_id, conversation_id):
            raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
