"""Day 12 chat 限流确定性自检。

不调用真实模型，不用真实用户：用临时 SQLite、假 ChatModel 图/假工具入口、真实 JWT 和真实 Redis。
运行目录必须是 agent-service，使用 .venv 的 Python。
"""
from __future__ import annotations

import os
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

passed = 0
failures: list[str] = []


def check(name: str, condition: bool) -> None:
    global passed
    if condition:
        passed += 1
        print("[PASS] " + name)
    else:
        failures.append(name)
        print("[FAIL] " + name)


def _closed_port() -> int:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="campus-market-d12-chat-limit-") as temp_dir:
        os.environ["AGENT_DB_PATH"] = str(Path(temp_dir) / "d12-chat-limit.sqlite3")
        os.environ["AGENT_CHAT_RATE_LIMIT_MAX_REQUESTS"] = "3"
        os.environ["AGENT_CHAT_RATE_LIMIT_WINDOW_SECONDS"] = "3"
        os.environ["AGENT_CHAT_RATE_LIMIT_FAILURE_MODE"] = "fail_closed"

        import jwt
        import redis
        from fastapi.testclient import TestClient
        from langchain_core.messages import AIMessage

        from app import agent as agent_module
        from app import config, main as main_module, rate_limit

        user_a = 990000101
        user_b = 990000102
        key_a = rate_limit.key_for_user(user_a)
        key_b = rate_limit.key_for_user(user_b)

        raw_redis = redis.Redis(
            host=config.REDIS_HOST,
            port=config.REDIS_PORT,
            db=config.REDIS_DB,
            password=config.REDIS_PASSWORD or None,
            socket_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
            socket_connect_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
            decode_responses=True,
        )
        raw_redis.delete(key_a, key_b)

        check("限流阈值/窗口来自配置（本自检设为 3 次/3 秒）且故障模式为 fail_closed",
              config.CHAT_RATE_LIMIT_MAX_REQUESTS == 3
              and config.CHAT_RATE_LIMIT_WINDOW_SECONDS == 3
              and config.CHAT_RATE_LIMIT_FAILURE_MODE == "fail_closed")

        def make_token(user_id: int, name: str) -> str:
            now = int(time.time())
            return jwt.encode(
                {"sub": str(user_id), "username": name, "role": "USER",
                 "iat": now, "exp": now + 3600},
                config.JWT_SECRET_BYTES,
                algorithm="HS256",
            )

        token_a = make_token(user_a, "d12_limit_alice")
        token_b = make_token(user_b, "d12_limit_bob")
        headers_a = {"Authorization": "Bearer " + token_a}
        headers_b = {"Authorization": "Bearer " + token_b}

        get_agent_calls: list[int] = []
        graph_invocations: list[dict] = []

        class FakeGraph:
            def get_state(self, thread_config):
                return SimpleNamespace(values={"messages": []})

            def invoke(self, payload, thread_config, **kwargs):
                graph_invocations.append({"payload": payload, "kwargs": kwargs})
                return {"messages": [AIMessage(content="D12 fake answer")]}

        fake_graph = FakeGraph()

        def counting_get_agent():
            get_agent_calls.append(1)
            return fake_graph

        original_start_agent = agent_module.start_agent
        original_get_agent = agent_module.get_agent
        original_redis_port = config.REDIS_PORT
        try:
            # lifespan 的 start_agent 换成 no-op；chat 的 get_agent 换成只计数的假图。
            agent_module.start_agent = lambda: None
            agent_module.get_agent = counting_get_agent

            with TestClient(main_module.app) as client:
                conv_a = client.post("/api/agent/conversations", headers=headers_a,
                                     json={"title": "D12 chat limit A"})
                conv_b = client.post("/api/agent/conversations", headers=headers_b,
                                     json={"title": "D12 chat limit B"})
                cid_a = conv_a.json().get("conversation_id", "")
                cid_b = conv_b.json().get("conversation_id", "")
                check("为两个合成用户创建会话 → 201", conv_a.status_code == 201 and conv_b.status_code == 201
                      and bool(cid_a) and bool(cid_b))

                chat_url = "/api/agent/chat"
                no_token = client.post(chat_url, json={
                    "conversation_id": cid_a, "message": "没有 token", "userId": user_b,
                })
                bad_token = client.post(chat_url,
                                        headers={"Authorization": "Bearer not-a-jwt"},
                                        json={"conversation_id": cid_a, "message": "坏 token",
                                              "userId": user_b})
                check("无 token / 坏 token → 401，且没有消费任何用户配额",
                      no_token.status_code == 401 and bad_token.status_code == 401
                      and raw_redis.exists(key_a) == 0 and raw_redis.exists(key_b) == 0)

                # 前端伪造 userId/user_id 也不影响：身份和计数只用 JWT 的 sub。
                spoof = {"userId": user_b, "user_id": user_b}
                first = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "第一条允许的问题", **spoof,
                })
                check("带伪造 userId 的第 1 次 chat → 200，返回仍是旧成功形状",
                      first.status_code == 200 and first.json().get("answer") == "D12 fake answer"
                      and set(first.json()) == {"answer", "tool_trace", "sources", "items"})
                check("JWT sub 的 Key 存在且有 3 秒内的正 TTL；伪造的 B 用户没有 Key",
                      raw_redis.exists(key_a) == 1 and raw_redis.exists(key_b) == 0
                      and 0 < raw_redis.ttl(key_a) <= 3)
                check("第 1 次 200 调用了一次假图（假模型入口）",
                      len(get_agent_calls) == 1 and len(graph_invocations) == 1)

                second = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "第二条允许的问题", **spoof,
                })
                third = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "第三条允许的问题", **spoof,
                })
                check("前 3 次（阈值内）均放行，假图入口共被调用 3 次",
                      second.status_code == 200 and third.status_code == 200
                      and len(get_agent_calls) == 3 and len(graph_invocations) == 3)

                before_block_graph = len(get_agent_calls)
                before_block_invokes = len(graph_invocations)
                blocked = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "第四条应被限流", **spoof,
                })
                check("第 4 次 → HTTP 429", blocked.status_code == 429)
                check("429 的 detail 是约定的限流错误",
                      blocked.json() == {"detail": "请求过于频繁，请稍后重试"})
                retry_after_raw = blocked.headers.get("Retry-After")
                retry_after = int(retry_after_raw) if retry_after_raw and retry_after_raw.isdigit() else -1
                print("[INFO] Retry-After=" + str(retry_after_raw) + " (window=3s)")
                check("429 带 Retry-After，值为 1..窗口秒数的整数",
                      1 <= retry_after <= config.CHAT_RATE_LIMIT_WINDOW_SECONDS)
                check("触发 429 后没有调用模型/图的入口（调用次数未增加）",
                      len(get_agent_calls) == before_block_graph
                      and len(graph_invocations) == before_block_invokes)

                b_reply = client.post(chat_url, headers=headers_b, json={
                    "conversation_id": cid_b, "message": "B 自己的问题",
                    "userId": user_a, "user_id": user_a,
                })
                check("B 用户的限流独立：A 已 429 时，B 仍可 200",
                      b_reply.status_code == 200 and raw_redis.exists(key_b) == 1)

                deadline = time.monotonic() + 7
                while raw_redis.exists(key_a) and time.monotonic() < deadline:
                    time.sleep(0.05)
                check("A 的限流 Key 随 TTL 到期自动消失", raw_redis.exists(key_a) == 0)

                calls_before_after_expiry = len(get_agent_calls)
                after_expiry = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "窗口重置后再问",
                })
                check("TTL 窗口到期后无需重启，A 可再次 200 且 Key 重新带 TTL",
                      after_expiry.status_code == 200
                      and len(get_agent_calls) == calls_before_after_expiry + 1
                      and raw_redis.exists(key_a) == 1 and 0 < raw_redis.ttl(key_a) <= 3)

                before_outage_graph = len(get_agent_calls)
                before_outage_invokes = len(graph_invocations)
                config.REDIS_PORT = _closed_port()
                rate_limit.close_client()
                unavailable = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "Redis 不可用时不应调用模型",
                })
                check("Redis 不可用且策略为 fail_closed → HTTP 503，不是 429/500",
                      unavailable.status_code == 503)
                check("fail-closed 的 detail 是约定的服务不可用文本",
                      unavailable.json() == {"detail": "限流服务暂不可用，请稍后重试"})
                check("Redis 故障返回 503 时，模型/图的入口调用次数没有增加",
                      len(get_agent_calls) == before_outage_graph
                      and len(graph_invocations) == before_outage_invokes)

                config.REDIS_PORT = original_redis_port
                rate_limit.close_client()
                recovered = client.post(chat_url, headers=headers_a, json={
                    "conversation_id": cid_a, "message": "Redis 恢复后再问",
                })
                check("Redis 端口恢复后无需重启，chat 可再次 200", recovered.status_code == 200)
        finally:
            config.REDIS_PORT = original_redis_port
            rate_limit.close_client()
            agent_module.start_agent = original_start_agent
            agent_module.get_agent = original_get_agent

        raw_redis.delete(key_a, key_b)
        check("测试限流 Key 已清理（只删本自检的两个 Key）",
              raw_redis.exists(key_a) == 0 and raw_redis.exists(key_b) == 0)
        raw_redis.close()

    if failures:
        print(f"结果：{len(failures)} 项失败，{passed} 项通过。")
        return 1
    print(f"结果：D12 chat 限流自检通过（{passed} 项）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
