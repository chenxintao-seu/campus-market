"""第 11 天第 2 步契约自检：页面上下文、工具证据、默认兼容与刷新恢复。

不联网：用临时 SQLite、假 ChatModel、假公开商品响应和假向量命中。
运行目录必须是 agent-service，使用 .venv 的 Python。
"""
from __future__ import annotations
import os
import sys
import tempfile
import time
from pathlib import Path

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


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="campus-market-d11-contract-") as temp_dir:
        os.environ["AGENT_DB_PATH"] = str(Path(temp_dir) / "d11-contract.sqlite3")

        import jwt
        from fastapi.testclient import TestClient
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage, ToolMessage
        from app import agent as agent_module, config, knowledge
        from app import main as main_module
        from app import tools as tools_module

        public_item = {
            "id": 501,
            "sellerId": 7,
            "seller": {"id": 7, "nickname": "公开卖家昵称"},
            "categoryId": 3,
            "title": "公开上下文哨兵-折叠自行车",
            "description": "公开描述：九成新，可在图书馆门口见面。",
            "price": 777.5,
            "status": 1,
            "imageUrl": "/uploads/items/context-sentinel.jpg",
        }
        search_records = [
            {
                "id": 276, "sellerId": 8, "categoryId": 2,
                "title": "真实搜索哨兵自行车", "description": "搜索返回的描述",
                "imageUrl": "/uploads/items/search-sentinel-276.jpg",
                "price": 350.0, "status": 1,
            },
            {
                "id": 277, "sellerId": 9, "categoryId": 2,
                "title": "第二辆真实搜索哨兵自行车", "description": "第二条",
                "imageUrl": "/uploads/items/search-sentinel-277.jpg",
                "price": 420.0, "status": 1,
            },
        ]
        kb_rows = [
            {
                "chunk_id": "kb-04-s01-c01",
                "text": "选白天、人多、有监控的公共场所，不单独去偏僻地方。",
                "metadata": {
                    "doc_title": "线下见面安全",
                    "section": "地点与时间",
                    "source": "CampusTrade 项目自拟演示知识库（非官方）",
                    "updated_at": "2026-12-29",
                },
                "similarity": 0.71, "distance": 0.29,
            },
            {
                "chunk_id": "kb-04-s02-c01",
                "text": "先在公共区域见到人和物，再开始验货。",
                "metadata": {
                    "doc_title": "线下见面安全",
                    "section": "到达前后",
                    "source": "CampusTrade 项目自拟演示知识库（非官方）",
                    "updated_at": "2026-12-29",
                },
                "similarity": 0.66, "distance": 0.34,
            },
        ]

        original_get_json = tools_module._get_json
        original_search_chunks = knowledge.search_chunks
        original_get_chat_model = agent_module.get_chat_model
        lookup_calls: list[int] = []

        def fake_get_json(url: str, params: dict | None = None) -> dict:
            if url.endswith("/api/items"):
                keyword = (params or {}).get("keyword", "")
                if keyword == "不存在-哨兵":
                    return {"code": 0, "data": {"records": [], "total": 0}}
                return {"code": 0, "data": {"records": search_records, "total": len(search_records)}}
            if url.endswith(f"/api/items/{public_item['id']}"):
                lookup_calls.append(public_item["id"])
                return {"code": 0, "data": public_item}
            if url.endswith("/api/items/999999"):
                lookup_calls.append(999999)
                return {"code": 40401, "message": "not found"}
            if url.endswith("/api/items/888888"):
                lookup_calls.append(888888)
                raise RuntimeError("连不上后端：Spring Boot 未启动或不可达")
            raise AssertionError("未预期的商品 URL：" + url)

        def fake_search_chunks(query: str, top_k: int = 4) -> list[dict]:
            if "火星" in query:
                low = dict(kb_rows[0])
                low["similarity"] = 0.10
                low["distance"] = 0.90
                return [low]
            return kb_rows[:top_k]

        tools_module._get_json = fake_get_json
        knowledge.search_chunks = fake_search_chunks

        try:
            # 直接打工具 ToolMessage：验证 content_and_artifact 的结构化状态与字段。
            direct = tools_module.search_items.invoke({
                "name": "search_items", "args": {"keyword": "自行车", "max_price": 500, "status": 1},
                "id": "direct-items", "type": "tool_call",
            })
            check("直接工具调用返回 ToolMessage 且文字仍是字符串",
                  type(direct).__name__ == "ToolMessage" and isinstance(direct.content, str))
            check("search_items artifact 为 success 并含真实商品字段",
                  isinstance(direct.artifact, dict) and direct.artifact.get("status") == "success"
                  and direct.artifact.get("items", [{}])[0].get("id") == 276
                  and direct.artifact["items"][0].get("title") == "真实搜索哨兵自行车")
            empty_direct = tools_module.search_items.invoke({
                "name": "search_items", "args": {"keyword": "不存在-哨兵"},
                "id": "direct-empty", "type": "tool_call",
            })
            check("search_items 无结果 artifact 为 empty 且 items 为空",
                  empty_direct.artifact.get("status") == "empty"
                  and empty_direct.artifact.get("items") == []
                  and "没有找到匹配的商品" in empty_direct.content)
            bad_direct = tools_module.get_item_detail.invoke({
                "name": "get_item_detail", "args": {"item_id": 0},
                "id": "direct-bad", "type": "tool_call",
            })
            check("get_item_detail 非法 ID artifact 为 error 且旧文字不变",
                  bad_direct.artifact.get("status") == "error"
                  and bad_direct.artifact.get("items") == []
                  and "非法商品ID" in bad_direct.content)
            kb_direct = tools_module.search_knowledge.invoke({
                "name": "search_knowledge", "args": {"query": "线下见面选哪里", "top_k": 2},
                "id": "direct-kb", "type": "tool_call",
            })
            check("search_knowledge artifact 是 success 并保留真实来源和片段",
                  kb_direct.artifact.get("status") == "success"
                  and len(kb_direct.artifact.get("sources", [])) == 2
                  and kb_direct.artifact["sources"][0]["doc_title"] == "线下见面安全"
                  and kb_direct.artifact["sources"][0]["section"] == "地点与时间"
                  and kb_direct.artifact["sources"][0]["snippets"][0]["text"] == kb_rows[0]["text"])
            kb_empty = tools_module.search_knowledge.invoke({
                "name": "search_knowledge", "args": {"query": "火星的邮编", "top_k": 2},
                "id": "direct-kb-empty", "type": "tool_call",
            })
            check("search_knowledge 低于阈值 artifact 为 empty 且 sources 为空",
                  kb_empty.artifact.get("status") == "empty"
                  and kb_empty.artifact.get("sources") == []
                  and "没有在本地知识库中检索到" in kb_empty.content)

            legacy_answer, legacy_trace = agent_module.extract_answer_and_trace([
                AIMessage(content="", tool_calls=[{
                    "name": "search_items", "args": {"keyword": "旧消息"},
                    "id": "call_old_no_artifact", "type": "tool_call",
                }]),
                ToolMessage(content="旧工具结果", name="search_items",
                            tool_call_id="call_old_no_artifact"),
            ])
            check("旧 ToolMessage 没有 artifact 时 trace 不带伪造的 status",
                  "status" not in legacy_trace[0] and "status" not in legacy_trace[1]
                  and "args_summary" in legacy_trace[0])

            seen_calls: list[list[tuple[str, str]]] = []
            final_answer = "建议白天到人多、有监控的公共场所见面 [线下见面安全·地点与时间]。"
            second_answer = "下一轮只根据对话历史回答。"

            class RecordingFakeModel(FakeMessagesListChatModel):
                def bind_tools(self, tools, *, tool_choice=None, **kwargs):
                    return self

                def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                    seen_calls.append([(getattr(m, "type", ""), str(m.content)) for m in messages])
                    return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

            responses = [
                AIMessage(content="", tool_calls=[{
                    "name": "search_items",
                    "args": {"keyword": "自行车", "max_price": 500, "status": 1},
                    "id": "call_d11_items", "type": "tool_call",
                }]),
                AIMessage(content="", tool_calls=[{
                    "name": "search_knowledge",
                    "args": {"query": "线下见面选哪里", "top_k": 2},
                    "id": "call_d11_kb", "type": "tool_call",
                }]),
                AIMessage(content=final_answer),
                AIMessage(content=second_answer),
            ]
            fake_model = RecordingFakeModel(responses=responses)
            agent_module.get_chat_model = lambda: fake_model

            now = int(time.time())
            def make_token(user_id: int, username: str) -> str:
                return jwt.encode(
                    {"sub": str(user_id), "username": username, "role": "USER",
                     "iat": now, "exp": now + 3600},
                    config.JWT_SECRET_BYTES, algorithm="HS256",
                )

            token_a = make_token(311, "d11_alice")
            token_b = make_token(312, "d11_bob")
            headers_a = {"Authorization": "Bearer " + token_a}
            headers_b = {"Authorization": "Bearer " + token_b}
            base = "/api/agent/conversations"
            chat_url = "/api/agent/chat"
            first_user = "请看看这个商品，再帮我找 500 元内自行车并查线下见面规则。"
            second_user = "没有页面上下文时还能接着聊吗？"

            with TestClient(main_module.app) as client:
                created = client.post(base, headers=headers_a, json={"title": "D11 契约"})
                cid = created.json().get("conversation_id", "")
                check("创建 D11 契约会话 → 201", created.status_code == 201 and bool(cid))
                history_url = base + "/" + cid + "/messages"
                lookup_calls.clear()

                no_token = client.post(chat_url, json={"conversation_id": cid, "message": "你好", "item_id": 501})
                check("带 item_id 但无 token → 401，且不读取商品不调用模型",
                      no_token.status_code == 401 and lookup_calls == [] and len(seen_calls) == 0)
                b_steal = client.post(chat_url, headers=headers_b,
                                      json={"conversation_id": cid, "message": "偷看", "item_id": 501})
                check("B 向 A 的会话带 item_id 发消息 → 404，且不读取商品不调用模型",
                      b_steal.status_code == 404 and lookup_calls == [] and len(seen_calls) == 0)
                missing_conv = client.post(chat_url, headers=headers_a,
                                           json={"conversation_id": "0" * 32, "message": "你好", "item_id": 501})
                check("不存在会话带 item_id → 404，不读取商品不调用模型",
                      missing_conv.status_code == 404 and lookup_calls == [] and len(seen_calls) == 0)
                for bad_value in (0, -1, "abc"):
                    bad_req = client.post(chat_url, headers=headers_a,
                                          json={"conversation_id": cid, "message": "你好", "item_id": bad_value})
                    check("非法 item_id=" + repr(bad_value) + " → 422 且不调用模型",
                          bad_req.status_code == 422 and len(seen_calls) == 0)
                missing_item = client.post(chat_url, headers=headers_a,
                                           json={"conversation_id": cid, "message": "你好", "item_id": 999999})
                check("商品不存在 → 404，且不调用模型",
                      missing_item.status_code == 404 and "不存在" in missing_item.text and len(seen_calls) == 0)
                unavailable = client.post(chat_url, headers=headers_a,
                                          json={"conversation_id": cid, "message": "你好", "item_id": 888888})
                check("公开商品接口不可用 → 503，且不调用模型",
                      unavailable.status_code == 503 and len(seen_calls) == 0)
                check("以上失败请求均未调用模型", len(seen_calls) == 0)
                lookup_calls.clear()

                spoof = {
                    "userId": 424242, "user_id": 424242, "price": 0.01,
                    "title": "SPOOF_TITLE_SHOULD_NOT_APPEAR",
                    "seller": {"nickname": "SPOOF_SELLER_SHOULD_NOT_APPEAR"},
                }
                first = client.post(chat_url, headers=headers_a,
                                    json={"conversation_id": cid, "message": first_user,
                                          "item_id": 501, **spoof})
                first_body = first.json()
                check("合法 item_id 的第一轮 chat → 200 且调用了模型 3 次",
                      first.status_code == 200 and len(seen_calls) == 3)
                check("answer 来自本轮最终 AI 消息", first_body.get("answer") == final_answer)
                check("响应不回显 token", token_a not in first.text)
                check("公开商品只读读取了一次", lookup_calls == [501])

                trace = first_body.get("tool_trace", [])
                check("tool_trace 保留旧事件并有 4 条（两次调用+两次返回）", len(trace) == 4)
                check("tool_trace 调用事件带 args_summary、call_id、status",
                      trace[0].get("tool") == "search_items"
                      and trace[0].get("call_id") == "call_d11_items"
                      and trace[0].get("status") == "success"
                      and "keyword=自行车" in trace[0].get("args_summary", "")
                      and trace[0].get("args") == {"keyword": "自行车", "max_price": 500, "status": 1})
                check("tool_trace 结果事件带 status，且旧 result 仍在",
                      trace[1].get("call_id") == "call_d11_items"
                      and trace[1].get("status") == "success"
                      and trace[1].get("result", "").startswith("找到 2 件商品"))
                check("search_knowledge 的调用与返回也带状态",
                      trace[2].get("tool") == "search_knowledge" and trace[2].get("status") == "success"
                      and trace[3].get("tool") == "search_knowledge" and trace[3].get("status") == "success")

                expected_items = [
                    {k: r.get(k) for k in ("id", "title", "price", "status", "categoryId", "imageUrl")}
                    for r in search_records
                ]
                check("items 是工具真实返回的 2 张去重商品卡片", first_body.get("items") == expected_items)
                expected_sources = [{
                    "doc_title": r["metadata"]["doc_title"],
                    "section": r["metadata"]["section"],
                    "source": r["metadata"]["source"],
                    "updated_at": r["metadata"]["updated_at"],
                    "snippets": [{"chunk_id": r["chunk_id"], "text": r["text"]}],
                } for r in kb_rows]
                check("sources 是工具真实返回的 2 个来源及可展开片段", first_body.get("sources") == expected_sources)

                first_call_text = "\n".join(content for _, content in seen_calls[0])
                check("第一次模型请求的 system 中确实有后端读取的页面商品资料",
                      "当前页面商品上下文" in first_call_text
                      and "公开上下文哨兵-折叠自行车" in first_call_text
                      and "777.5" in first_call_text
                      and "公开卖家昵称" in first_call_text)
                check("本轮工具调用后的每一次模型请求仍带同一页面上下文",
                      all("当前页面商品上下文" in "\n".join(content for _, content in call)
                          for call in seen_calls[:3]))
                check("前端伪造的 userId/price/title/seller 没有进入模型消息",
                      all(s not in first_call_text for s in (
                          "424242", "0.01", "SPOOF_TITLE_SHOULD_NOT_APPEAR",
                          "SPOOF_SELLER_SHOULD_NOT_APPEAR",
                      )))
                check("模型消息没有拿到 token", token_a not in first_call_text)

                state = agent_module.get_agent().get_state({"configurable": {"thread_id": cid}})
                state_text = "\n".join(str(m.content) for m in (state.values or {}).get("messages", []))
                check("页面上下文只在运行时，不进入 checkpoint 消息",
                      "当前页面商品上下文" not in state_text
                      and "公开上下文哨兵-折叠自行车" not in state_text)

                old_history = client.get(history_url, headers=headers_a)
                old_messages = old_history.json().get("messages", [])
                check("不传 include_evidence 时历史仍是旧形状 {role,content}",
                      old_history.status_code == 200 and len(old_messages) == 2
                      and all(set(m) == {"role", "content"} for m in old_messages))
                with_evidence = client.get(history_url + "?include_evidence=true", headers=headers_a)
                ev_messages = with_evidence.json().get("messages", [])
                check("include_evidence=true 时 assistant 附带与当轮一致的真实证据",
                      with_evidence.status_code == 200 and len(ev_messages) == 2
                      and set(ev_messages[1]) == {"role", "content", "tool_trace", "sources", "items"}
                      and ev_messages[1]["tool_trace"] == first_body["tool_trace"]
                      and ev_messages[1]["sources"] == first_body["sources"]
                      and ev_messages[1]["items"] == first_body["items"])
                check("include_evidence=true 时 user 消息仍只有 role/content",
                      ev_messages[0] == {"role": "user", "content": first_user})
                check("include_evidence=true 仍受鉴权与会话归属保护",
                      client.get(history_url + "?include_evidence=true", headers=headers_b).status_code == 404
                      and client.get(history_url + "?include_evidence=true").status_code == 401)

                calls_before_second = len(seen_calls)
                second = client.post(chat_url, headers=headers_a,
                                     json={"conversation_id": cid, "message": second_user})
                second_body = second.json()
                check("不带 item_id 的第二轮仍可继续聊天 → 200 且只多一次模型调用",
                      second.status_code == 200 and len(seen_calls) == calls_before_second + 1)
                check("第二轮没有调用工具，evidence 为空数组",
                      second_body.get("answer") == second_answer
                      and second_body.get("tool_trace") == []
                      and second_body.get("sources") == []
                      and second_body.get("items") == [])
                second_system = "\n".join(content for kind, content in seen_calls[-1] if kind == "system")
                check("上一轮页面上下文没有残留到下一轮模型请求",
                      "当前页面商品上下文" not in second_system and "公开上下文哨兵" not in second_system)

                history_two = client.get(history_url + "?include_evidence=true", headers=headers_a).json()
                messages_two = history_two.get("messages", [])
                check("第二轮后带证据历史累计 4 条，最新助手证据为空数组",
                      len(messages_two) == 4 and messages_two[-1].get("content") == second_answer
                      and messages_two[-1].get("tool_trace") == []
                      and messages_two[-1].get("sources") == [] and messages_two[-1].get("items") == [])
                saved_history = history_two

            agent_module.get_chat_model = lambda: RecordingFakeModel(responses=[])
            with TestClient(main_module.app) as reopened:
                restored = reopened.get(history_url + "?include_evidence=true", headers=headers_a)
                check("关闭并重开 lifespan 后，刷新历史仍能恢复 tool_trace/sources/items",
                      restored.status_code == 200 and restored.json() == saved_history)
                restored_default = reopened.get(history_url, headers=headers_a).json()
                check("重开后的不带参数历史仍只有旧字段",
                      all(set(m) == {"role", "content"} for m in restored_default.get("messages", [])))
        finally:
            tools_module._get_json = original_get_json
            knowledge.search_chunks = original_search_chunks
            agent_module.get_chat_model = original_get_chat_model

    if failures:
        print(f"结果：{len(failures)} 项失败，{passed} 项通过。")
        return 1
    print(f"结果：D11 契约自检通过（{passed} 项）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
