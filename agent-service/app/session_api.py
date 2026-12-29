"""会话元数据 API：全部接口都只用验签后的 current_user。"""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from . import agent as agent_module
from . import session_store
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
    tool_trace: list[dict] | None = None
    sources: list[dict] | None = None
    items: list[dict] | None = None


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[HistoryMessage]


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
) -> ConversationHistoryResponse:
    if session_store.get_conversation(current_user.user_id, conversation_id) is None:
        raise _not_found()
    with agent_module.chat_lock:
        history = agent_module.get_visible_history(
            conversation_id, include_evidence=include_evidence
        )
    return ConversationHistoryResponse(
        conversation_id=conversation_id,
        messages=[HistoryMessage(**item) for item in history],
    )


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
