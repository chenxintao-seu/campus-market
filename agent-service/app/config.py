"""读取环境变量配置。

所有真实配置都来自 agent-service/.env（不写入代码）。
"""
import base64
import binascii
import os
from pathlib import Path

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

# ===== D9：验证 Spring Boot 签发的 access token =====
# 后端用 JJWT 对 32 字节密钥选择 HS256；这里固定仅接受 HS256，绝不使用 token 头里的 alg 决定算法。
JWT_ALGORITHM = "HS256"


def _load_jwt_secret() -> bytes:
    """读取与后端共享的 Base64 密钥；错误消息不包含值本身。"""
    value = _require("JWT_SECRET_BASE64")
    try:
        secret = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise ConfigError(
            "环境变量 JWT_SECRET_BASE64 不是合法 Base64；请填与后端 campus.jwt.secret 相同的值"
        ) from None
    if len(secret) != 32:
        raise ConfigError(
            "环境变量 JWT_SECRET_BASE64 解码后必须是 32 字节（当前后端 HS256 共享密钥的长度）"
        )
    return secret


JWT_SECRET_BYTES = _load_jwt_secret()

# ===== D9：本地 SQLite 文件 =====
# 默认固定在 agent-service/data/agent.sqlite3，不依赖启动时的工作目录；可用 .env 覆盖。
SERVICE_ROOT = Path(__file__).resolve().parent.parent
_db_path_text = os.getenv("AGENT_DB_PATH", "").strip() or "data/agent.sqlite3"
_db_path = Path(_db_path_text).expanduser()
AGENT_DB_PATH = _db_path if _db_path.is_absolute() else (SERVICE_ROOT / _db_path).resolve()

# ===== D9：每次模型调用最多发送多少条消息（只裁剪本次请求，不删 SQLite 完整历史） =====
def _positive_int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"环境变量 {name} 必须是正整数") from None
    if value <= 0:
        raise ConfigError(f"环境变量 {name} 必须是正整数")
    return value


CONTEXT_MAX_MESSAGES = _positive_int_env("CONTEXT_MAX_MESSAGES", 12)
