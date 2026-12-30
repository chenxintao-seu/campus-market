"""Day 15：回答反馈的 JWT/归属/快照/校验/重新生成语义（不调真实模型）。"""
from __future__ import annotations

import json
import sqlite3

from app import config
from tests.test_day14_stream import (
    ToolReadyListChatModel,
    create_conversation,
    make_headers,
    real_agent_client,
)


def _assistant_ids(client, headers, cid) -> list[str]:
    response = client.get(
        f"/api/agent/conversations/{cid}/messages",
        headers=headers,
        params={"limit": 100, "include_evidence": "true"},
    )
    assert response.status_code == 200, response.text
    return [m["message_id"] for m in response.json()["messages"] if m["role"] == "assistant"]


def _send(client, headers, cid, text):
    response = client.post(
        "/api/agent/chat/stream",
        headers=headers,
        json={"conversation_id": cid, "message": text},
    )
    assert response.status_code == 200, response.text
    assert "event: done" in response.text


def test_feedback_owner_validation_snapshot_and_upsert(tmp_path, monkeypatch, test_user_id):
    headers = make_headers(test_user_id)
    other_headers = make_headers(test_user_id + 1)
    model = ToolReadyListChatModel(responses=["可以评价的回答"])
    with real_agent_client(tmp_path, monkeypatch, model, db_name="day15-feedback.sqlite3") as client:
        cid = create_conversation(client, headers)
        _send(client, headers, cid, "这个问题值得反馈吗？")
        base = f"/api/agent/conversations/{cid}/feedback"
        history_page = client.get(
            f"/api/agent/conversations/{cid}/messages",
            headers=headers,
            params={"limit": 20, "include_evidence": "true"},
        ).json()
        assistant = next(m for m in history_page["messages"] if m["role"] == "assistant")
        user = next(m for m in history_page["messages"] if m["role"] == "user")
        mid = assistant["message_id"]

        assert client.get(base).status_code == 401
        assert client.put(
            f"{base}/{mid}", json={"rating": "up"}
        ).status_code == 401
        assert client.get(base, headers=other_headers).status_code == 404
        assert client.put(
            f"{base}/{mid}", headers=other_headers, json={"rating": "up"}
        ).status_code == 404
        assert client.put(
            f"{base}/{user['message_id']}", headers=headers, json={"rating": "up"}
        ).status_code == 404
        assert client.put(
            f"{base}/not-a-real-message", headers=headers, json={"rating": "up"}
        ).status_code == 404
        assert client.put(
            f"{base}/{mid}", headers=headers, json={"rating": "down"}
        ).status_code == 422
        assert client.put(
            f"{base}/{mid}", headers=headers,
            json={"rating": "down", "category": "乱填的分类"},
        ).status_code == 422
        assert client.put(
            f"{base}/{mid}", headers=headers,
            json={"rating": "down", "category": "其他", "note": "x" * 501},
        ).status_code == 422
        assert client.put(
            f"{base}/{mid}", headers=headers,
            json={"rating": "up", "note": "点赞不该带备注"},
        ).status_code == 422

        empty = client.get(base, headers=headers)
        assert empty.status_code == 200
        assert empty.json() == {"conversation_id": cid, "items": []}

        up = client.put(f"{base}/{mid}", headers=headers, json={"rating": "up"})
        assert up.status_code == 200, up.text
        first = up.json()
        assert first["message_id"] == mid and first["rating"] == "up"
        assert first["category"] is None and first["note"] is None
        assert first["feedback_id"].startswith("fb_")

        down = client.put(
            f"{base}/{mid}", headers=headers,
            json={"rating": "down", "category": "引用不对", "note": "  来源小节对不上  "},
        )
        assert down.status_code == 200, down.text
        second = down.json()
        assert second["feedback_id"] == first["feedback_id"]
        assert second["created_at"] == first["created_at"]
        assert second["category"] == "引用不对"
        assert second["note"] == "来源小节对不上"

        listed = client.get(base, headers=headers)
        assert listed.status_code == 200
        assert len(listed.json()["items"]) == 1
        assert listed.json()["items"][0]["rating"] == "down"

        # 数据库也只有一行，快照来自服务端历史而不是请求体。
        conn = sqlite3.connect(config.AGENT_DB_PATH)
        try:
            row = conn.execute(
                "SELECT user_id, rating, category, note, snapshot_json FROM assistant_feedback"
            ).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0]
        finally:
            conn.close()
        assert count == 1
        assert row[0] == test_user_id and row[1] == "down" and row[2] == "引用不对"
        snapshot = json.loads(row[4])
        assert snapshot["question"] == "这个问题值得反馈吗？"
        assert snapshot["answer"] == "可以评价的回答"
        assert snapshot["sources"] == [] and snapshot["items"] == []
        assert isinstance(snapshot["tool_trace"], list)
        assert "Authorization" not in json.dumps(snapshot, ensure_ascii=False)
        assert "token" not in row[4].lower()
        assert "问题不值得反馈" not in row[4]

        # 改成点赞：同一行更新，分类/备注清空。
        up2 = client.put(f"{base}/{mid}", headers=headers, json={"rating": "up"})
        assert up2.status_code == 200
        assert up2.json()["feedback_id"] == first["feedback_id"]
        assert up2.json()["category"] is None and up2.json()["note"] is None
        listed = client.get(base, headers=headers).json()["items"]
        assert len(listed) == 1 and listed[0]["rating"] == "up"

        deleted = client.delete(f"/api/agent/conversations/{cid}", headers=headers)
        assert deleted.status_code == 204
        assert client.get(base, headers=headers).status_code == 404
        conn = sqlite3.connect(config.AGENT_DB_PATH)
        try:
            assert conn.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0] == 0
        finally:
            conn.close()


def test_regenerated_answer_has_fresh_feedback_target(tmp_path, monkeypatch, test_user_id):
    headers = make_headers(test_user_id)
    model = ToolReadyListChatModel(responses=["旧回答", "重新生成的新回答"])
    with real_agent_client(tmp_path, monkeypatch, model, db_name="day15-feedback-regen.sqlite3") as client:
        cid = create_conversation(client, headers)
        _send(client, headers, cid, "请回答我")
        old_mid = _assistant_ids(client, headers, cid)[0]
        url = f"/api/agent/conversations/{cid}/feedback/{old_mid}"
        assert client.put(url, headers=headers, json={"rating": "up"}).status_code == 200

        regen = client.post(
            "/api/agent/chat/regenerate",
            headers=headers,
            json={"conversation_id": cid, "message_id": old_mid},
        )
        assert regen.status_code == 200, regen.text
        new_mid = regen.json()["message_id"]
        assert new_mid != old_mid

        # 旧回答已离开当前可见历史，不能再被修改反馈；历史行仍留给复盘。
        assert client.put(url, headers=headers, json={"rating": "up"}).status_code == 404
        ok = client.put(
            f"/api/agent/conversations/{cid}/feedback/{new_mid}",
            headers=headers,
            json={"rating": "up"},
        )
        assert ok.status_code == 200
        items = client.get(
            f"/api/agent/conversations/{cid}/feedback", headers=headers
        ).json()["items"]
        assert {item["message_id"] for item in items} == {old_mid, new_mid}
