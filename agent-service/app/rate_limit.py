"""Day 12: Redis 固定窗口 chat 限流。

身份只取 FastAPI 已经验签的 JWT 用户 id；前端传来的 userId 不参与计数。
Redis 多步计数用 Lua 原子执行；Redis 故障按配置的 fail_closed 返回 503。
"""
from __future__ import annotations

import logging
import threading

import redis
from fastapi import HTTPException

from . import config

logger = logging.getLogger(__name__)

KEY_PREFIX = "campus:ratelimit:agent:chat:user:"

_FIXED_WINDOW_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""

_client: redis.Redis | None = None
_script = None
_client_lock = threading.Lock()


def key_for_user(user_id: int) -> str:
    return f"{KEY_PREFIX}{int(user_id)}"


def _get_client_and_script():
    global _client, _script
    if _client is None or _script is None:
        with _client_lock:
            if _client is None:
                client = redis.Redis(
                    host=config.REDIS_HOST,
                    port=config.REDIS_PORT,
                    db=config.REDIS_DB,
                    password=config.REDIS_PASSWORD or None,
                    socket_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
                    socket_connect_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
                    decode_responses=True,
                )
                _script = client.register_script(_FIXED_WINDOW_SCRIPT)
                _client = client
    return _client, _script


def close_client() -> None:
    """关闭连接池并把全局客户端复位，下次用到时再创建。"""
    global _client, _script
    with _client_lock:
        client = _client
        _client = None
        _script = None
    if client is not None:
        client.close()
        client.connection_pool.disconnect()


def enforce_chat_rate_limit(user_id: int) -> None:
    """在 chat 入口调用。只能传 JWT 验签得到的 user_id。"""
    key = key_for_user(user_id)
    try:
        client, script = _get_client_and_script()
        values = script(keys=[key], args=[config.CHAT_RATE_LIMIT_WINDOW_SECONDS])
        if not isinstance(values, (list, tuple)) or len(values) < 2:
            raise ValueError("chat rate-limit script returned an unexpected shape")
        count = int(values[0])
        ttl_seconds = int(values[1])
    except (redis.RedisError, ValueError, TypeError, IndexError) as exc:
        if config.CHAT_RATE_LIMIT_FAILURE_MODE == "fail_open":
            # 只有配置明确为 fail_open 才放行；当前已确认的默认值是 fail_closed。
            logger.warning("chat-ratelimit UNAVAILABLE action=fail-open error=%s", type(exc).__name__)
            return
        logger.warning("chat-ratelimit UNAVAILABLE action=fail-closed error=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="限流服务暂不可用，请稍后重试") from None

    if count > config.CHAT_RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail="请求过于频繁，请稍后重试",
            headers={"Retry-After": str(max(1, ttl_seconds))},
        )
