"""pytest 公共夹具：只连本机 Redis，合成 user_id，测试结束只删本次前缀的 Key。"""
from __future__ import annotations

import secrets

import pytest
import redis

from app import config, rate_limit


def make_redis_client() -> redis.Redis:
    return redis.Redis(
        host=config.REDIS_HOST,
        port=config.REDIS_PORT,
        db=config.REDIS_DB,
        password=config.REDIS_PASSWORD or None,
        socket_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
        socket_connect_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
        decode_responses=True,
    )


@pytest.fixture(scope="session")
def redis_client():
    client = make_redis_client()
    try:
        client.ping()
    except redis.RedisError as exc:
        pytest.fail(f"本机 Redis 不可用（请确认 campus-redis 已启动）：{type(exc).__name__}")
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def test_user_id(redis_client):
    user_id = 900_000_000 + secrets.randbelow(90_000_000)
    prefix = f"campus:idempotency:agent:chat:user:{user_id}:"
    try:
        yield user_id
    finally:
        keys = list(redis_client.scan_iter(match=prefix + "*"))
        if keys:
            redis_client.delete(*keys)
        redis_client.delete(rate_limit.key_for_user(user_id))
