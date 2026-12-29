"""创建带 SQLite 持久化 checkpointer 的工具调用 Agent。"""
import threading
from contextlib import ExitStack

from langchain.agents import create_agent
from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from . import config
from .llm import get_chat_model
from .tools import search_items, get_item_detail

SYSTEM_PROMPT = (
    "你是校园二手交易助手，帮助用户查询校园二手商品。\n"
    "规则：\n"
    "1. 用户询问具体商品、价格、库存或购买条件时，必须先调用查询工具（search_items / get_item_detail），不能凭空回答。\n"
    "2. 严禁编造商品、价格、卖家或库存；工具查到什么就说什么。\n"
    "3. 查询无结果时，明确告知「没有找到」，并建议放宽关键词、提高价格上限或更换分类。\n"
    "4. 工具或模型出现故障时，如实说明问题，不要假装成功。\n"
    "5. 普通问候或闲聊不需要调用工具，简短友好回答即可。\n"
    "6. 用简洁友好的中文回答，商品信息直接引用工具返回的数据。"
)

_agent = None
_checkpointer: SqliteSaver | None = None
_resources: ExitStack | None = None
# 本地 SqliteSaver 是同步轻量实现；进程内串行执行聊天，避免同一 thread 并发写状态。
chat_lock = threading.Lock()


def trim_messages_for_model(messages: list, max_messages: int | None = None) -> list:
    """只保留最近若干个完整对话轮次，避免切断 AI tool_call 与 ToolMessage 配对。

    超限时向前加入完整旧轮；如果最新一轮本身就超过上限，也完整保留该轮。
    """
    limit = config.CONTEXT_MAX_MESSAGES if max_messages is None else max_messages
    if len(messages) <= limit:
        return messages
    turn_starts = [
        index for index, message in enumerate(messages) if isinstance(message, HumanMessage)
    ]
    if not turn_starts:
        # 不符合正常 Agent 消息结构时宁可不裁，避免送出孤立的 ToolMessage。
        return messages
    start = turn_starts[-1]
    for index in reversed(turn_starts[:-1]):
        if len(messages) - index <= limit:
            start = index
        else:
            break
    return messages[start:]


@wrap_model_call
def trim_context(request, handler):
    """只改本次模型请求的 messages；checkpointer 保存在 SQLite 中的完整状态不变。"""
    return handler(request.override(messages=trim_messages_for_model(request.messages)))


def start_agent() -> None:
    """按需创建 Agent，并用官方 SqliteSaver 持久化每个 thread 的状态。"""
    global _agent, _checkpointer, _resources
    if _agent is not None:
        return
    config.AGENT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    resources = ExitStack()
    try:
        checkpointer = resources.enter_context(
            SqliteSaver.from_conn_string(str(config.AGENT_DB_PATH))
        )
        graph = create_agent(
            model=get_chat_model(),
            tools=[search_items, get_item_detail],
            system_prompt=SYSTEM_PROMPT,
            checkpointer=checkpointer,
            middleware=[trim_context],
        )
    except Exception:
        resources.close()
        raise
    _checkpointer = checkpointer
    _agent = graph
    _resources = resources


def get_agent():
    start_agent()
    return _agent


def get_checkpointer() -> SqliteSaver:
    start_agent()
    assert _checkpointer is not None
    return _checkpointer


def delete_thread(thread_id: str) -> None:
    """删除该线程全部 checkpoint/writes；调用方负责归属校验与加锁。"""
    get_checkpointer().delete_thread(thread_id)


def close_agent() -> None:
    """关闭 SQLite 连接并丢弃图对象；下次启动会从文件重新读状态。"""
    global _agent, _checkpointer, _resources
    resources = _resources
    _agent = None
    _checkpointer = None
    _resources = None
    if resources is not None:
        resources.close()


def get_visible_history(thread_id: str) -> list[dict[str, str]]:
    """从 checkpointer 的完整状态里取可展示的 user/assistant 消息，隐藏工具中间记录。"""
    state = get_agent().get_state({"configurable": {"thread_id": thread_id}})
    raw_messages = (state.values or {}).get("messages", [])
    history: list[dict[str, str]] = []
    for message in raw_messages:
        if isinstance(message, HumanMessage):
            role = "user"
        elif isinstance(message, AIMessage) and not getattr(message, "tool_calls", None):
            role = "assistant"
        else:
            continue
        content = message.content if isinstance(message.content, str) else str(message.content)
        if content:
            history.append({"role": role, "content": content})
    return history


def _summarize(text: str) -> str:
    if not text:
        return "空"
    first = text.split("\n")[0]
    return first if len(first) <= 60 else first[:60] + "…"


def extract_answer_and_trace(messages: list) -> tuple:
    answer = ""
    trace = []
    for m in messages:
        if isinstance(m, AIMessage):
            content = getattr(m, "content", "")
            if content:
                answer = str(content)
            for tc in getattr(m, "tool_calls", None) or []:
                name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "?")
                args = tc.get("args") if isinstance(tc, dict) else getattr(tc, "args", {})
                trace.append({"tool": name, "args": args})
        elif isinstance(m, ToolMessage):
            trace.append({
                "tool": getattr(m, "name", "?"),
                "result": _summarize(str(getattr(m, "content", ""))),
            })
    return answer, trace
