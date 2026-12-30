"""Day 13: 新聊天路径（带 request_id）的结构化错误。

旧客户端（不带 request_id）仍使用原来的 HTTP 200 文字答案；
只有新路径用这里的 HTTP 状态码 + code + detail。
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException


class ChatApiError(HTTPException):
    """HTTPException 的扩展：额外带一个机器可读的 code，由 main 的 handler 输出。"""

    def __init__(self, status_code: int, code: str, detail: str):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


@dataclass(frozen=True, slots=True)
class ChatModelError:
    status_code: int
    code: str
    detail: str


def classify_model_error(err: Exception) -> ChatModelError:
    """把 OpenAI 兼容客户端的异常变成可展示的中文原因和稳定的 code。"""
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
        return ChatModelError(502, "MODEL_ERROR", "服务暂时不可用，请稍后重试。")

    # 顺序与原 _friendly_error 一致：APITimeoutError 是 APIConnectionError 的子类。
    if isinstance(err, (AuthenticationError, PermissionDeniedError)):
        return ChatModelError(
            502, "MODEL_AUTH", "模型服务鉴权失败，请检查 .env 的 OPENAI_API_KEY 是否正确。"
        )
    if isinstance(err, NotFoundError):
        return ChatModelError(
            502, "MODEL_CONFIG", "模型名不正确，请检查 .env 的 OPENAI_MODEL。"
        )
    if isinstance(err, APITimeoutError):
        return ChatModelError(504, "MODEL_TIMEOUT", "模型响应超时，请稍后重试。")
    if isinstance(err, APIConnectionError):
        return ChatModelError(
            502, "MODEL_UNAVAILABLE", "连不上模型服务，请检查网络和 .env 的 OPENAI_BASE_URL。"
        )
    if isinstance(err, RateLimitError):
        return ChatModelError(
            502, "MODEL_RATE_LIMITED", "模型服务限流或余额不足，请稍后重试或检查账户。"
        )
    return ChatModelError(502, "MODEL_ERROR", "服务内部错误，请稍后重试。")
