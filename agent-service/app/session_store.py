"""会话元数据的 SQLite 存储。

本模块只管数据；JWT、HTTP 和 LangGraph checkpointer 不在本步范围内。
归属条件写进每条 SQL，查不到与属于别人返回相同结果。
"""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import config

DEFAULT_TITLE = "新会话"
MAX_TITLE_LENGTH = 100

_CREATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL CHECK (user_id > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 100),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
    ON conversations(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS conversation_contexts (
    conversation_id TEXT PRIMARY KEY,
    item_id INTEGER NOT NULL CHECK (item_id > 0),
    updated_at TEXT NOT NULL
);

-- Day 15: a user rates an assistant message at most once. The snapshot is
-- produced only by the server from the visible checkpoint history.
CREATE TABLE IF NOT EXISTS assistant_feedback (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL CHECK (user_id > 0),
    conversation_id TEXT NOT NULL,
    assistant_message_id TEXT NOT NULL,
    rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
    category TEXT,
    note TEXT,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, assistant_message_id),
    CHECK (length(assistant_message_id) > 0),
    CHECK (note IS NULL OR length(note) <= 500),
    CHECK (
        (rating = 'up' AND category IS NULL AND note IS NULL)
        OR (rating = 'down' AND category IN (
            '答非所问', '引用不对', '商品不匹配', '编造信息', '太慢', '其他'
        ))
    )
);

CREATE INDEX IF NOT EXISTS idx_feedback_user_conversation
    ON assistant_feedback(user_id, conversation_id, updated_at);
"""


@dataclass(frozen=True, slots=True)
class Conversation:
    id: str
    user_id: int
    title: str
    created_at: str
    updated_at: str


def _utc_now() -> str:
    # 固定为 UTC、可字典序排序的 ISO 时间，例如 2026-12-29T02:30:00.123456Z。
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _resolve_db_path(db_path: str | Path | None) -> Path:
    return Path(db_path) if db_path is not None else config.AGENT_DB_PATH


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = _resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(db_path: str | Path | None = None) -> None:
    """建表；可重复调用，不会删除已有会话。"""
    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(_CREATE_SCHEMA)
    finally:
        conn.close()


def _check_user_id(user_id: int) -> None:
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("user_id 必须是正整数")


def _clean_title(title: str) -> str:
    if not isinstance(title, str):
        raise ValueError("title 必须是字符串")
    cleaned = title.strip()
    if not cleaned:
        raise ValueError("会话标题不能为空")
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValueError(f"会话标题不能超过 {MAX_TITLE_LENGTH} 个字符")
    return cleaned


def _row_to_conversation(row: sqlite3.Row | None) -> Conversation | None:
    if row is None:
        return None
    return Conversation(
        id=row["id"],
        user_id=row["user_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def create_conversation(
    user_id: int,
    title: str = DEFAULT_TITLE,
    *,
    db_path: str | Path | None = None,
) -> Conversation:
    _check_user_id(user_id)
    cleaned = _clean_title(title)
    now = _utc_now()
    conversation = Conversation(
        id=uuid.uuid4().hex,
        user_id=user_id,
        title=cleaned,
        created_at=now,
        updated_at=now,
    )
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO conversations (id, user_id, title, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (conversation.id, user_id, cleaned, now, now),
            )
        return conversation
    finally:
        conn.close()


def list_conversations(
    user_id: int,
    *,
    db_path: str | Path | None = None,
) -> list[Conversation]:
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, user_id, title, created_at, updated_at "
            "FROM conversations WHERE user_id = ? "
            "ORDER BY updated_at DESC, rowid DESC",
            (user_id,),
        ).fetchall()
        return [_row_to_conversation(row) for row in rows if row is not None]
    finally:
        conn.close()


def get_conversation(
    user_id: int,
    conversation_id: str,
    *,
    db_path: str | Path | None = None,
) -> Conversation | None:
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, user_id, title, created_at, updated_at "
            "FROM conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        return _row_to_conversation(row)
    finally:
        conn.close()


def rename_conversation(
    user_id: int,
    conversation_id: str,
    title: str,
    *,
    db_path: str | Path | None = None,
) -> Conversation | None:
    _check_user_id(user_id)
    cleaned = _clean_title(title)
    now = _utc_now()
    conn = _connect(db_path)
    try:
        with conn:
            cursor = conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (cleaned, now, conversation_id, user_id),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT id, user_id, title, created_at, updated_at "
                "FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            ).fetchone()
        return _row_to_conversation(row)
    finally:
        conn.close()


def touch_conversation(
    user_id: int,
    conversation_id: str,
    *,
    db_path: str | Path | None = None,
) -> bool:
    """有新消息时推进更新时间；只允许操作自己的会话。"""
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        with conn:
            cursor = conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND user_id = ?",
                (_utc_now(), conversation_id, user_id),
            )
        return cursor.rowcount == 1
    finally:
        conn.close()


def get_context_item_id(
    user_id: int,
    conversation_id: str,
    *,
    db_path: str | Path | None = None,
) -> int | None:
    """取当前用户某个会话保存的商品 id；没有上下文或不是自己的会话返回 None。"""
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT cc.item_id FROM conversation_contexts AS cc "
            "JOIN conversations AS c ON c.id = cc.conversation_id "
            "WHERE cc.conversation_id = ? AND c.user_id = ?",
            (conversation_id, user_id),
        ).fetchone()
        return int(row["item_id"]) if row is not None else None
    finally:
        conn.close()


def set_context_item_id(
    user_id: int,
    conversation_id: str,
    item_id: int,
    *,
    db_path: str | Path | None = None,
) -> bool:
    """只允许会话所有者保存正商品 id；返回 False 表示会话不存在或不属于该用户。"""
    _check_user_id(user_id)
    if type(item_id) is not int or item_id <= 0:
        raise ValueError("item_id 必须是正整数")
    now = _utc_now()
    conn = _connect(db_path)
    try:
        with conn:
            owned = conn.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            ).fetchone()
            if owned is None:
                return False
            conn.execute(
                "INSERT INTO conversation_contexts (conversation_id, item_id, updated_at) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(conversation_id) DO UPDATE SET "
                "item_id = excluded.item_id, updated_at = excluded.updated_at",
                (conversation_id, item_id, now),
            )
        return True
    finally:
        conn.close()


def clear_context_item_id(
    user_id: int,
    conversation_id: str,
    *,
    db_path: str | Path | None = None,
) -> bool:
    """清除上下文（已经为空也算成功）；返回 False 表示会话不存在或不属于该用户。"""
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        with conn:
            owned = conn.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            ).fetchone()
            if owned is None:
                return False
            conn.execute(
                "DELETE FROM conversation_contexts WHERE conversation_id = ?",
                (conversation_id,),
            )
        return True
    finally:
        conn.close()


def delete_conversation(
    user_id: int,
    conversation_id: str,
    *,
    db_path: str | Path | None = None,
) -> bool:
    _check_user_id(user_id)
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute(
                "DELETE FROM conversation_contexts WHERE conversation_id = ? "
                "AND EXISTS (SELECT 1 FROM conversations WHERE id = ? AND user_id = ?)",
                (conversation_id, conversation_id, user_id),
            )
            conn.execute(
                "DELETE FROM assistant_feedback WHERE conversation_id = ? "
                "AND EXISTS (SELECT 1 FROM conversations WHERE id = ? AND user_id = ?)",
                (conversation_id, conversation_id, user_id),
            )
            cursor = conn.execute(
                "DELETE FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            )
        return cursor.rowcount == 1
    finally:
        conn.close()
