"""第 1 步自检：JWT 验签、401 和 FastAPI 依赖接入（不调用真实模型）。"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# 在导入 app.config 前指向临时库，旧的第 1 步回归自检不碰正式库。
_auth_tmp = tempfile.TemporaryDirectory(prefix="campus-market-d9-auth-")
os.environ["AGENT_DB_PATH"] = str(Path(_auth_tmp.name) / "auth-check.sqlite3")

import jwt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app import agent as agent_module
from app import config, main as main_module, session_store
from app.auth import AuthenticatedUser, get_current_user, verify_token

failures: list[str] = []


def check(name: str, condition: bool) -> None:
    if condition:
        print("[PASS] " + name)
    else:
        print("[FAIL] " + name)
        failures.append(name)


def make_token(
    secret: bytes | None = None,
    remove: tuple[str, ...] = (),
    **changes: Any,
) -> str:
    now = int(time.time())
    claims = {
        "sub": "42",
        "username": "auth_check",
        "role": "USER",
        "iat": now,
        "exp": now + 300,
    }
    claims.update(changes)
    for key in remove:
        claims.pop(key, None)
    key = config.JWT_SECRET_BYTES if secret is None else secret
    return jwt.encode(claims, key, algorithm="HS256")


class FakeGraph:
    """只用于证明合法 token 能通过 FastAPI 依赖，不发起模型请求。"""

    def get_state(self, config: dict[str, Any]) -> SimpleNamespace:
        return SimpleNamespace(values={})

    def invoke(self, payload: dict[str, Any], config: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        # Day 16 起 /api/agent/chat 会透传每轮 runtime context；真实图接受 context，
        # 假图也接受/忽略这个额外关键字，认证行为断言不变。
        return {"messages": [AIMessage(content="认证自检回复")]}


probe_app = FastAPI()


@probe_app.get("/whoami")
def whoami(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, object]:
    return {"user_id": user.user_id, "username": user.username}


def main() -> int:
    check("共享 JWT 密钥解码为 32 字节", len(config.JWT_SECRET_BYTES) == 32)

    now = int(time.time())
    valid = make_token()
    user = verify_token(valid)
    check("合法 token 得到可信 user_id 与 username", user == AuthenticatedUser(42, "auth_check"))
    check("验签结果不含原始 token", valid not in repr(user))

    wrong_key_token = make_token(secret=b"x" * 32)
    header, payload, signature = valid.split(".")
    tampered = header + "." + payload + "." + ("A" if signature[0] != "A" else "B") + signature[1:]
    unsigned = jwt.encode(
        {"sub": "42", "username": "auth_check", "iat": now, "exp": now + 300},
        None,
        algorithm="none",
    )
    bad_tokens = {
        "乱码": "not-a-jwt",
        "过期": make_token(exp=now - 60, iat=now - 120),
        "错误密钥签名": wrong_key_token,
        "签名被篡改": tampered,
        "alg=none": unsigned,
        "sub 非正整数": make_token(sub="0"),
    }
    for missing in ("exp", "iat", "sub", "username"):
        bad_tokens["缺 " + missing] = make_token(remove=(missing,))

    for label, token in bad_tokens.items():
        try:
            verify_token(token)
            rejected = False
        except HTTPException as exc:
            rejected = exc.status_code == 401 and exc.headers.get("WWW-Authenticate") == "Bearer"
        check(label + " → 401", rejected)

    calls: list[str] = []

    def fake_get_agent() -> FakeGraph:
        calls.append("invoke")
        return FakeGraph()

    agent_module.get_agent = fake_get_agent
    with TestClient(main_module.app) as client:
        conversation = session_store.create_conversation(42, "认证自检会话")
        chat_body = {"conversation_id": conversation.id, "message": "你好"}
        unauthorized_headers = {
            "无 Authorization": None,
            "Bearer 后为空": {"Authorization": "Bearer "},
            "缺少 Bearer 前缀": {"Authorization": valid},
            "乱码 token": {"Authorization": "Bearer not-a-jwt"},
            "过期 token": {"Authorization": "Bearer " + bad_tokens["过期"]},
        }
        for label, headers in unauthorized_headers.items():
            calls.clear()
            response = client.post("/api/agent/chat", json=chat_body, headers=headers)
            check("HTTP " + label + " → 401", response.status_code == 401 and response.json().get("detail") == "未登录或登录已过期")
            check("401 在调用模型前返回（" + label + "）", calls == [])

        calls.clear()
        response = client.post(
            "/api/agent/chat",
            json=chat_body,
            headers={"Authorization": "Bearer " + valid, "X-User-Id": "999"},
        )
        check("合法 token 能通过聊天入口（假图，不调用模型）", response.status_code == 200 and response.json().get("answer") == "认证自检回复")
        check("响应不回显 token", valid not in response.text)
        check("合法请求才调用一次图", calls == ["invoke"])

        spoof = client.post("/api/agent/chat", json=chat_body, headers={"X-User-Id": "42"})
        check("只有 X-User-Id 没有 token → 401", spoof.status_code == 401)

    with TestClient(probe_app) as client:
        response = client.get("/whoami", headers={"Authorization": "Bearer " + valid, "X-User-Id": "999"})
        check("身份只来自 token 的 sub/username，忽略伪造 X-User-Id", response.json() == {"user_id": 42, "username": "auth_check"})

    _auth_tmp.cleanup()
    if failures:
        print("结果：" + str(len(failures)) + " 项失败。")
        return 1
    print("结果：第 1 步自检通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
