"""创建 OpenAI 兼容的 ChatModel。"""
from langchain_openai import ChatOpenAI

from . import config


def get_chat_model() -> ChatOpenAI:
    return ChatOpenAI(
        model=config.OPENAI_MODEL,
        base_url=config.OPENAI_BASE_URL,
        api_key=config.OPENAI_API_KEY,
        timeout=config.OPENAI_TIMEOUT,
        temperature=0,
        # DeepSeek V4：关闭思考模式，避免返回 reasoning_content 等非标准字段
        # （langchain-openai 的 ChatOpenAI 只认标准 OpenAI 字段）。
        # 若换成其他 OpenAI 兼容服务，可删除下面这行。
        extra_body={"thinking": {"type": "disabled"}},
    )
