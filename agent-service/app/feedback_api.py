"""Day 15：回答反馈 API（只认 JWT -> 会话归属 -> 当前可见 assistant 消息）。"""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from . import agent as agent_module
from . import feedback_store, session_store
from .auth import AuthenticatedUser, get_current_user

router = APIRouter(prefix="/api/agent", tags=["feedback"])
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


class FeedbackUpdate(BaseModel):
    rating: Literal["up", "down"]
    category: str | None = None
    note: str | None = Field(default=None, max_length=feedback_store.MAX_NOTE_LENGTH)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_shape(self) -> "FeedbackUpdate":
        if self.rating == "up":
            if self.category is not None or self.note is not None:
                raise ValueError("点赞反馈不携带错误分类或备注")
        elif self.category not in feedback_store.FEEDBACK_CATEGORIES:
            raise ValueError("点没用时必须选择有效的错误分类")
        return self


class FeedbackResponse(BaseModel):
    feedback_id: str
    message_id: str
    rating: Literal["up", "down"]
    category: str | None = None
    note: str | None = None
    created_at: str
    updated_at: str


class FeedbackListResponse(BaseModel):
    conversation_id: str
    items: list[FeedbackResponse]


def _not_found_conversation() -> HTTPException:
    return HTTPException(status_code=404, detail="会话不存在")


def _not_found_message() -> HTTPException:
    # 别人的会话、不是 assistant、旧分支或根本不存在的 id 不向客户端区分。
    return HTTPException(status_code=404, detail="消息不存在或不可反馈")


def _response(record: feedback_store.FeedbackRecord) -> FeedbackResponse:
    return FeedbackResponse(
        feedback_id=record.public_id,
        message_id=record.message_id,
        rating=record.rating,
        category=record.category,
        note=record.note,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get(
    "/conversations/{conversation_id}/feedback",
    response_model=FeedbackListResponse,
)
def get_feedback(
    conversation_id: str,
    current_user: CurrentUser,
) -> FeedbackListResponse:
    if session_store.get_conversation(current_user.user_id, conversation_id) is None:
        raise _not_found_conversation()
    rows = feedback_store.list_feedback(current_user.user_id, conversation_id)
    return FeedbackListResponse(
        conversation_id=conversation_id,
        items=[_response(row) for row in rows],
    )


@router.put(
    "/conversations/{conversation_id}/feedback/{message_id}",
    response_model=FeedbackResponse,
)
def put_feedback(
    conversation_id: str,
    message_id: str,
    req: FeedbackUpdate,
    current_user: CurrentUser,
) -> FeedbackResponse:
    if not message_id or len(message_id) > 256:
        raise _not_found_message()
    category = req.category if req.rating == "down" else None
    note = req.note if req.rating == "down" else None

    # 与聊天、重新生成、上下文写入共用同一把进程内锁：读可见历史与保存快照
    # 之间不会刚好被重新生成/删除会话改掉。
    with agent_module.chat_lock:
        if session_store.get_conversation(current_user.user_id, conversation_id) is None:
            raise _not_found_conversation()
        history = agent_module.get_visible_history(
            conversation_id, include_evidence=True, include_message_id=True
        )
        target_index = next(
            (
                index
                for index, item in enumerate(history)
                if item.get("role") == "assistant" and item.get("message_id") == message_id
            ),
            None,
        )
        if target_index is None:
            raise _not_found_message()
        target = history[target_index]
        question = ""
        for prior in reversed(history[:target_index]):
            if prior.get("role") == "user":
                question = prior.get("content", "")
                break
        snapshot = {
            "question": question,
            "answer": target.get("content", ""),
            "tool_trace": target.get("tool_trace", []),
            "sources": target.get("sources", []),
            "items": target.get("items", []),
            "context_item_id": session_store.get_context_item_id(
                current_user.user_id, conversation_id
            ),
        }
        try:
            record = feedback_store.upsert_feedback(
                user_id=current_user.user_id,
                conversation_id=conversation_id,
                message_id=message_id,
                rating=req.rating,
                category=category,
                note=note,
                snapshot=snapshot,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    return _response(record)
