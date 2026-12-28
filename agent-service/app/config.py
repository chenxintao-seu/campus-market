"""读取环境变量配置。

所有真实配置都来自 agent-service/.env（不写入代码）。
"""
import os

from dotenv import load_dotenv

# 从当前工作目录加载 .env（所以必须在 agent-service 目录下运行）
load_dotenv()


class ConfigError(RuntimeError):
    """配置缺失或非法时抛出，消息可直接展示（不含密钥）。"""


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(
            f"缺少环境变量 {name}，请先在 agent-service/.env 中配置（参考 .env.example）"
        )
    return value


OPENAI_API_KEY = _require("OPENAI_API_KEY")
OPENAI_BASE_URL = _require("OPENAI_BASE_URL")
OPENAI_MODEL = _require("OPENAI_MODEL")
OPENAI_TIMEOUT = float(os.getenv("OPENAI_TIMEOUT", "60") or "60")
BACKEND_BASE_URL = os.getenv("BACKEND_BASE_URL", "http://localhost:8080")
