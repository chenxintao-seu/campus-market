"""Day 14: SSE 响应的小工具：只做编码和安全的纯文本/消息 id 提取。"""
from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage


def encode_sse(event: str, data: dict[str, Any]) -> bytes:
    """一个事件含一条 data JSON 和空行结尾；换行由 JSON 自身转义。"""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


def message_text_delta(message) -> str:
    """只取 assistant 的公开正文增量；content 的 reasoning 等非 text block 不转发。"""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
        elif getattr(block, "type", None) == "text":
            text = getattr(block, "text", "")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def latest_visible_assistant_id(messages: list) -> str | None:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not getattr(message, "tool_calls", None):
            content = message.content if isinstance(message.content, str) else str(message.content)
            if content:
                raw_id = getattr(message, "id", None)
                return raw_id if isinstance(raw_id, str) and raw_id else None
    return None


def latest_new_user_id(messages: list) -> str | None:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            raw_id = getattr(message, "id", None)
            return raw_id if isinstance(raw_id, str) and raw_id else None
    return None
