"""CampusTrade agent-service 入口。"""
from fastapi import FastAPI
from pydantic import BaseModel, Field

from . import agent as agent_module

app = FastAPI(title="CampusTrade Agent Service", version="0.1.0")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "agent-service",
        "message": "CampusTrade agent-service is running",
    }


def _friendly_error(err: Exception) -> str:
    try:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            NotFoundError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:
        return "服务暂时不可用，请稍后重试。"
    if isinstance(err, (AuthenticationError, PermissionDeniedError)):
        return "模型服务鉴权失败，请检查 .env 的 OPENAI_API_KEY 是否正确。"
    if isinstance(err, NotFoundError):
        return "模型名不正确，请检查 .env 的 OPENAI_MODEL。"
    if isinstance(err, APITimeoutError):
        return "模型响应超时，请稍后重试。"
    if isinstance(err, APIConnectionError):
        return "连不上模型服务，请检查网络和 .env 的 OPENAI_BASE_URL。"
    if isinstance(err, RateLimitError):
        return "模型服务限流或余额不足，请稍后重试或检查账户。"
    return "服务内部错误，请稍后重试。"


@app.post("/api/agent/chat")
def chat(req: ChatRequest) -> dict:
    msg = req.message.strip()
    if not msg:
        return {"answer": "请先输入要咨询的问题。", "tool_trace": []}

    try:
        graph = agent_module.get_agent()
        result = graph.invoke({"messages": [{"role": "user", "content": msg}]})
    except Exception as e:
        return {"answer": _friendly_error(e), "tool_trace": []}

    messages = result.get("messages", [])
    answer, trace = agent_module.extract_answer_and_trace(messages)
    return {"answer": answer or "抱歉，没有生成回复。", "tool_trace": trace}
