"""Day 14: 历史分页、稳定游标与旧形状兼容。"""
from __future__ import annotations

from pydantic import Field

from app import session_store, tools as tools_module
from app.session_api import _encode_cursor
from tests.test_day14_stream import (
    ToolReadyListChatModel,
    create_conversation,
    make_headers,
    parse_sse,
    real_agent_client,
)


def _stream_ok(client, headers, cid, message):
    response = client.post(
        "/api/agent/chat/stream",
        headers=headers,
        json={"conversation_id": cid, "message": message},
    )
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


class RecordingListChatModel(ToolReadyListChatModel):
    """记录每次模型收到的消息（用于看上下文，不调用真实模型）。"""

    seen: list = Field(default_factory=list)

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append([(getattr(m, "type", ""), str(getattr(m, "content", ""))) for m in messages])
        yield from super()._stream(messages, stop=stop, run_manager=run_manager, **kwargs)

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append([(getattr(m, "type", ""), str(getattr(m, "content", ""))) for m in messages])
        async for chunk in super()._astream(messages, stop=stop, run_manager=run_manager, **kwargs):
            yield chunk


def test_history_pages_are_complete_and_old_cursor_survives_appends(
    tmp_path, monkeypatch, test_user_id
):
    model = ToolReadyListChatModel(responses=[f"回答-{i}" for i in range(7)])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        for index in range(5):
            _stream_ok(client, headers, cid, f"问题-{index}")

        full = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 100, "include_evidence": "true"},
        )
        assert full.status_code == 200
        full_body = full.json()
        assert full_body["next_cursor"] is None
        assert len(full_body["messages"]) == 10
        assert all(m.get("message_id") for m in full_body["messages"])
        ids = [m["message_id"] for m in full_body["messages"]]
        assert len(ids) == len(set(ids))

        first = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 4, "include_evidence": "true"},
        ).json()
        assert len(first["messages"]) == 4
        assert first["next_cursor"] is not None
        assert [m["content"] for m in first["messages"]] == [
            "问题-3", "回答-3", "问题-4", "回答-4",
        ]
        saved_cursor = first["next_cursor"]

        second = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 4, "include_evidence": "true", "cursor": saved_cursor},
        ).json()
        assert [m["content"] for m in second["messages"]] == [
            "问题-1", "回答-1", "问题-2", "回答-2",
        ]
        assert second["next_cursor"] is not None
        third = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 4, "include_evidence": "true", "cursor": second["next_cursor"]},
        ).json()
        assert [m["content"] for m in third["messages"]] == ["问题-0", "回答-0"]
        assert third["next_cursor"] is None

        assembled = third["messages"] + second["messages"] + first["messages"]
        assert assembled == full_body["messages"]
        assert len({m["message_id"] for m in assembled}) == 10

        # 取完第一页后追加第二轮新消息：旧游标必须仍指向原边界，不重不漏。
        _stream_ok(client, headers, cid, "问题-5")
        after_append = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 4, "include_evidence": "true", "cursor": saved_cursor},
        )
        assert after_append.status_code == 200
        assert after_append.json()["messages"] == second["messages"]

        latest = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 4, "include_evidence": "true"},
        ).json()
        assert [m["content"] for m in latest["messages"]] == [
            "问题-4", "回答-4", "问题-5", "回答-5",
        ]
        assert latest["next_cursor"] != saved_cursor

        # 旧调用不传 limit 时不带任何新字段。
        legacy = client.get(f"/api/agent/conversations/{cid}/messages", headers=headers).json()
        assert set(legacy) == {"conversation_id", "messages"}
        assert all(set(m) == {"role", "content"} for m in legacy["messages"])
        assert len(legacy["messages"]) == 12


def test_history_cursor_validation_and_include_evidence(tmp_path, monkeypatch, test_user_id):
    model = ToolReadyListChatModel(responses=["第一答"])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        _stream_ok(client, headers, cid, "第一问")
        base = f"/api/agent/conversations/{cid}/messages"

        assert client.get(base, headers=headers, params={"limit": 0}).status_code == 422
        assert client.get(base, headers=headers, params={"limit": 101}).status_code == 422
        assert client.get(base, headers=headers, params={"cursor": "not-a-cursor"}).status_code == 422
        assert client.get(base, headers=headers, params={"limit": 20, "cursor": "not-a-cursor"}).status_code == 400
        assert client.get(base, headers=headers, params={"limit": 20, "cursor": "AAAA"}).status_code == 400

        other = create_conversation(client, headers)
        cross_cursor = _encode_cursor(cid, 1)
        assert client.get(
            base, headers=headers, params={"limit": 20, "cursor": cross_cursor},
        ).status_code == 200
        cross = client.get(
            f"/api/agent/conversations/{other}/messages",
            headers=headers,
            params={"limit": 20, "cursor": cross_cursor},
        )
        assert cross.status_code == 400

        legacy_evidence = client.get(
            base, headers=headers, params={"include_evidence": "true"},
        ).json()["messages"][1]
        assert set(legacy_evidence) == {"role", "content", "tool_trace", "sources", "items"}
        paged_evidence = client.get(
            base, headers=headers, params={"limit": 20, "include_evidence": "true"},
        ).json()["messages"][1]
        assert paged_evidence["message_id"]
        assert {k: v for k, v in paged_evidence.items() if k != "message_id"} == legacy_evidence
        paged_no_evidence = client.get(base, headers=headers, params={"limit": 20}).json()["messages"][1]
        assert set(paged_no_evidence) == {"role", "content", "message_id"}
        assert paged_no_evidence["message_id"] == paged_evidence["message_id"]


def _public_item(item_id: int, price: float) -> dict:
    return {
        "id": item_id,
        "sellerId": 7,
        "seller": {"id": 7, "nickname": "公开卖家昵称"},
        "categoryId": 3,
        "title": f"公开上下文商品-{item_id}",
        "description": "公开描述：只应来自 Spring Boot 公开接口。",
        "price": price,
        "status": 1,
        "imageUrl": f"/uploads/items/{item_id}.jpg",
    }


def test_conversation_context_is_persisted_revalidated_and_clearable(
    tmp_path, monkeypatch, test_user_id
):
    prices = {501: 10.0, 777: 88.0}
    missing: set[int] = {999}
    calls: list[int] = []

    def fake_fetch(item_id: int) -> dict:
        calls.append(item_id)
        if item_id in missing:
            raise tools_module.PublicItemNotFound(f"商品 {item_id} 不存在或已被删除")
        return _public_item(item_id, prices[item_id])

    monkeypatch.setattr(tools_module, "fetch_public_item", fake_fetch)
    model = RecordingListChatModel(responses=["用保存上下文的回答", "用一次性上下文的回答", "清除后再问的回答"])
    headers = make_headers(test_user_id)
    other_headers = make_headers(test_user_id + 1)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        context_url = f"/api/agent/conversations/{cid}/context"

        empty = client.get(context_url, headers=headers)
        assert empty.status_code == 200
        assert empty.json() == {
            "conversation_id": cid, "context_item_id": None, "available": False, "item": None,
        }

        saved = client.put(context_url, headers=headers, json={"item_id": 501})
        assert saved.status_code == 200
        body = saved.json()
        assert body["context_item_id"] == 501 and body["available"] is True
        assert body["item"]["id"] == 501 and body["item"]["price"] == 10.0
        assert body["item"]["title"] == "公开上下文商品-501"
        assert calls[-1] == 501

        # 别人的身份不能读/改/清这个会话；不存在的商品不会覆盖已保存值。
        assert client.get(context_url, headers=other_headers).status_code == 404
        assert client.put(context_url, headers=other_headers, json={"item_id": 777}).status_code == 404
        assert client.delete(context_url, headers=other_headers).status_code == 404
        bad_save = client.put(context_url, headers=headers, json={"item_id": 999})
        assert bad_save.status_code == 404
        assert session_store.get_context_item_id(test_user_id, cid) == 501

        other_cid = create_conversation(client, headers)
        other_context = client.get(
            f"/api/agent/conversations/{other_cid}/context", headers=headers,
        ).json()
        assert other_context["context_item_id"] is None

        # 保存后即使不传 item_id，也应在每轮重新调用公开商品接口。
        prices[501] = 20.0
        calls.clear()
        reply = _stream_ok(client, headers, cid, "这个商品现在多少钱？")
        assert reply[-1][0] == "done" and reply[-1][1]["answer"] == "用保存上下文的回答"
        assert calls == [501]
        last_prompt = "\n".join(text for _, text in model.seen[-1])
        assert "价格：20.0元" in last_prompt and "价格：10.0元" not in last_prompt

        # 旧 item_id 是当轮覆盖：用 777 的公开资料回答，但保存值保持 501。
        calls.clear()
        override = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": cid, "message": "看这件", "item_id": 777},
        )
        assert override.status_code == 200
        assert parse_sse(override.text)[-1][1]["answer"] == "用一次性上下文的回答"
        assert calls == [777]
        assert session_store.get_context_item_id(test_user_id, cid) == 501

        # 商品后来被删除：GET 仍保留 id 但标记不可用；聊天在模型前 404，不静默清除。
        missing.add(501)
        deleted = client.get(context_url, headers=headers)
        assert deleted.status_code == 200
        assert deleted.json()["context_item_id"] == 501
        assert deleted.json()["available"] is False and deleted.json()["item"] is None
        seen_before = len(model.seen)
        history_before = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        failed = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={"conversation_id": cid, "message": "还查得到吗"},
        )
        assert failed.status_code == 404
        assert "商品" in failed.json()["detail"]
        assert len(model.seen) == seen_before
        history_after_failure = client.get(
            f"/api/agent/conversations/{cid}/messages", headers=headers
        ).json()["messages"]
        assert history_after_failure == history_before

        cleared = client.delete(context_url, headers=headers)
        assert cleared.status_code == 200
        assert cleared.json()["context_item_id"] is None
        assert cleared.json()["available"] is False
        calls.clear()
        after_clear = _stream_ok(client, headers, cid, "清除后再问")
        assert after_clear[-1][1]["answer"] == "清除后再问的回答"
        assert calls == []

        # 清除后 GET 也只是空上下文；删除会话时上下文一并清掉。
        assert client.get(context_url, headers=headers).json()["context_item_id"] is None
        assert client.put(context_url, headers=headers, json={"item_id": 777}).status_code == 200
        assert session_store.get_context_item_id(test_user_id, cid) == 777
        assert client.delete(f"/api/agent/conversations/{cid}", headers=headers).status_code == 204
        assert session_store.get_context_item_id(test_user_id, cid) is None
