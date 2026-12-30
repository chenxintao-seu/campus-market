"""Day 14: 后端重新生成语义（从原问题 checkpoint 继续，不新增 user 消息）。"""
from __future__ import annotations

from tests.test_day14_stream import (
    ToolReadyListChatModel,
    create_conversation,
    make_headers,
    parse_sse,
    real_agent_client,
)


def _stream_chat(client, headers, cid, message, request_id=None):
    body = {"conversation_id": cid, "message": message}
    if request_id is not None:
        body["request_id"] = request_id
    response = client.post("/api/agent/chat/stream", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return parse_sse(response.text)


def _history(client, headers, cid):
    response = client.get(
        f"/api/agent/conversations/{cid}/messages",
        headers=headers,
        params={"limit": 100, "include_evidence": "true"},
    )
    assert response.status_code == 200, response.text
    return response.json()["messages"]


def test_regenerate_replaces_latest_without_new_user_and_reuses_idempotency(
    tmp_path, monkeypatch, test_user_id
):
    model = ToolReadyListChatModel(responses=[
        "原回答", "重新生成的回答", "第二问的回答", "失败的重生回答", "重试成功的重生回答",
    ])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        first_done = _stream_chat(client, headers, cid, "第一问", "req-first")[-1][1]
        old_mid = first_done["message_id"]
        before = _history(client, headers, cid)
        assert [m["content"] for m in before] == ["第一问", "原回答"]
        user_id_before = before[0]["message_id"]

        regen_body = {
            "conversation_id": cid,
            "message_id": old_mid,
            "request_id": "req-regen-1",
        }
        regen = client.post(
            "/api/agent/chat/regenerate/stream", headers=headers, json=regen_body,
        )
        assert regen.status_code == 200
        assert regen.headers["content-type"].startswith("text/event-stream")
        regen_events = parse_sse(regen.text)
        assert [name for name, _ in regen_events][-2:] == ["evidence", "done"]
        regen_done = regen_events[-1][1]
        assert regen_done["answer"] == "重新生成的回答"
        assert "".join(d["delta"] for n, d in regen_events if n == "delta") == "重新生成的回答"
        assert regen_done["replaced_message_id"] == old_mid
        assert regen_done["message_id"] and regen_done["message_id"] != old_mid
        new_mid = regen_done["message_id"]

        after = _history(client, headers, cid)
        assert [m["role"] for m in after] == ["user", "assistant"]
        assert after[0]["message_id"] == user_id_before
        assert after[0]["content"] == "第一问"
        assert after[1]["content"] == "重新生成的回答"
        assert after[1]["message_id"] == new_mid
        assert old_mid not in [m["message_id"] for m in after]
        assert sum(1 for m in after if m["role"] == "user") == 1

        replay = client.post(
            "/api/agent/chat/regenerate/stream", headers=headers, json=regen_body,
        )
        assert replay.status_code == 200
        assert parse_sse(replay.text)[-1] == ("done", regen_done)
        assert _history(client, headers, cid) == after

        second_done = _stream_chat(client, headers, cid, "第二问", "req-second")[-1][1]
        second_mid = second_done["message_id"]
        four = _history(client, headers, cid)
        assert [m["content"] for m in four] == ["第一问", "重新生成的回答", "第二问", "第二问的回答"]

        # 已替换的旧 id 和“上一条不是最新”的 id 都不能重答。
        for stale_id, rid in [(old_mid, "req-stale-old"), (new_mid, "req-stale-prev")]:
            stale = client.post(
                "/api/agent/chat/regenerate/stream",
                headers=headers,
                json={"conversation_id": cid, "message_id": stale_id, "request_id": rid},
            )
            assert stale.status_code == 200
            stale_events = parse_sse(stale.text)
            assert [n for n, _ in stale_events] == ["error"]
            assert stale_events[0][1]["code"] == "REGENERATE_NOT_LATEST"
        assert _history(client, headers, cid) == four

        # 最新回答重新生成中途失败：旧回答与消息 id 完整保留，同 id 可重试。
        model.error_on_chunk_number = 1
        fail_body = {
            "conversation_id": cid, "message_id": second_mid, "request_id": "req-regen-fail",
        }
        failed = client.post(
            "/api/agent/chat/regenerate/stream", headers=headers, json=fail_body,
        )
        failed_events = parse_sse(failed.text)
        assert [n for n, _ in failed_events] == ["delta", "error"]
        assert failed_events[-1][1]["code"] == "MODEL_ERROR"
        assert _history(client, headers, cid) == four
        assert four[-1]["message_id"] == second_mid

        model.error_on_chunk_number = None
        retried = client.post(
            "/api/agent/chat/regenerate/stream", headers=headers, json=fail_body,
        )
        retry_done = parse_sse(retried.text)[-1][1]
        assert retry_done["answer"] == "重试成功的重生回答"
        assert retry_done["replaced_message_id"] == second_mid
        final = _history(client, headers, cid)
        assert len(final) == 4 and [m["role"] for m in final] == ["user", "assistant", "user", "assistant"]
        assert [m["content"] for m in final] == [
            "第一问", "重新生成的回答", "第二问", "重试成功的重生回答",
        ]
        assert final[-1]["message_id"] == retry_done["message_id"]
        assert final[-1]["message_id"] != second_mid

        # 重新生成已经完成后，同一个 request_id 换一个目标算载荷冲突。
        conflict = client.post(
            "/api/agent/chat/regenerate/stream",
            headers=headers,
            json={
                "conversation_id": cid,
                "message_id": retry_done["message_id"],
                "request_id": "req-regen-fail",
            },
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "IDEMPOTENCY_MISMATCH"


def test_regenerate_json_fallback_and_http_errors(tmp_path, monkeypatch, test_user_id):
    model = ToolReadyListChatModel(responses=[
        "JSON 回退前的回答", "第二问的回答", "JSON 回退的回答",
    ])
    headers = make_headers(test_user_id)
    with real_agent_client(tmp_path, monkeypatch, model) as client:
        cid = create_conversation(client, headers)
        first_mid = _stream_chat(client, headers, cid, "第一问")[-1][1]["message_id"]
        second_mid = _stream_chat(client, headers, cid, "第二问")[-1][1]["message_id"]
        body = {
            "conversation_id": cid, "message_id": second_mid, "request_id": "req-regen-json",
        }
        response = client.post("/api/agent/chat/regenerate", headers=headers, json=body)
        assert response.status_code == 200
        result = response.json()
        assert result["answer"] == "JSON 回退的回答"
        assert result["replaced_message_id"] == second_mid
        assert result["message_id"] != second_mid
        history = _history(client, headers, cid)
        assert [m["content"] for m in history] == [
            "第一问", "JSON 回退前的回答", "第二问", "JSON 回退的回答",
        ]
        assert sum(1 for m in history if m["role"] == "user") == 2

        replay = client.post("/api/agent/chat/regenerate", headers=headers, json=body)
        assert replay.status_code == 200 and replay.json() == result
        assert _history(client, headers, cid) == history

        stale = client.post(
            "/api/agent/chat/regenerate",
            headers=headers,
            json={"conversation_id": cid, "message_id": first_mid, "request_id": "req-regen-json-stale"},
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "REGENERATE_NOT_LATEST"

        cross_operation = client.post(
            "/api/agent/chat/stream",
            headers=headers,
            json={
                "conversation_id": cid, "message": "同编号但它不是重新生成",
                "request_id": "req-regen-json",
            },
        )
        assert cross_operation.status_code == 409
        assert cross_operation.json()["code"] == "IDEMPOTENCY_MISMATCH"
