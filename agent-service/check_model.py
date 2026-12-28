"""验证真实模型调用：让模型回一句问候，并分类常见错误。

退出码：0=成功，1=模型调用失败，2=配置缺失。
"""
import sys


def classify(err: Exception) -> str:
    try:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            BadRequestError,
            NotFoundError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:
        return "其他错误：" + repr(err)

    if isinstance(err, (AuthenticationError, PermissionDeniedError)):
        return "鉴权失败：API Key 错误或已失效（HTTP 401/403），请检查 .env 的 OPENAI_API_KEY"
    if isinstance(err, NotFoundError):
        return "模型名错误：服务找不到该模型（HTTP 404），请检查 OPENAI_MODEL（DeepSeek 用 deepseek-v4-flash / deepseek-v4-pro）"
    if isinstance(err, APITimeoutError):
        return "超时：模型响应超时，可调大 .env 的 OPENAI_TIMEOUT 后重试"
    if isinstance(err, APIConnectionError):
        return "网络连接失败：连不上 OPENAI_BASE_URL，请检查网络/代理和 .env 里的地址"
    if isinstance(err, RateLimitError):
        return "限流或余额不足（HTTP 429）：请检查账户余额"
    if isinstance(err, BadRequestError):
        return "请求参数错误（HTTP 400）：通常是模型名不被支持，请检查 OPENAI_MODEL"
    return "其他错误：" + repr(err)


def main() -> int:
    try:
        from app.llm import get_chat_model
    except Exception as e:
        print("FAIL: " + str(e))
        return 2

    model = get_chat_model()
    try:
        resp = model.invoke("你好，请用一句话做自我介绍")
    except Exception as e:
        print("FAIL: " + classify(e))
        return 1

    print("OK: 模型回复 => " + str(resp.content))
    return 0


if __name__ == "__main__":
    sys.exit(main())
