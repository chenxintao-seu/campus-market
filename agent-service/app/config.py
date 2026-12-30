"""读取环境变量配置。

所有真实配置都来自 agent-service/.env（不写入代码）。
"""
import base64
import binascii
import math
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


def _required_int_env(name: str, minimum: int, maximum: int | None = None) -> int:
    raw = _require(name)
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"环境变量 {name} 必须是整数") from None
    if value < minimum or (maximum is not None and value > maximum):
        if maximum is not None:
            raise ConfigError(f"环境变量 {name} 必须在 {minimum}-{maximum} 之间")
        raise ConfigError(f"环境变量 {name} 不能小于 {minimum}")
    return value


def _required_positive_float_env(name: str) -> float:
    raw = _require(name)
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"环境变量 {name} 必须是正数（秒）") from None
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"环境变量 {name} 必须是正数（秒）")
    return value


def _failure_mode_env(name: str) -> str:
    value = _require(name).strip().lower().replace("-", "_")
    if value not in {"fail_open", "fail_closed"}:
        raise ConfigError(f"环境变量 {name} 只能是 fail_open 或 fail_closed")
    return value


def _optional_failure_mode_env(name: str, default: str) -> str:
    raw = os.getenv(name, "").strip().lower().replace("-", "_")
    value = raw or default
    if value not in {"fail_open", "fail_closed"}:
        raise ConfigError(f"环境变量 {name} 只能是 fail_open 或 fail_closed")
    return value


# ===== Day 12：agent chat 限流的本地 Redis 客户端配置（阈值也来自 .env）=====
REDIS_HOST = _require("REDIS_HOST")
REDIS_PORT = _required_int_env("REDIS_PORT", 1, 65535)
REDIS_DB = _required_int_env("REDIS_DB", 0)
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "")  # 本机无密码可为空；不要打印或提交真实值
REDIS_SOCKET_TIMEOUT_SECONDS = _required_positive_float_env("REDIS_SOCKET_TIMEOUT_SECONDS")
CHAT_RATE_LIMIT_MAX_REQUESTS = _required_int_env("AGENT_CHAT_RATE_LIMIT_MAX_REQUESTS", 1)
CHAT_RATE_LIMIT_WINDOW_SECONDS = _required_int_env("AGENT_CHAT_RATE_LIMIT_WINDOW_SECONDS", 1)
CHAT_RATE_LIMIT_FAILURE_MODE = _failure_mode_env("AGENT_CHAT_RATE_LIMIT_FAILURE_MODE")


# ===== Day 13：chat 幂等（Redis 短期收据；缺省 600 秒 / fail_closed）=====
CHAT_IDEMPOTENCY_TTL_SECONDS = _positive_int_env("AGENT_CHAT_IDEMPOTENCY_TTL_SECONDS", 600)
CHAT_IDEMPOTENCY_FAILURE_MODE = _optional_failure_mode_env(
    "AGENT_CHAT_IDEMPOTENCY_FAILURE_MODE", "fail_closed"
)

# ===== Day 15：Spring Boot 管理代理 -> FastAPI 内部知识库接口的专用凭据 =====
# 浏览器 JWT 不参与这个凭据；只放本地 .env，不进仓库、前端或日志。
KNOWLEDGE_ADMIN_TOKEN = os.getenv("KNOWLEDGE_ADMIN_TOKEN", "").strip()


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw not in {"1", "0", "true", "false", "yes", "no", "on", "off"}:
        raise ConfigError(f"环境变量 {name} 只能是 true 或 false")
    return raw in {"1", "true", "yes", "on"}


# ===== Day 16：AI 预约提案（可关闭的写工具；默认开启，可设 .env RESERVATION_WRITE_ENABLED=false）=====
# 模型只能调用 propose_reservation 生成待确认提案；真正确认订单由浏览器带 JWT
# 调 Spring 的 /api/reservation-proposals 完成。开关关闭时不把工具交给模型。
RESERVATION_WRITE_ENABLED = _bool_env("RESERVATION_WRITE_ENABLED", True)
