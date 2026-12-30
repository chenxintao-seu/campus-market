"""Day 16 单轮运行时上下文类型。

它只从 HTTP 请求临时传给 LangGraph 的工具运行时，不进入对话消息、checkpoint
或模型可见文本；`authorization` 只在写工具开关开启时出现。
"""
from typing import TypedDict


class AgentContext(TypedDict, total=False):
    page_context: str
    authorization: str
    conversation_id: str
    proposal_request_id: str
