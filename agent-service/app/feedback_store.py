"""Day 15：assistant 回答反馈的 SQLite 存储。

归属由调用方先按 JWT user_id + conversation + 当前可见历史校验；这里再以
UNIQUE(user_id, assistant_message_id) 保证同一用户同一消息只保留一条。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from . import session_store

FEEDBACK_CATEGORIES = ("答非所问", "引用不对", "商品不匹配", "编造信息", "太慢", "其他")
FEEDBACK_RATINGS = ("up", "down")
MAX_NOTE_LENGTH = 500


@dataclass(frozen=True, slots=True)
class FeedbackRecord:
    public_id: str
    user_id: int
    conversation_id: str
    message_id: str
    rating: str
    category: str | None
    note: str | None
    snapshot_json: str
    created_at: str
    updated_at: str


def _record(row: sqlite3.Row) -> FeedbackRecord:
    return FeedbackRecord(
        public_id=row["id"],
        user_id=int(row["user_id"]),
        conversation_id=row["conversation_id"],
        message_id=row["assistant_message_id"],
        rating=row["rating"],
        category=row["category"],
        note=row["note"],
        snapshot_json=row["snapshot_json"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def list_feedback(user_id: int, conversation_id: str) -> list[FeedbackRecord]:
    """只返回该用户在该会话中的反馈；会话归属仍由 API 先校验。"""
    conn = session_store._connect()
    try:
        rows = conn.execute(
            "SELECT id, user_id, conversation_id, assistant_message_id, rating, "
            "category, note, snapshot_json, created_at, updated_at "
            "FROM assistant_feedback WHERE user_id = ? AND conversation_id = ? "
            "ORDER BY created_at ASC, id ASC",
            (user_id, conversation_id),
        ).fetchall()
        return [_record(row) for row in rows]
    finally:
        conn.close()


def upsert_feedback(
    *,
    user_id: int,
    conversation_id: str,
    message_id: str,
    rating: str,
    category: str | None,
    note: str | None,
    snapshot: dict[str, Any],
) -> FeedbackRecord:
    """新增或修改同一条反馈；更新不换 id/created_at。

    返回前从 SQLite 重读；任何 CHECK/UNIQUE 失败都向调用方抛异常，不吞错误。
    """
    if rating not in FEEDBACK_RATINGS:
        raise ValueError("rating 只能是 up 或 down")
    if rating == "up" and (category is not None or note is not None):
        raise ValueError("点赞反馈不带错误分类或备注")
    if rating == "down" and category not in FEEDBACK_CATEGORIES:
        raise ValueError("点没用时必须选择有效的错误分类")
    if note is not None and len(note) > MAX_NOTE_LENGTH:
        raise ValueError(f"备注最多 {MAX_NOTE_LENGTH} 个字符")
    snapshot_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    now = session_store._utc_now()
    conn = session_store._connect()
    try:
        with conn:
            existing = conn.execute(
                "SELECT id, conversation_id FROM assistant_feedback "
                "WHERE user_id = ? AND assistant_message_id = ?",
                (user_id, message_id),
            ).fetchone()
            if existing is None:
                public_id = "fb_" + uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO assistant_feedback "
                    "(id, user_id, conversation_id, assistant_message_id, rating, category, note, "
                    "snapshot_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (public_id, user_id, conversation_id, message_id, rating, category, note,
                     snapshot_json, now, now),
                )
            else:
                if existing["conversation_id"] != conversation_id:
                    raise ValueError("同一个 message_id 不属于该会话")
                conn.execute(
                    "UPDATE assistant_feedback SET rating = ?, category = ?, note = ?, "
                    "snapshot_json = ?, updated_at = ? "
                    "WHERE user_id = ? AND assistant_message_id = ?",
                    (rating, category, note, snapshot_json, now, user_id, message_id),
                )
            row = conn.execute(
                "SELECT id, user_id, conversation_id, assistant_message_id, rating, "
                "category, note, snapshot_json, created_at, updated_at "
                "FROM assistant_feedback WHERE user_id = ? AND assistant_message_id = ?",
                (user_id, message_id),
            ).fetchone()
            if row is None:
                raise RuntimeError("反馈写入后没有找到记录")
            return _record(row)
    finally:
        conn.close()
