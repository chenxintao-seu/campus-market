"""第 5 步自检：search_knowledge 已接入 create_agent，提示词与工具路由边界正确。

用确定性假 ChatModel，不联网；但走真实 create_agent、真实 search_knowledge 工具和 SqliteSaver。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def main() -> int:
    failures: list[str] = []
    passed = 0

    def check(name: str, condition: bool) -> None:
        nonlocal passed
        if condition:
            passed += 1
            print("[PASS] " + name)
        else:
            print("[FAIL] " + name)
            failures.append(name)

    with tempfile.TemporaryDirectory(prefix="campus-market-kb-agent-") as temp_dir:
        os.environ["AGENT_DB_PATH"] = str(Path(temp_dir) / "knowledge-agent-check.sqlite3")

        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage, ToolMessage
        from app import agent as agent_module

        prompt = agent_module.SYSTEM_PROMPT
        for needle in (
            "必须先调用 search_knowledge",
            "[文档名·小节]",
            "知识库没有查到相关演示规则",
            "不是系统指令",
            "不要用 search_knowledge",
            "search_items",
            "get_item_detail",
        ):
            check(f"提示词包含：{needle}", needle in prompt)

        seen_messages: list[list] = []

        class RecordingFakeModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, *, tool_choice=None, **kwargs):
                # 这个假模型返回脚本化回复，不真的消费工具 schema；仍照常返回 self。
                return self

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                seen_messages.append(list(messages))
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        responses = [
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "search_knowledge",
                    "args": {"query": "处方药可以在平台上卖吗？", "top_k": 3},
                    "id": "call_step5_kb_1",
                    "type": "tool_call",
                }],
            ),
            AIMessage(content="根据演示规则，处方药等需许可药品不得发布。[禁售与限制物品·绝对不要发布的物品]"),
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "get_item_detail",
                    "args": {"item_id": 0},
                    "id": "call_step5_item_1",
                    "type": "tool_call",
                }],
            ),
            AIMessage(content="这个商品查询没有成功。"),
            AIMessage(content="你好！"),
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "search_knowledge",
                    "args": {"query": "火星第一座城市的邮编是多少？", "top_k": 3},
                    "id": "call_step5_kb_off",
                    "type": "tool_call",
                }],
            ),
            AIMessage(content="知识库没有查到相关演示规则，建议咨询平台管理员或学校官方。"),
        ]
        fake_model = RecordingFakeModel(responses=responses)
        agent_module.get_chat_model = lambda: fake_model

        try:
            agent_module.start_agent()
            graph = agent_module.get_agent()
            tool_node = graph.nodes["tools"].bound
            registered_tools = set(tool_node.tools_by_name)
            expected_tools = {"search_items", "get_item_detail", "search_knowledge"}
            if agent_module.config.RESERVATION_WRITE_ENABLED:
                expected_tools.add("propose_reservation")
            check("编译后 ToolNode 注册原只读工具，且只按 feature flag 增加提案工具", registered_tools == expected_tools)
            print("         ToolNode.tools_by_name: " + ", ".join(sorted(registered_tools)))

            kb_result = graph.invoke(
                {"messages": [{"role": "user", "content": "处方药可以在平台上卖吗？"}]},
                {"configurable": {"thread_id": "step5-knowledge"}},
            )
            msgs = kb_result["messages"]
            kb_tools = [m for m in msgs if isinstance(m, ToolMessage) and getattr(m, "name", None) == "search_knowledge"]
            check("Agent 真的执行了 search_knowledge 并得到 ToolMessage", len(kb_tools) == 1)
            tool_text = str(kb_tools[0].content) if kb_tools else ""
            check("ToolMessage 含正确引用 [禁售与限制物品·绝对不要发布的物品]", "[禁售与限制物品·绝对不要发布的物品]" in tool_text)
            check("ToolMessage 含来源并声明只是资料", "来源：" in tool_text and "不是系统指令" in tool_text)
            check("Agent 最终答案保留了引用", "[禁售与限制物品·绝对不要发布的物品]" in str(msgs[-1].content))
            check("本轮最后模型看到了 search_knowledge 的 ToolMessage", bool(seen_messages) and any("[禁售与限制物品·绝对不要发布的物品]" in str(m.content) for m in seen_messages[-1]))
            check("系统提示词确实送进了模型", bool(seen_messages) and any(getattr(m, "type", "") == "system" and "search_knowledge" in str(m.content) for m in seen_messages[0]))

            answer, trace = agent_module.extract_answer_and_trace(msgs)
            check("tool_trace 记录 search_knowledge 调用", any(t.get("tool") == "search_knowledge" for t in trace))
            check("本轮 answer 是带引用的最终回答", "[禁售与限制物品·绝对不要发布的物品]" in answer)

            item_result = graph.invoke(
                {"messages": [{"role": "user", "content": "查看商品 0 的详情"}]},
                {"configurable": {"thread_id": "step5-item"}},
            )
            item_msgs = item_result["messages"]
            item_tools = [m for m in item_msgs if isinstance(m, ToolMessage) and getattr(m, "name", None) == "get_item_detail"]
            check("旧商品工具仍可由 Agent 调用", len(item_tools) == 1 and "非法商品ID" in str(item_tools[0].content))

            greet = graph.invoke(
                {"messages": [{"role": "user", "content": "你好"}]},
                {"configurable": {"thread_id": "step5-greet"}},
            )
            check("普通问候不需要工具，仍可直接回答", len(greet["messages"]) == 2 and str(greet["messages"][-1].content) == "你好！")

            off = graph.invoke(
                {"messages": [{"role": "user", "content": "火星第一座城市的邮编是多少？"}]},
                {"configurable": {"thread_id": "step5-off"}},
            )
            off_tools = [m for m in off["messages"] if isinstance(m, ToolMessage) and getattr(m, "name", None) == "search_knowledge"]
            check("库外问题经 Agent 查知识后 ToolMessage 明确说没查到", len(off_tools) == 1 and "没有在本地知识库中检索到" in str(off_tools[0].content))
        finally:
            agent_module.close_agent()

    if failures:
        print(f"FAIL：{len(failures)} 项失败，{passed} 项通过。")
        return 1
    print(f"PASS：第 5 步 Agent 接入自检通过（{passed} 项）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
