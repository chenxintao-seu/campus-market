"""Day 13: chat 请求级幂等（Redis 中的短期收据）。

同一 JWT user_id + request_id 的请求只执行一次模型调用：
- claimed：本次成功占位，执行者可以继续调用模型；
- replay：已完成，直接返回首次 200 响应；
- pending：相同载荷仍在处理，调用方返回 409；
- conflict：同一 request_id 的载荷不同，调用方返回 409；
- bypass：仅配置为 fail_open 且 Redis 不可用时，跳过幂等继续原流程。

这里只放短期幂等收据；会话元数据、checkpoint、聊天历史仍只在 SQLite。
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from dataclasses import dataclass
from typing import Literal

import redis

from . import config

logger = logging.getLogger(__name__)

KEY_PREFIX = "campus:idempotency:agent:chat:user:"
REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"

# 一个 Lua 脚本内完成“读状态 -> 比较指纹 -> 占位/返回”，并发请求不会都拿到 claimed。
_CLAIM_SCRIPT = """
local state = redis.call('HMGET', KEYS[1], 'state', 'fingerprint')
if not state[1] then
    redis.call('HSET', KEYS[1], 'state', 'pending', 'fingerprint', ARGV[1], 'claim_id', ARGV[2])
    redis.call('EXPIRE', KEYS[1], ARGV[3])
    return {'claimed', ''}
end
if state[2] ~= ARGV[1] then
    return {'conflict', ''}
end
if state[1] == 'done' then
    local result = redis.call('HGET', KEYS[1], 'result')
    if not result then
        return {'corrupt', ''}
    end
    return {'replay', result}
end
if state[1] == 'pending' then
    return {'pending', ''}
end
return {'corrupt', ''}
"""

# 只有原占位者（claim_id 相同）且状态仍是 pending 时，才能完成或释放。
_COMPLETE_SCRIPT = """
local state = redis.call('HMGET', KEYS[1], 'state', 'claim_id')
if state[1] ~= 'pending' or state[2] ~= ARGV[1] then
    return 0
end
redis.call('HSET', KEYS[1], 'state', 'done', 'result', ARGV[2])
return 1
"""

_RELEASE_SCRIPT = """
local state = redis.call('HMGET', KEYS[1], 'state', 'claim_id')
if state[1] == 'pending' and state[2] == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


class IdempotencyUnavailable(RuntimeError):
    """Redis 幂等存储不可用；fail_closed 下调用方应返回 503 且不进入模型。"""


@dataclass(frozen=True, slots=True)
class IdempotencyDecision:
    kind: Literal["claimed", "replay", "pending", "conflict", "bypass"]
    claim_id: str | None = None
    result: dict | None = None


_client: redis.Redis | None = None
_claim_script = None
_complete_script = None
_release_script = None
_client_lock = threading.Lock()


def key_for(user_id: int, request_id: str) -> str:
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("user_id 必须是正整数")
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("request_id 必须是非空字符串")
    digest = hashlib.sha256(request_id.encode("utf-8")).hexdigest()
    return f"{KEY_PREFIX}{user_id}:{digest}"


def payload_fingerprint(*, conversation_id: str, message: str, item_id: int | None) -> str:
    """业务载荷的规范指纹；message 先 strip，缺省 item_id 与 None 等价。"""
    canonical = json.dumps(
        {
            "conversation_id": conversation_id,
            "message": message.strip() if isinstance(message, str) else message,
            "item_id": item_id,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def regenerate_fingerprint(*, conversation_id: str, message_id: str, item_id: int | None) -> str:
    """重新生成的业务载荷指纹；操作类型参与，避免与普通聊天的同一 request_id 混用。"""
    canonical = json.dumps(
        {
            "kind": "regenerate",
            "conversation_id": conversation_id,
            "message_id": message_id,
            "item_id": item_id,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _get_client_and_scripts():
    global _client, _claim_script, _complete_script, _release_script
    if _client is None or _claim_script is None:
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
                _claim_script = client.register_script(_CLAIM_SCRIPT)
                _complete_script = client.register_script(_COMPLETE_SCRIPT)
                _release_script = client.register_script(_RELEASE_SCRIPT)
                _client = client
    return _client, _claim_script, _complete_script, _release_script


def close_client() -> None:
    """关闭连接池并复位脚本；下次用到时按最新 config 重建。"""
    global _client, _claim_script, _complete_script, _release_script
    with _client_lock:
        client = _client
        _client = None
        _claim_script = None
        _complete_script = None
        _release_script = None
    if client is not None:
        client.close()
        client.connection_pool.disconnect()


def _unavailable(operation: str, exc: Exception) -> IdempotencyDecision:
    if config.CHAT_IDEMPOTENCY_FAILURE_MODE == "fail_open":
        logger.warning(
            "chat-idempotency UNAVAILABLE action=fail-open op=%s error=%s",
            operation,
            type(exc).__name__,
        )
        return IdempotencyDecision(kind="bypass")
    logger.warning(
        "chat-idempotency UNAVAILABLE action=fail-closed op=%s error=%s",
        operation,
        type(exc).__name__,
    )
    raise IdempotencyUnavailable("chat idempotency store unavailable") from None


def begin(user_id: int, request_id: str, fingerprint: str) -> IdempotencyDecision:
    """原子占位或读取已有状态；不在这里调用模型。"""
    claim_id = uuid.uuid4().hex
    try:
        _, claim_script, _, _ = _get_client_and_scripts()
        values = claim_script(
            keys=[key_for(user_id, request_id)],
            args=[fingerprint, claim_id, config.CHAT_IDEMPOTENCY_TTL_SECONDS],
        )
        if not isinstance(values, (list, tuple)) or len(values) != 2:
            raise ValueError("idempotency claim script returned an unexpected shape")
        kind, payload = str(values[0]), values[1]
        if kind == "claimed":
            return IdempotencyDecision(kind="claimed", claim_id=claim_id)
        if kind == "pending":
            return IdempotencyDecision(kind="pending")
        if kind == "conflict":
            return IdempotencyDecision(kind="conflict")
        if kind == "replay":
            result = json.loads(payload) if isinstance(payload, str) else payload
            if not isinstance(result, dict):
                raise ValueError("cached idempotency result is not an object")
            return IdempotencyDecision(kind="replay", result=result)
        raise ValueError("idempotency state is corrupt")
    except (redis.RedisError, ValueError, TypeError, IndexError) as exc:
        return _unavailable("claim", exc)


def complete(user_id: int, request_id: str, claim_id: str, response: dict) -> bool:
    """完成占位并保存首次响应；False 表示占位已过期或不是自己的。"""
    try:
        _, _, complete_script, _ = _get_client_and_scripts()
        payload = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
        saved = complete_script(
            keys=[key_for(user_id, request_id)],
            args=[claim_id, payload],
        )
        return int(saved or 0) == 1
    except (redis.RedisError, ValueError, TypeError, IndexError) as exc:
        logger.warning("chat-idempotency COMPLETE_FAILED error=%s", type(exc).__name__)
        return False


def release(user_id: int, request_id: str, claim_id: str) -> bool:
    """失败/校验不通过时释放自己的 pending 占位，允许用同 request_id 重试。"""
    try:
        _, _, _, release_script = _get_client_and_scripts()
        removed = release_script(
            keys=[key_for(user_id, request_id)],
            args=[claim_id],
        )
        return int(removed or 0) == 1
    except (redis.RedisError, ValueError, TypeError, IndexError) as exc:
        logger.warning("chat-idempotency RELEASE_FAILED error=%s", type(exc).__name__)
        return False
