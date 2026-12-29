"""第 4 步自检：同一 conversation_id 多轮、SQLite 持久化、重启恢复、归属与清理。

用确定性假 ChatModel，不联网、不调用真实模型；仍走真实 create_agent + SqliteSaver。
"""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

failures: list[str] = []
passed = 0


def check(name: str, condition: bool) -> None:
    global passed
    if condition:
        passed += 1
        print("[PASS] " + name)
    else:
        print("[FAIL] " + name)
        failures.append(name)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="campus-market-d9-memory-") as temp_dir:
        db_path = Path(temp_dir) / "memory-check.sqlite3"
        os.environ["AGENT_DB_PATH"] = str(db_path)

        from fastapi.testclient import TestClient
        import jwt
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage
        from app import agent as agent_module, config, session_store
        from app.main import app

        seen: list[list[str]] = []

        class RecordingFakeModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, *, tool_choice=None, **kwargs):
                # 只为测试：忽略真实工具 schema 绑定，仍返回同一份脚本化回复。
                return self

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                seen.append([str(message.content) for message in messages])
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        responses = [
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "get_item_detail",
                    "args": {"item_id": 0},
                    "id": "call_d9_memory_1",
                    "type": "tool_call",
                }],
            ),
            AIMessage(content="第一轮回答：候选已经记下。"),
            AIMessage(content="第二轮回答：最便宜的是上文那辆。"),
            AIMessage(content="另一个会话的新回答。"),
            AIMessage(content="B 自己会话的回答。"),
        ]
        fake_model = RecordingFakeModel(responses=responses)
        agent_module.get_chat_model = lambda: fake_model

        def make_token(user_id: int, username: str) -> str:
            now = int(time.time())
            return jwt.encode(
                {"sub": str(user_id), "username": username, "role": "USER", "iat": now, "exp": now + 300},
                config.JWT_SECRET_BYTES,
                algorithm="HS256",
            )

        token_a = make_token(101, "memory_alice")
        token_b = make_token(102, "memory_bob")
        headers_a = {"Authorization": "Bearer " + token_a}
        headers_b = {"Authorization": "Bearer " + token_b}
        base = "/api/agent/conversations"
        chat_url = "/api/agent/chat"

        def thread_counts(thread_id: str) -> tuple[int, int]:
            conn = sqlite3.connect(db_path)
            try:
                checkpoints = conn.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (thread_id,)).fetchone()[0]
                writes = conn.execute("SELECT COUNT(*) FROM writes WHERE thread_id = ?", (thread_id,)).fetchone()[0]
                return checkpoints, writes
            finally:
                conn.close()

        check("AGENT_DB_PATH 指向本轮临时库", config.AGENT_DB_PATH == db_path)

        with TestClient(app) as client:
            created = client.post(base, headers=headers_a, json={"title": "多轮自行车测试"}).json()
            conversation_id = created["conversation_id"]
            original_updated_at = created["updated_at"]

            before = len(seen)
            no_field = client.post(chat_url, headers=headers_a, json={"message": "你好"})
            check("chat 缺少 conversation_id → 422", no_field.status_code == 422 and len(seen) == before)
            no_token = client.post(chat_url, json={"conversation_id": conversation_id, "message": "你好"})
            check("chat 无 token → 401 且未调用模型", no_token.status_code == 401 and len(seen) == before)
            missing = client.post(chat_url, headers=headers_a, json={"conversation_id": "0" * 32, "message": "你好"})
            check("chat 不存在的会话 → 404 且未调用模型", missing.status_code == 404 and len(seen) == before)
            blocked = client.post(chat_url, headers=headers_b, json={"conversation_id": conversation_id, "message": "偷看 A 的历史"})
            check("B 不能向 A 的会话发消息 → 404 且未调用模型", blocked.status_code == 404 and len(seen) == before)

            first = client.post(chat_url, headers=headers_a, json={"conversation_id": conversation_id, "message": "500 元内的自行车有哪些？"})
            first_body = first.json()
            check("A 在指定会话发送第一轮 → 200", first.status_code == 200)
            check("第一轮 answer 来自本轮最终 AI 消息", first_body.get("answer") == "第一轮回答：候选已经记下。")
            trace1 = first_body.get("tool_trace", [])
            check("第一轮 tool_trace 只含本轮一次工具调用及其结果", len(trace1) == 2 and trace1[0].get("args") == {"item_id": 0} and "非法商品ID" in str(trace1[1].get("result")))
            check("第一轮模型被调用两次（工具前/后）", len(seen) == 2)
            check("第一次模型调用看到了第一轮用户问题", "500 元内的自行车有哪些？" in seen[0][-1])
            check("第二次模型调用看到了工具结果", any("非法商品ID" in text for text in seen[1]))

            conn = sqlite3.connect(db_path)
            try:
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                conn.close()
            check("同一个 SQLite 文件包含 conversations、checkpoints、writes", {"conversations", "checkpoints", "writes"} <= tables)
            check("conversation_id 被直接用作 checkpoints.thread_id", thread_counts(conversation_id)[0] > 0 and thread_counts(conversation_id)[1] > 0)
            state = agent_module.get_agent().get_state({"configurable": {"thread_id": conversation_id}})
            state_text = "\n".join(str(message.content) for message in state.values["messages"])
            check("第一轮结束后的持久状态有 4 条消息", len(state.values["messages"]) == 4)
            check("持久状态包含第一轮回答和工具结果", "第一轮回答" in state_text and "非法商品ID" in state_text)
            after_first = client.get(base, headers=headers_a).json()["conversations"]
            updated_first = next(item["updated_at"] for item in after_first if item["conversation_id"] == conversation_id)
            check("发送消息后 updated_at 被推进", updated_first > original_updated_at)
            history_first = client.get(base + "/" + conversation_id + "/messages", headers=headers_a)
            check(
                "历史接口只返回 user/assistant，隐藏工具中间消息",
                history_first.status_code == 200
                and history_first.json().get("messages") == [
                    {"role": "user", "content": "500 元内的自行车有哪些？"},
                    {"role": "assistant", "content": "第一轮回答：候选已经记下。"},
                ],
            )

        check("退出 TestClient 后 Agent 资源已关闭", agent_module._agent is None and agent_module._checkpointer is None)
        check("退出后磁盘上仍有该 thread 的 checkpoint", thread_counts(conversation_id)[0] > 0)

        with TestClient(app) as client:
            restored = agent_module.get_agent().get_state({"configurable": {"thread_id": conversation_id}})
            restored_text = "\n".join(str(message.content) for message in restored.values["messages"])
            check("重新进入 lifespan 后从 SQLite 读回第一轮状态", len(restored.values["messages"]) == 4 and "第一轮回答" in restored_text)
            calls_before_second = len(seen)
            second = client.post(chat_url, headers=headers_a, json={"conversation_id": conversation_id, "message": "最便宜那辆多少钱？"})
            second_body = second.json()
            check("重启后同一 conversation_id 第二轮 → 200", second.status_code == 200 and second_body.get("answer") == "第二轮回答：最便宜的是上文那辆。")
            check("第二轮 tool_trace 为空，不重复带出第一轮的工具记录", second_body.get("tool_trace") == [])
            check("第二轮只新增一次模型调用", len(seen) == calls_before_second + 1)
            second_context = "\n".join(seen[-1])
            check("重启后的模型上下文包含第一轮用户问题", "500 元内的自行车有哪些？" in second_context)
            check("重启后的模型上下文包含第一轮 AI 回答", "第一轮回答" in second_context)
            check("重启后的模型上下文包含第一轮工具结果", "非法商品ID" in second_context)
            state_after_second = agent_module.get_agent().get_state({"configurable": {"thread_id": conversation_id}})
            check("第二轮后同一 thread 累计 6 条消息", len(state_after_second.values["messages"]) == 6)

            other_created = client.post(base, headers=headers_a, json={"title": "另一个会话"}).json()
            other_id = other_created["conversation_id"]
            other = client.post(chat_url, headers=headers_a, json={"conversation_id": other_id, "message": "这是完全不同的会话"})
            other_context = "\n".join(seen[-1])
            check("同一用户的新 conversation_id 从空历史开始", other.status_code == 200 and other.json().get("answer") == "另一个会话的新回答。" and "500 元内的自行车" not in other_context and "第一轮回答" not in other_context)

            b_created = client.post(base, headers=headers_b, json={"title": "B 的独立会话"}).json()
            b_id = b_created["conversation_id"]
            b_reply = client.post(chat_url, headers=headers_b, json={"conversation_id": b_id, "message": "B 的问题"})
            b_context = "\n".join(seen[-1])
            check("B 只能在自己的会话里对话，上下文不含 A 的内容", b_reply.status_code == 200 and b_reply.json().get("answer") == "B 自己会话的回答。" and "第一轮回答" not in b_context and "500 元内的自行车" not in b_context)

            check("模型上下文从未包含 token", all(token_a not in text and token_b not in text for call in seen for text in call))

            deleted = client.delete(base + "/" + b_id, headers=headers_b)
            check("删除 B 的会话 → 204", deleted.status_code == 204)
            check("删除会话同时清掉 checkpoints 与 writes", thread_counts(b_id) == (0, 0))
            check("删除 B 的会话不影响 A 的 checkpoint", thread_counts(conversation_id)[0] > 0)

    if failures:
        print("结果：" + str(len(failures)) + " 项失败，" + str(passed) + " 项通过。")
        return 1
    print("结果：第 4 步多轮与 SQLite 持久化自检通过（" + str(passed) + " 项）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
