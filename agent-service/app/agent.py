"""创建工具调用 Agent。"""
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage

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

_agent = create_agent(
    model=get_chat_model(),
    tools=[search_items, get_item_detail],
    system_prompt=SYSTEM_PROMPT,
)


def get_agent():
    return _agent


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
