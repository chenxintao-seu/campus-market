"""Day 14: SSE 流式聊天与取消回滚的确定性测试（不调真实模型）。"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from contextlib import contextmanager

import jwt
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
    FakeMessagesListChatModel,
)
from langchain_core.messages import AIMessage

from app import agent as agent_module
from app import config, idempotency, main as main_module, session_store, tools as tools_module


class ToolReadyListChatModel(FakeListChatModel):
    """可以接入 create_agent 的假流式模型（bind_tools 返回自己）。"""

    def bind_tools(self, tools, **kwargs):
        return self


class ToolReadyMessagesChatModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def make_headers(user_id: int) -> dict[str, str]:
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": str(user_id),
            "username": "day14_stream_tester",
            "role": "USER",
            "iat": now,
            "exp": now + 3600,
        },
        config.JWT_SECRET_BYTES,
        algorithm="HS256",
    )
    return {"Authorization": "Bearer " + token}


@contextmanager
def real_agent_client(tmp_path, monkeypatch, model, db_name="day14-stream.sqlite3"):
    monkeypatch.setattr(config, "AGENT_DB_PATH", tmp_path / db_name)
    monkeypatch.setattr(agent_module, "get_chat_model", lambda: model)
    with TestClient(main_module.app) as client:
        yield client


def create_conversation(client, headers) -> str:
    response = client.post("/api/agent/conversations", headers=headers, json={"title": "Day14 流式测试"})
    assert response.status_code == 201, response.text
    return response.json()["conversation_id"]


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        events.append((name, json.loads("\n".join(data_lines))))
    return events


def test_stream_success_done_and_idempotent_replay(tmp_path, monkeypatch, test_user_id):
    model = ToolReadyListChatModel(responses=["流式回答第一段"])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        body = {"conversation_id": cid, "message": "你好", "request_id": "req-stream-001"}
        response = client.post("/api/agent/chat/stream", headers=headers, json=body)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        events = parse_sse(response.text)
        names = [name for name, _ in events]
        assert names[0] == "delta" and names[-2:] == ["evidence", "done"]
        assert "error" not in names
        assert "".join(data["delta"] for name, data in events if name == "delta") == "流式回答第一段"
        done = events[-1][1]
        assert done["answer"] == "流式回答第一段"
        assert set(done) >= {"answer", "tool_trace", "sources", "items", "message_id"}
        assert isinstance(done["message_id"], str) and done["message_id"]

        paged = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 20, "include_evidence": "true"},
        )
        assert paged.status_code == 200
        paged_body = paged.json()
        assert paged_body["next_cursor"] is None
        assert [m["role"] for m in paged_body["messages"]] == ["user", "assistant"]
        assert paged_body["messages"][1]["message_id"] == done["message_id"]
        assert paged_body["messages"][1]["content"] == done["answer"]
        assert paged_body["messages"][1]["tool_trace"] == done["tool_trace"]
        assert paged_body["messages"][1]["sources"] == done["sources"]
        assert paged_body["messages"][1]["items"] == done["items"]

        legacy = client.get(f"/api/agent/conversations/{cid}/messages", headers=headers)
        assert legacy.status_code == 200
        assert legacy.json() == {
            "conversation_id": cid,
            "messages": [
                {"role": "user", "content": "你好"},
                {"role": "assistant", "content": "流式回答第一段"},
            ],
        }

        replay = client.post("/api/agent/chat/stream", headers=headers, json=body)
        assert replay.status_code == 200
        replay_events = parse_sse(replay.text)
        replay_done = replay_events[-1][1]
        assert replay_events[-1][0] == "done"
        assert replay_done["answer"] == done["answer"]
        assert replay_done["tool_trace"] == done["tool_trace"]
        assert replay_done["sources"] == done["sources"]
        assert replay_done["items"] == done["items"]
        history_after = client.get(f"/api/agent/conversations/{cid}/messages", headers=headers)
        assert len(history_after.json()["messages"]) == 2


def test_stream_requires_auth_and_keeps_422_before_stream(tmp_path, monkeypatch, test_user_id):
    model = ToolReadyListChatModel(responses=["不会被调用"])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        body = {"conversation_id": cid, "message": "你好"}
        assert client.post("/api/agent/chat/stream", json=body).status_code == 401
        bad = client.post("/api/agent/chat/stream", headers=headers, json={**body, "request_id": "has space"})
        assert bad.status_code == 422
        assert client.post(
            "/api/agent/chat/stream", headers=headers,
            json={"conversation_id": "0" * 32, "message": "你好"},
        ).status_code == 404


def test_stream_tool_events_and_final_evidence_match_paged_history(tmp_path, monkeypatch, test_user_id):
    item = {
        "id": 276,
        "title": "Day14 流式测试自行车",
        "price": 350.0,
        "status": 1,
        "categoryId": 2,
        "imageUrl": "/uploads/items/276.jpg",
    }

    def fake_get_json(url: str, params: dict | None = None) -> dict:
        if url.endswith("/api/items"):
            return {"code": 0, "data": {"records": [item], "total": 1}}
        raise AssertionError("未预期的商品 URL：" + url)

    monkeypatch.setattr(tools_module, "_get_json", fake_get_json)
    model = ToolReadyMessagesChatModel(responses=[
        AIMessage(content="", tool_calls=[{
            "name": "search_items",
            "args": {"keyword": "自行车"},
            "id": "call_day14_items",
            "type": "tool_call",
        }]),
        AIMessage(content="最终回答：找到了测试自行车。"),
    ])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        response = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": cid, "message": "找自行车", "request_id": "req-stream-tool"},
        )
        assert response.status_code == 200
        events = parse_sse(response.text)
        tool_events = [data for name, data in events if name == "tool"]
        assert [item["phase"] for item in tool_events] == ["started", "finished"]
        assert all(item["tool"] == "search_items" for item in tool_events)
        assert all(item["call_id"] == "call_day14_items" for item in tool_events)
        assert tool_events[0]["status"] == "running"
        assert tool_events[1]["status"] == "success"
        assert tool_events[0]["args_summary"] == "keyword=自行车"
        assert "找到 1 件商品" in tool_events[1]["result_summary"]
        done = [data for name, data in events if name == "done"][-1]
        assert done["answer"] == "最终回答：找到了测试自行车。"
        assert done["items"][0]["id"] == 276
        assert len(done["tool_trace"]) == 2

        history = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 20, "include_evidence": "true"},
        ).json()["messages"]
        assistant = history[1]
        assert assistant["message_id"] == done["message_id"]
        assert assistant["tool_trace"] == done["tool_trace"]
        assert assistant["items"] == done["items"]
        assert assistant["sources"] == done["sources"]
        assert "思维链" not in response.text


def test_stream_model_error_rolls_back_and_same_request_id_retries(
    tmp_path, monkeypatch, test_user_id, redis_client
):
    model = ToolReadyListChatModel(responses=["坏回答", "重试成功回答"], error_on_chunk_number=1)
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        body = {"conversation_id": cid, "message": "会失败的流", "request_id": "req-stream-fail"}
        failed = client.post("/api/agent/chat/stream", headers=headers, json=body)
        assert failed.status_code == 200
        events = parse_sse(failed.text)
        assert [name for name, _ in events] == ["delta", "error"]
        assert events[0][1]["delta"] == "坏"
        assert events[1][1]["code"] == "MODEL_ERROR"

        assert redis_client.exists(idempotency.key_for(test_user_id, body["request_id"])) == 0
        after_fail = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert after_fail == []

        model.error_on_chunk_number = None
        retried = client.post("/api/agent/chat/stream", headers=headers, json=body)
        retry_events = parse_sse(retried.text)
        retry_done = [data for name, data in retry_events if name == "done"][-1]
        assert retry_done["answer"] == "重试成功回答"
        after_retry = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert [m["role"] for m in after_retry] == ["user", "assistant"]
        assert after_retry[0]["content"] == "会失败的流"
        assert after_retry[1]["content"] == "重试成功回答"


def test_stream_generator_cancel_rolls_back_releases_lock_and_claim(
    tmp_path, monkeypatch, test_user_id, redis_client
):
    model = ToolReadyListChatModel(responses=["这是一段很长的回答", "取消后重试成功"])
    monkeypatch.setattr(config, "AGENT_DB_PATH", tmp_path / "day14-cancel.sqlite3")
    monkeypatch.setattr(agent_module, "get_chat_model", lambda: model)
    session_store.init_db()
    conversation = session_store.create_conversation(test_user_id, "模拟取消")
    request_id = "req-stream-cancel"
    fingerprint = idempotency.payload_fingerprint(
        conversation_id=conversation.id, message="慢慢回答", item_id=None
    )
    decision = idempotency.begin(test_user_id, request_id, fingerprint)
    assert decision.kind == "claimed"

    async def cancel_mid_stream():
        events = main_module._stream_chat_events(
            user_id=test_user_id,
            conversation_id=conversation.id,
            msg="慢慢回答",
            page_context=None,
            request_id=request_id,
            claim_id=decision.claim_id,
        )
        try:
            async for event, data in events:
                if event == "delta":
                    assert data["delta"]
                    break
            await events.aclose()
        finally:
            await agent_module.close_async_agent()

    asyncio.run(cancel_mid_stream())
    assert not agent_module.chat_lock.locked()
    assert redis_client.exists(idempotency.key_for(test_user_id, request_id)) == 0

    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model, db_name="day14-cancel.sqlite3") as client:
        messages_before_retry = client.get(
            f"/api/agent/conversations/{conversation.id}/messages", headers=headers
        ).json()["messages"]
        assert messages_before_retry == []
        retried = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": conversation.id, "message": "慢慢回答", "request_id": request_id},
        )
        retry_events = parse_sse(retried.text)
        done = [data for name, data in retry_events if name == "done"][-1]
        assert done["answer"] == "取消后重试成功"
        after_retry = client.get(
            f"/api/agent/conversations/{conversation.id}/messages", headers=headers
        ).json()["messages"]
        assert [m["role"] for m in after_retry] == ["user", "assistant"]


def test_stream_error_after_completed_turn_restores_old_snapshot(
    tmp_path, monkeypatch, test_user_id
):
    model = ToolReadyListChatModel(responses=["第一答", "坏回答", "重试成功"])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        first = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": cid, "message": "第一问", "request_id": "req-stream-keep1"},
        )
        assert parse_sse(first.text)[-1][0] == "done"
        before = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert [m["content"] for m in before] == ["第一问", "第一答"]

        model.error_on_chunk_number = 1
        body = {"conversation_id": cid, "message": "第二问", "request_id": "req-stream-keep2"}
        failed = client.post("/api/agent/chat/stream", headers=headers, json=body)
        assert [name for name, _ in parse_sse(failed.text)] == ["delta", "error"]
        after_failure = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert after_failure == before

        model.error_on_chunk_number = None
        retried = client.post("/api/agent/chat/stream", headers=headers, json=body)
        done = parse_sse(retried.text)[-1]
        assert done[0] == "done" and done[1]["answer"] == "重试成功"
        after_retry = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert [m["content"] for m in after_retry] == ["第一问", "第一答", "第二问", "重试成功"]


def test_old_json_and_stream_share_the_same_history(tmp_path, monkeypatch, test_user_id):
    model = ToolReadyListChatModel(responses=["旧JSON回答", "流式接续回答"])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        legacy = client.post(
            "/api/agent/chat",
            headers=headers,
            json={"conversation_id": cid, "message": "旧问题"},
        )
        assert legacy.status_code == 200
        assert set(legacy.json()) == {"answer", "tool_trace", "sources", "items"}
        assert legacy.json()["answer"] == "旧JSON回答"

        streamed = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": cid, "message": "新问题"},
        )
        assert parse_sse(streamed.text)[-1][1]["answer"] == "流式接续回答"
        history = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers,
            params={"limit": 20},
        ).json()["messages"]
        assert [m["content"] for m in history] == ["旧问题", "旧JSON回答", "新问题", "流式接续回答"]
        assert len({m["message_id"] for m in history}) == 4
