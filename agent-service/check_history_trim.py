"""第 5 步自检：历史接口的归属/可见内容，以及仅裁剪模型请求的上下文窗口。"""
import os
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
    with tempfile.TemporaryDirectory(prefix="campus-market-d9-history-") as temp_dir:
        db_path = Path(temp_dir) / "history-check.sqlite3"
        os.environ["AGENT_DB_PATH"] = str(db_path)
        os.environ["CONTEXT_MAX_MESSAGES"] = "6"

        from fastapi.testclient import TestClient
        import jwt
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
        from app import agent as agent_module, config
        from app.main import app

        check("测试环境把模型上下文上限设为 6 条", config.CONTEXT_MAX_MESSAGES == 6)

        tool_call = AIMessage(
            content="",
            tool_calls=[{
                "name": "get_item_detail",
                "args": {"item_id": 0},
                "id": "call_trim_1",
                "type": "tool_call",
            }],
        )
        tool_result = ToolMessage(content="工具结果", tool_call_id="call_trim_1", name="get_item_detail")
        turns = [
            HumanMessage(content="更早的问题"),
            AIMessage(content="更早的回答"),
            HumanMessage(content="需要工具的问题"),
            tool_call,
            tool_result,
            AIMessage(content="需要工具的最终回答"),
            HumanMessage(content="最新问题"),
        ]
        cut5 = agent_module.trim_messages_for_model(turns, max_messages=5)
        check("上限够时保留两个完整轮次", len(cut5) == 5 and isinstance(cut5[0], HumanMessage) and cut5[0].content == "需要工具的问题")
        check(
            "裁剪窗口保留 AI tool_call → ToolMessage → 最终回答",
            isinstance(cut5[1], AIMessage)
            and bool(cut5[1].tool_calls)
            and isinstance(cut5[2], ToolMessage)
            and cut5[3].content == "需要工具的最终回答"
            and cut5[4].content == "最新问题",
        )
        cut4 = agent_module.trim_messages_for_model(turns, max_messages=4)
        check("放不下旧轮时只留最新完整轮，不从 ToolMessage 开始", len(cut4) == 1 and isinstance(cut4[0], HumanMessage) and cut4[0].content == "最新问题")
        oversized_turn = [
            HumanMessage(content="更早的问题"),
            AIMessage(content="更早的回答"),
            HumanMessage(content="当前问题"),
            tool_call,
            tool_result,
            AIMessage(content="当前最终回答"),
        ]
        cut2 = agent_module.trim_messages_for_model(oversized_turn, max_messages=2)
        check("单轮就超过上限也完整保留当前轮，宁可超一点不切断工具配对", len(cut2) == 4 and cut2[0].content == "当前问题" and isinstance(cut2[2], ToolMessage))

        seen: list[list] = []
        questions = ["第1轮问题：苹果", "第2轮问题：香蕉", "第3轮问题：橘子", "第4轮问题：葡萄"]
        responses = [AIMessage(content="第" + str(i) + "轮回答。") for i in range(1, 5)]

        class RecordingFakeModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, *, tool_choice=None, **kwargs):
                return self

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                seen.append(list(messages))
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        fake_model = RecordingFakeModel(responses=responses)
        agent_module.get_chat_model = lambda: fake_model

        def make_token(user_id: int, username: str) -> str:
            now = int(time.time())
            return jwt.encode(
                {"sub": str(user_id), "username": username, "role": "USER", "iat": now, "exp": now + 300},
                config.JWT_SECRET_BYTES,
                algorithm="HS256",
            )

        headers_a = {"Authorization": "Bearer " + make_token(101, "history_alice")}
        headers_b = {"Authorization": "Bearer " + make_token(102, "history_bob")}
        base = "/api/agent/conversations"
        chat_url = "/api/agent/chat"

        with TestClient(app) as client:
            created = client.post(base, headers=headers_a, json={"title": "历史裁剪验收"}).json()
            conversation_id = created["conversation_id"]
            history_url = base + "/" + conversation_id + "/messages"

            check("取历史无 token → 401", client.get(history_url).status_code == 401)
            empty = client.get(history_url, headers=headers_a)
            check("新建会话的取历史返回 200 和空数组", empty.status_code == 200 and empty.json() == {"conversation_id": conversation_id, "messages": []})
            check("B 读 A 的历史 → 404", client.get(history_url, headers=headers_b).status_code == 404)
            check("不存在的会话取历史 → 404", client.get(base + "/" + "0" * 32 + "/messages", headers=headers_a).status_code == 404)

            for number, question in enumerate(questions, start=1):
                response = client.post(chat_url, headers=headers_a, json={"conversation_id": conversation_id, "message": question})
                check("第" + str(number) + "轮问答成功", response.status_code == 200 and response.json().get("answer") == "第" + str(number) + "轮回答。")
                current_state = agent_module.get_agent().get_state({"configurable": {"thread_id": conversation_id}})
                check("第" + str(number) + "轮后 SQLite 状态仍保留全部 " + str(2 * number) + " 条消息", len(current_state.values["messages"]) == 2 * number)

            def has_text(index: int, text: str) -> bool:
                return any(text in str(message.content) for message in seen[index])

            check("第 3 轮尚未超上限，模型仍看到第 1 轮", has_text(2, "第1轮问题：苹果"))
            check("第 4 轮上下文已裁掉第 1 轮问题与回答", not has_text(3, "第1轮问题：苹果") and not has_text(3, "第1轮回答。"))
            check("第 4 轮上下文保留第 2 轮和新问题", has_text(3, "第2轮问题：香蕉") and has_text(3, "第4轮问题：葡萄"))

            final_state = agent_module.get_agent().get_state({"configurable": {"thread_id": conversation_id}})
            full_contents = [str(message.content) for message in final_state.values["messages"]]
            check("裁剪仅用于模型请求，完整线程仍有 8 条和第一轮内容", len(full_contents) == 8 and "第1轮问题：苹果" in full_contents and "第1轮回答。" in full_contents)

            history = client.get(history_url, headers=headers_a)
            history_body = history.json()
            visible = history_body.get("messages", [])
            check("A 取历史 → 200 且返回完整 8 条可见消息", history.status_code == 200 and history_body.get("conversation_id") == conversation_id and len(visible) == 8)
            check("历史只含交替的 user/assistant", [item.get("role") for item in visible] == ["user", "assistant"] * 4)
            check("被裁掉的第一轮仍在历史接口中", visible[0] == {"role": "user", "content": "第1轮问题：苹果"} and visible[1] == {"role": "assistant", "content": "第1轮回答。"})
            check("历史接口最新一条是第 4 轮回答", visible[-1] == {"role": "assistant", "content": "第4轮回答。"})

    if failures:
        print("结果：" + str(len(failures)) + " 项失败，" + str(passed) + " 项通过。")
        return 1
    print("结果：第 5 步历史接口与上下文裁剪自检通过（" + str(passed) + " 项）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
