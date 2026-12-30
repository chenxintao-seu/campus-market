"""Day 16：只供 Spring Boot 调用的会话归属复查接口。

请求不带浏览器 JWT，使用与 Day 15 相同的本地内部服务令牌；普通浏览器/用户
拿不到这个令牌，直接访问会被 403 拒绝。只返回 owned 布尔值，不返回聊天内容。
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
import secrets

from . import config, session_store

router = APIRouter(prefix="/internal/conversations", tags=["internal-conversations"])


def require_service_token(
    token: Annotated[str | None, Header(alias="X-Agent-Internal-Token")] = None,
) -> None:
    expected = config.KNOWLEDGE_ADMIN_TOKEN
    if not expected or token is None or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="内部会话校验接口凭据无效")


router.dependencies.append(Depends(require_service_token))


@router.get("/{conversation_id}/ownership")
def conversation_ownership(
    conversation_id: str,
    user_id: int = Query(..., ge=1),
) -> dict:
    # user_id 来自 Spring 已验签 JWT 的 sub，不是浏览器任意 claim 或 body 字段。
    owned = session_store.get_conversation(user_id, conversation_id) is not None
    return {"owned": owned}
