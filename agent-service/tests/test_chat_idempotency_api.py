"""Day 13 第 2 步：把 request_id 接进 /api/agent/chat 的 HTTP 层自检。

使用 TestClient + 临时 SQLite + 假图 + 真实本机 Redis；
不调用真实模型，不访问 Spring Boot，不写 data/agent.sqlite3。
"""
from __future__ import annotations

import secrets
import threading
import time
from types import SimpleNamespace

import jwt
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

from app import agent as agent_module
from app import config, idempotency, main as main_module


class FakeGraph:
    """假图：记录 invoke 次数，返回固定的一条带工具证据的本轮消息。"""

    def __init__(self, responder=None):
        self.calls: list[dict] = []
        self.lock = threading.Lock()
        self.responder = responder

    def get_state(self, thread_config):
        return SimpleNamespace(values={"messages": []})

    def invoke(self, payload, thread_config, **kwargs):
        with self.lock:
            self.calls.append({"payload": payload, "config": thread_config, "kwargs": kwargs})
            number = len(self.calls)
        if self.responder is not None:
            return self.responder(number)
        return {"messages": _turn_messages(f"第 {number} 次回答")}


def _turn_messages(answer: str = "第一次回答") -> list:
    call_item = AIMessage(
        content="",
        tool_calls=[{
            "name": "search_items",
            "args": {"keyword": "自行车"},
            "id": "call_items",
            "type": "tool_call",
        }],
    )
    item_result = ToolMessage(
        content="找到 1 件商品：真实搜索哨兵自行车",
        name="search_items",
        tool_call_id="call_items",
        artifact={
            "status": "success",
            "items": [{
                "id": 276, "title": "真实搜索哨兵自行车", "price": 350.0,
                "status": 1, "categoryId": 2, "imageUrl": "/uploads/items/276.jpg",
            }],
        },
    )
    call_kb = AIMessage(
        content="",
        tool_calls=[{
            "name": "search_knowledge",
            "args": {"query": "见面安全"},
            "id": "call_kb",
            "type": "tool_call",
        }],
    )
    kb_result = ToolMessage(
        content="知识片段：选白天、人多、有监控的公共场所。",
        name="search_knowledge",
        tool_call_id="call_kb",
        artifact={
            "status": "success",
            "sources": [{
                "doc_title": "线下见面安全",
                "section": "地点与时间",
                "source": "CampusTrade 项目自拟演示知识库（非官方）",
                "updated_at": "2026-12-30",
                "snippets": [{"chunk_id": "kb-04-s01-c01", "text": "选人多的地方。"}],
            }],
        },
    )
    return [call_item, item_result, call_kb, kb_result, AIMessage(content=answer)]


class FakeAPITimeoutError(openai.APITimeoutError):
    def __init__(self):
        pass


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AGENT_DB_PATH", tmp_path / "day13-chat.sqlite3")
    monkeypatch.setattr(agent_module, "start_agent", lambda: None)
    monkeypatch.setattr(agent_module, "close_agent", lambda: None)
    with TestClient(main_module.app) as client:
        yield client


@pytest.fixture
def auth_headers(test_user_id):
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": str(test_user_id),
            "username": "day13_api_tester",
            "role": "USER",
            "iat": now,
            "exp": now + 3600,
        },
        config.JWT_SECRET_BYTES,
        algorithm="HS256",
    )
    return {"Authorization": "Bearer " + token}


def _create_conversation(client, headers, title="Day13 API 测试") -> str:
    response = client.post("/api/agent/conversations", headers=headers, json={"title": title})
    assert response.status_code == 201
    return response.json()["conversation_id"]


def _rid() -> str:
    return "req-" + secrets.token_hex(12)


def test_request_id_success_and_replay_use_first_result(api_client, auth_headers, test_user_id, redis_client, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    body = {"conversation_id": conversation_id, "message": "帮我找自行车", "request_id": request_id}

    first = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert first.status_code == 200
    first_body = first.json()
    assert set(first_body) == {"answer", "tool_trace", "sources", "items"}
    assert first_body["answer"] == "第 1 次回答"
    assert len(first_body["tool_trace"]) == 4
    assert first_body["items"][0]["id"] == 276
    assert first_body["sources"][0]["doc_title"] == "线下见面安全"
    assert len(graph.calls) == 1
    key = idempotency.key_for(test_user_id, request_id)
    assert redis_client.hget(key, "state") == "done"

    replay = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert replay.status_code == 200
    assert replay.json() == first_body
    assert len(graph.calls) == 1


def test_without_request_id_stays_legacy_and_creates_no_record(api_client, auth_headers, test_user_id, redis_client, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    body = {"conversation_id": conversation_id, "message": "旧客户端问题"}

    first = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    second = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert first.status_code == 200 and second.status_code == 200
    assert set(first.json()) == {"answer", "tool_trace", "sources", "items"}
    assert len(graph.calls) == 2
    prefix = f"{idempotency.KEY_PREFIX}{test_user_id}:"
    assert list(redis_client.scan_iter(match=prefix + "*")) == []


def test_conflict_returns_409_without_second_model_call(api_client, auth_headers, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    first = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "第一条", "request_id": request_id,
    })
    assert first.status_code == 200

    conflict = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "不同的内容", "request_id": request_id,
    })
    assert conflict.status_code == 409
    assert conflict.json() == {
        "detail": "同一 request_id 已用于不同的请求内容，请重新发送。",
        "code": "IDEMPOTENCY_MISMATCH",
    }
    assert len(graph.calls) == 1
    again = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "第一条", "request_id": request_id,
    })
    assert again.status_code == 200 and again.json() == first.json()


def test_pending_duplicate_returns_409_without_model_call(api_client, auth_headers, test_user_id, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    message = "还在处理的请求"
    fingerprint = idempotency.payload_fingerprint(
        conversation_id=conversation_id, message=message, item_id=None
    )
    claimed = idempotency.begin(test_user_id, request_id, fingerprint)
    assert claimed.kind == "claimed"

    response = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": message, "request_id": request_id,
    })
    assert response.status_code == 409
    assert response.json() == {
        "detail": "相同请求正在处理中，请稍后重试。",
        "code": "IDEMPOTENCY_IN_PROGRESS",
    }
    assert len(graph.calls) == 0


def test_invalid_request_id_is_422_before_model(api_client, auth_headers, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    for bad_id in ("has space", "x" * 65, ""):
        response = api_client.post("/api/agent/chat", headers=auth_headers, json={
            "conversation_id": conversation_id, "message": "你好", "request_id": bad_id,
        })
        assert response.status_code == 422
    assert len(graph.calls) == 0


def test_validation_failure_releases_claim(api_client, auth_headers, test_user_id, redis_client, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    request_id = _rid()
    missing = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": "0" * 32, "message": "找不到会话", "request_id": request_id,
    })
    assert missing.status_code == 404 and missing.json() == {"detail": "会话不存在"}
    assert redis_client.exists(idempotency.key_for(test_user_id, request_id)) == 0
    assert len(graph.calls) == 0

    conversation_id = _create_conversation(api_client, auth_headers)
    retried = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "找不到会话", "request_id": request_id,
    })
    assert retried.status_code == 200
    assert len(graph.calls) == 1


def test_idempotency_unavailable_returns_503_and_no_model_call(api_client, auth_headers, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)

    def unavailable(*args, **kwargs):
        raise idempotency.IdempotencyUnavailable("simulated")

    monkeypatch.setattr(idempotency, "begin", unavailable)
    response = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "幂等坏了", "request_id": _rid(),
    })
    assert response.status_code == 503
    assert response.json() == {
        "detail": "幂等保护服务暂不可用，请稍后重试。",
        "code": "IDEMPOTENCY_UNAVAILABLE",
    }
    assert len(graph.calls) == 0


def test_model_timeout_new_path_is_504_and_retry_same_id_is_allowed(api_client, auth_headers, test_user_id, redis_client, monkeypatch):
    def responder(number):
        if number == 1:
            raise FakeAPITimeoutError()
        return {"messages": _turn_messages("重试后成功")}

    graph = FakeGraph(responder=responder)
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    body = {"conversation_id": conversation_id, "message": "会超时的问题", "request_id": request_id}

    first = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert first.status_code == 504
    assert first.json() == {"detail": "模型响应超时，请稍后重试。", "code": "MODEL_TIMEOUT"}
    assert redis_client.exists(idempotency.key_for(test_user_id, request_id)) == 0

    retried = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert retried.status_code == 200 and retried.json()["answer"] == "重试后成功"
    assert len(graph.calls) == 2


def test_model_failure_without_request_id_keeps_legacy_200_text(api_client, auth_headers, monkeypatch):
    def responder(number):
        raise RuntimeError("simulated model failure")

    graph = FakeGraph(responder=responder)
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    response = api_client.post("/api/agent/chat", headers=auth_headers, json={
        "conversation_id": conversation_id, "message": "旧路模型失败",
    })
    assert response.status_code == 200
    assert response.json() == {
        "answer": "服务内部错误，请稍后重试。",
        "tool_trace": [],
        "sources": [],
        "items": [],
    }


def test_concurrent_same_request_returns_409_then_replays_after_completion(
    api_client, auth_headers, test_user_id, redis_client, monkeypatch
):
    started = threading.Event()
    release = threading.Event()

    def responder(number):
        started.set()
        if not release.wait(timeout=15):
            raise RuntimeError("测试没有及时放开被阻塞的假图")
        return {"messages": _turn_messages("并发只执行一次")}

    graph = FakeGraph(responder=responder)
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    body = {"conversation_id": conversation_id, "message": "并发重复", "request_id": request_id}

    holder: dict = {}

    def run_first():
        try:
            holder["response"] = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
        except BaseException as exc:  # 把线程里的异常带回主线程
            holder["error"] = exc

    worker = threading.Thread(target=run_first, name="day13-first-chat", daemon=True)
    worker.start()
    try:
        assert started.wait(10), "首个请求没有进入 graph.invoke"
        duplicate = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
        assert duplicate.status_code == 409
        assert duplicate.json() == {
            "detail": "相同请求正在处理中，请稍后重试。",
            "code": "IDEMPOTENCY_IN_PROGRESS",
        }
        assert len(graph.calls) == 1
        assert redis_client.hget(idempotency.key_for(test_user_id, request_id), "state") == "pending"
    finally:
        release.set()
        worker.join(timeout=15)

    assert not worker.is_alive()
    assert "error" not in holder
    first = holder["response"]
    assert first.status_code == 200
    assert first.json()["answer"] == "并发只执行一次"

    replay = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert len(graph.calls) == 1


def test_ttl_expiry_treats_same_request_id_as_a_new_request(
    api_client, auth_headers, test_user_id, redis_client, monkeypatch
):
    monkeypatch.setattr(config, "CHAT_IDEMPOTENCY_TTL_SECONDS", 1)
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers)
    request_id = _rid()
    body = {"conversation_id": conversation_id, "message": "到期后重问", "request_id": request_id}

    first = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert first.status_code == 200
    assert first.json()["answer"] == "第 1 次回答"
    key = idempotency.key_for(test_user_id, request_id)
    assert 0 < redis_client.ttl(key) <= 1

    deadline = time.monotonic() + 4
    while redis_client.exists(key) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert redis_client.exists(key) == 0

    second = api_client.post("/api/agent/chat", headers=auth_headers, json=body)
    assert second.status_code == 200
    assert second.json()["answer"] == "第 2 次回答"
    assert second.json() != first.json()
    assert len(graph.calls) == 2


def test_conflict_also_covers_conversation_and_item_id(api_client, auth_headers, monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(agent_module, "get_agent", lambda: graph)
    conversation_id = _create_conversation(api_client, auth_headers, "第一会话")
    other_conversation_id = _create_conversation(api_client, auth_headers, "第二会话")
    request_id = _rid()
    base = {"conversation_id": conversation_id, "message": "基准请求", "request_id": request_id}
    assert api_client.post("/api/agent/chat", headers=auth_headers, json=base).status_code == 200

    other_conversation = {**base, "conversation_id": other_conversation_id}
    by_conversation = api_client.post("/api/agent/chat", headers=auth_headers, json=other_conversation)
    assert by_conversation.status_code == 409
    assert by_conversation.json()["code"] == "IDEMPOTENCY_MISMATCH"

    by_item = api_client.post("/api/agent/chat", headers=auth_headers, json={**base, "item_id": 501})
    assert by_item.status_code == 409
    assert by_item.json()["code"] == "IDEMPOTENCY_MISMATCH"
    assert len(graph.calls) == 1
