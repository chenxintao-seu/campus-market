"""Day 15：差评导出只导 down、脱敏且不泄露数据库身份列。"""
from __future__ import annotations

import json

from eval.export_bad_feedback import build_export_rows, redact_text, write_jsonl


def test_export_bad_feedback_is_allowlisted_redacted_and_jsonl(tmp_path, monkeypatch):
    from app import config, feedback_store, session_store

    db = tmp_path / "feedback.sqlite3"
    monkeypatch.setattr(config, "AGENT_DB_PATH", db)
    session_store.init_db(db)
    conversation = session_store.create_conversation(901, "导出测试", db_path=db)
    bad_snapshot = {
        "question": "我的手机 13812345678，邮箱 a.b@example.com，怎么办？",
        "answer": "联系我 13900001111 或 mail c@example.com；Bearer abc.def.ghi",
        "tool_trace": [{"tool": "search_knowledge", "args_summary": "query=手机"}],
        "sources": [{"doc_title": "账号安全", "section": "验证码", "snippets": []}],
        "items": [{"id": 42, "title": "书本", "price": 12.5}],
        "context_item_id": None,
    }
    good_snapshot = {"question": "好问题", "answer": "好回答", "tool_trace": [], "sources": [], "items": []}
    feedback_store.upsert_feedback(
        user_id=901, conversation_id=conversation.id, message_id="msg-bad",
        rating="down", category="引用不对", note="这是我的私人备注 13812345678", snapshot=bad_snapshot,
    )
    feedback_store.upsert_feedback(
        user_id=902, conversation_id=conversation.id, message_id="msg-good",
        rating="up", category=None, note=None, snapshot=good_snapshot,
    )

    rows = build_export_rows(db)
    assert len(rows) == 1
    row = rows[0]
    assert row["error_category"] == "引用不对"
    assert row["note_present"] is True
    assert row["case_id"].startswith("fbcase_")
    assert row["context_item_id"] is None
    text = json.dumps(row, ensure_ascii=False)
    for forbidden in ("user_id", "conversation_id", "message_id", "msg-bad", "901", "13812345678", "13900001111", "a.b@example.com", "abc.def.ghi", "这是我的私人备注"):
        assert forbidden not in text
    assert "已隐藏手机号" in row["question"] and "已隐藏邮箱" in row["question"]
    assert "已隐藏授权信息" in row["answer"]
    assert row["sources"][0]["doc_title"] == "账号安全"
    assert row["items"][0]["id"] == 42

    output = tmp_path / "bad.jsonl"
    write_jsonl(rows, output)
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0]) == row
    assert redact_text("call 13812345678 now") == "call [已隐藏手机号] now"
