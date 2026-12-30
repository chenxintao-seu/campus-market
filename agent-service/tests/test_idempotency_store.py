"""Day 13 第 1 步：Redis 幂等存储的独立自检（不调用模型，不创建会话）。

使用真实本机 Redis + 合成 user_id；fixture 只清理本次合成用户前缀下的 Key。
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time

import pytest
import redis

from app import config, idempotency


def _rid() -> str:
    return "test-" + secrets.token_hex(12)


def _fp(message: str = "你好", conversation_id: str = "conv-1", item_id: int | None = 38) -> str:
    return idempotency.payload_fingerprint(
        conversation_id=conversation_id,
        message=message,
        item_id=item_id,
    )


def _response() -> dict:
    return {
        "answer": "这是第一次的答案 [线下见面安全·地点与时间]。",
        "tool_trace": [
            {"tool": "search_items", "args": {"keyword": "自行车"}, "call_id": "call-1",
             "args_summary": "keyword=自行车", "status": "success"},
            {"tool": "search_items", "result": "找到 1 件商品", "call_id": "call-1",
             "status": "success"},
        ],
        "sources": [{"doc_title": "线下见面安全", "section": "地点与时间",
                     "source": "演示知识库", "updated_at": "2026-12-30",
                     "snippets": [{"chunk_id": "kb-04-s01-c01", "text": "选人多的地方。"}]}],
        "items": [{"id": 276, "title": "真实搜索哨兵自行车", "price": 350.0,
                   "status": 1, "categoryId": 2, "imageUrl": "/uploads/items/276.jpg"}],
    }


def test_fingerprint_is_normalized_sha256():
    base = _fp()
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    assert _fp(message="  你好  ") == base
    assert _fp(message="别的问题") != base
    assert _fp(conversation_id="conv-2") != base
    assert _fp(item_id=None) != base
    assert _fp(item_id=38) == base


def test_key_is_user_scoped_and_hashes_request_id():
    request_id = "5f0c0c3a-7e4b-4a6e-9a52-0d9c4d3b0f11"
    key = idempotency.key_for(123, request_id)
    digest = hashlib.sha256(request_id.encode("utf-8")).hexdigest()
    assert key == f"{idempotency.KEY_PREFIX}123:{digest}"
    assert request_id not in key
    assert re.fullmatch(idempotency.REQUEST_ID_PATTERN, request_id)
    assert idempotency.key_for(123, request_id) != idempotency.key_for(124, request_id)
    assert idempotency.key_for(123, request_id) != idempotency.key_for(123, _rid())


def test_claim_pending_complete_replay(redis_client, test_user_id):
    request_id = _rid()
    fingerprint = _fp()
    key = idempotency.key_for(test_user_id, request_id)

    first = idempotency.begin(test_user_id, request_id, fingerprint)
    assert first.kind == "claimed" and first.claim_id
    assert redis_client.type(key) == "hash"
    assert redis_client.hgetall(key) == {
        "state": "pending",
        "fingerprint": fingerprint,
        "claim_id": first.claim_id,
    }
    ttl_before = redis_client.ttl(key)
    assert 0 < ttl_before <= config.CHAT_IDEMPOTENCY_TTL_SECONDS

    duplicate = idempotency.begin(test_user_id, request_id, fingerprint)
    assert duplicate.kind == "pending"
    assert duplicate.claim_id is None

    response = _response()
    assert idempotency.complete(test_user_id, request_id, first.claim_id, response) is True
    assert redis_client.hget(key, "state") == "done"
    ttl_after = redis_client.ttl(key)
    assert 0 < ttl_after <= ttl_before

    replay = idempotency.begin(test_user_id, request_id, fingerprint)
    assert replay.kind == "replay"
    assert replay.result == response


def test_conflict_does_not_overwrite_first_result(redis_client, test_user_id):
    request_id = _rid()
    fingerprint = _fp()
    key = idempotency.key_for(test_user_id, request_id)

    first = idempotency.begin(test_user_id, request_id, fingerprint)
    assert first.kind == "claimed"
    pending_conflict = idempotency.begin(test_user_id, request_id, _fp(message="不同的内容"))
    assert pending_conflict.kind == "conflict"
    assert redis_client.hget(key, "fingerprint") == fingerprint

    response = _response()
    assert idempotency.complete(test_user_id, request_id, first.claim_id, response) is True
    done_conflict = idempotency.begin(test_user_id, request_id, _fp(conversation_id="conv-2"))
    assert done_conflict.kind == "conflict"
    assert json.loads(redis_client.hget(key, "result")) == response
    assert idempotency.begin(test_user_id, request_id, fingerprint).result == response


def test_ttl_expiry_allows_a_new_execution(redis_client, test_user_id, monkeypatch):
    monkeypatch.setattr(config, "CHAT_IDEMPOTENCY_TTL_SECONDS", 1)
    request_id = _rid()
    fingerprint = _fp()
    key = idempotency.key_for(test_user_id, request_id)

    first = idempotency.begin(test_user_id, request_id, fingerprint)
    assert first.kind == "claimed"
    assert 0 < redis_client.ttl(key) <= 1

    deadline = time.monotonic() + 4
    while redis_client.exists(key) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert redis_client.exists(key) == 0

    second = idempotency.begin(test_user_id, request_id, fingerprint)
    assert second.kind == "claimed"
    assert second.claim_id != first.claim_id
    assert idempotency.complete(test_user_id, request_id, first.claim_id, {"answer": "stale"}) is False
    assert redis_client.hget(key, "state") == "pending"
    assert idempotency.complete(test_user_id, request_id, second.claim_id, _response()) is True


def test_complete_and_release_require_the_claim_owner(redis_client, test_user_id):
    request_id = _rid()
    fingerprint = _fp()
    key = idempotency.key_for(test_user_id, request_id)

    first = idempotency.begin(test_user_id, request_id, fingerprint)
    assert first.kind == "claimed"
    assert idempotency.complete(test_user_id, request_id, "not-the-owner", {"answer": "forged"}) is False
    assert idempotency.release(test_user_id, request_id, "not-the-owner") is False
    assert redis_client.exists(key) == 1
    assert redis_client.hget(key, "state") == "pending"

    assert idempotency.release(test_user_id, request_id, first.claim_id) is True
    assert redis_client.exists(key) == 0
    assert idempotency.begin(test_user_id, request_id, fingerprint).kind == "claimed"


def test_same_request_id_is_isolated_by_user(redis_client, test_user_id):
    other_user = test_user_id + 1
    request_id = _rid()
    fingerprint = _fp()
    other_key = idempotency.key_for(other_user, request_id)
    try:
        a = idempotency.begin(test_user_id, request_id, fingerprint)
        b = idempotency.begin(other_user, request_id, fingerprint)
        assert a.kind == "claimed" and b.kind == "claimed"
        assert idempotency.complete(test_user_id, request_id, a.claim_id, _response()) is True
        assert idempotency.begin(test_user_id, request_id, fingerprint).kind == "replay"
        assert idempotency.begin(other_user, request_id, fingerprint).kind == "pending"
    finally:
        redis_client.delete(other_key)


def _simulate_redis_error(monkeypatch):
    def boom():
        raise redis.ConnectionError("simulated unavailable")
    monkeypatch.setattr(idempotency, "_get_client_and_scripts", boom)


def test_redis_unavailable_fail_closed_raises(monkeypatch):
    monkeypatch.setattr(config, "CHAT_IDEMPOTENCY_FAILURE_MODE", "fail_closed")
    _simulate_redis_error(monkeypatch)
    with pytest.raises(idempotency.IdempotencyUnavailable):
        idempotency.begin(999000001, _rid(), _fp())


def test_redis_unavailable_fail_open_returns_bypass(monkeypatch):
    monkeypatch.setattr(config, "CHAT_IDEMPOTENCY_FAILURE_MODE", "fail_open")
    _simulate_redis_error(monkeypatch)
    decision = idempotency.begin(999000001, _rid(), _fp())
    assert decision.kind == "bypass"


def test_corrupt_record_fails_closed(redis_client, test_user_id, monkeypatch):
    monkeypatch.setattr(config, "CHAT_IDEMPOTENCY_FAILURE_MODE", "fail_closed")
    request_id = _rid()
    key = idempotency.key_for(test_user_id, request_id)
    redis_client.set(key, "not-a-hash")
    with pytest.raises(idempotency.IdempotencyUnavailable):
        idempotency.begin(test_user_id, request_id, _fp())
