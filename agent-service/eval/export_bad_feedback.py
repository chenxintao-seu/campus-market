"""Day 15：把「点没用」的反馈导出成脱敏 JSONL，作为人工复核后的评测候选。

只导出 rating='down'。采用允许列表：不查询/不写入 user_id、conversation_id、
assistant_message_id、用户名、授权头或任何 token；备注是自由文本，默认不导出。
问题/回答等仍需用于评测，因此对常见手机号、邮箱、证件号和 Bearer 文本做遮蔽。
导出结果在 agent-service/data 下，被 .gitignore 忽略；不要把它提交到仓库。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = SERVICE_ROOT / "data" / "agent.sqlite3"
DEFAULT_OUTPUT = SERVICE_ROOT / "data" / "eval" / "bad_feedback.jsonl"

_PHONE = re.compile(r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d{9}(?!\d)")
_ID_CARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]+")
_SECRET = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}")


def redact_text(value: object) -> str:
    """保守遮蔽常见隐私字符串；不能替代人工审查。"""
    text = value if isinstance(value, str) else str(value or "")
    text = _BEARER.sub("[已隐藏授权信息]", text)
    text = _SECRET.sub("[已隐藏密钥]", text)
    text = _EMAIL.sub("[已隐藏邮箱]", text)
    text = _ID_CARD.sub("[已隐藏证件号]", text)
    text = _PHONE.sub("[已隐藏手机号]", text)
    return text


def _redact(value):
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _redact(item) for key, item in value.items()}
    return value


def _case_id(public_id: str) -> str:
    # feedback 的 public_id 已是随机值；再哈希一次，导出的 case_id 不直接对应数据库主键。
    return "fbcase_" + hashlib.sha256(("feedback:" + public_id).encode("utf-8")).hexdigest()[:24]


def build_export_rows(db_path: str | Path) -> list[dict]:
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"找不到反馈数据库：{db_path}")
    # 只读打开，不修改源库或制造写锁。
    uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, category, note, snapshot_json, created_at "
            "FROM assistant_feedback WHERE rating = 'down' "
            "ORDER BY created_at ASC, id ASC"
        ).fetchall()
    finally:
        conn.close()

    exported: list[dict] = []
    for row in rows:
        raw_snapshot = row["snapshot_json"]
        snapshot = json.loads(raw_snapshot)
        if not isinstance(snapshot, dict):
            raise ValueError("反馈快照不是 JSON 对象")
        record = {
            "schema_version": 1,
            "case_id": _case_id(row["id"]),
            "captured_at": row["created_at"],
            "error_category": row["category"],
            "note_present": bool(row["note"]),
            # 只拷白名单字段；不把这个 dict 的其他数据库列带进来。
            "question": redact_text(snapshot.get("question", "")),
            "answer": redact_text(snapshot.get("answer", "")),
            "tool_trace": _redact(snapshot.get("tool_trace", [])),
            "sources": _redact(snapshot.get("sources", [])),
            "items": _redact(snapshot.get("items", [])),
            "context_item_id": snapshot.get("context_item_id"),
            "snapshot_sha256": hashlib.sha256(raw_snapshot.encode("utf-8")).hexdigest(),
        }
        exported.append(record)
    return exported


def write_jsonl(rows: list[dict], output_path: str | Path) -> Path:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(output)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导出脱敏的点没用反馈 JSONL")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Agent SQLite 路径")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 JSONL 路径")
    args = parser.parse_args(argv)
    try:
        rows = build_export_rows(args.db)
        output = write_jsonl(rows, args.output)
    except Exception as exc:
        print(f"导出失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    categories: dict[str, int] = {}
    for row in rows:
        key = str(row["error_category"])
        categories[key] = categories.get(key, 0) + 1
    print(f"已导出 {len(rows)} 条点没用反馈 -> {output}")
    print("按错误分类：" + (", ".join(f"{k}={v}" for k, v in categories.items()) if categories else "无"))
    print("已脱敏：无用户/会话/消息标识、无授权头或 token、无备注正文。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
