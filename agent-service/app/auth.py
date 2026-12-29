"""Spring Boot 签发 JWT 的本地验签；只产出可信身份。"""
import re
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Header, HTTPException, status

from . import config


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """验签后的最小身份；不携带 token，不接收前端传来的 userId。"""

    user_id: int
    username: str


def _unauthorized() -> HTTPException:
    # 所有验签失败统一 401，不向客户端区分过期、篡改或格式错误。
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="未登录或登录已过期",
        headers={"WWW-Authenticate": "Bearer"},
    )


def verify_token(token: str) -> AuthenticatedUser:
    """校验签名、exp/iat 和必要 claims；失败时抛 401，不记录 token。"""
    try:
        claims = jwt.decode(
            token,
            config.JWT_SECRET_BYTES,
            algorithms=[config.JWT_ALGORITHM],
            options={"require": ["exp", "iat", "sub", "username"]},
        )
        subject = claims["sub"]
        username = claims["username"]
    except (jwt.PyJWTError, TypeError, ValueError, KeyError):
        raise _unauthorized() from None

    if not isinstance(subject, str) or re.fullmatch(r"[1-9][0-9]*", subject) is None:
        raise _unauthorized()
    if not isinstance(username, str) or not username.strip():
        raise _unauthorized()
    return AuthenticatedUser(user_id=int(subject), username=username)


def get_current_user(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AuthenticatedUser:
    """FastAPI 依赖：只从 Authorization: Bearer 头取 token，再得到当前用户。"""
    if not authorization:
        raise _unauthorized()
    scheme, separator, raw_token = authorization.partition(" ")
    token = raw_token.strip()
    if (
        scheme.lower() != "bearer"
        or not separator
        or not token
        or any(ch.isspace() for ch in token)
    ):
        raise _unauthorized()
    return verify_token(token)
