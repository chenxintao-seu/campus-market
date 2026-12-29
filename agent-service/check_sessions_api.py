"""第 3 步自检：会话 API 的 JWT 保护、归属隔离与 CRUD（临时库，不调用模型）。"""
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
    with tempfile.TemporaryDirectory(prefix="campus-market-d9-api-") as temp_dir:
        db_path = Path(temp_dir) / "api-check.sqlite3"
        os.environ["AGENT_DB_PATH"] = str(db_path)

        from fastapi.testclient import TestClient
        import jwt
        from app import config
        from app import session_store as store
        from app.main import app

        def make_token(user_id: int, username: str) -> str:
            now = int(time.time())
            return jwt.encode(
                {
                    "sub": str(user_id),
                    "username": username,
                    "role": "USER",
                    "iat": now,
                    "exp": now + 300,
                },
                config.JWT_SECRET_BYTES,
                algorithm="HS256",
            )

        token_a = make_token(101, "api_alice")
        token_b = make_token(102, "api_bob")
        headers_a = {"Authorization": "Bearer " + token_a}
        headers_b = {"Authorization": "Bearer " + token_b}
        base = "/api/agent/conversations"

        with TestClient(app) as client:
            check("lifespan 在启动时初始化临时数据库", db_path.exists())
            check("health 仍然公开", client.get("/health").status_code == 200)

            unauthorized = [
                client.get(base),
                client.post(base, json={"title": "无令牌"}),
                client.patch(base + "/missing", json={"title": "无令牌"}),
                client.delete(base + "/missing"),
            ]
            check("GET/POST/PATCH/DELETE 无 token 均 401", all(r.status_code == 401 for r in unauthorized))
            check("401 文案统一", all(r.json().get("detail") == "未登录或登录已过期" for r in unauthorized))
            check("坏 token 列会话 → 401", client.get(base, headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401)

            response_a = client.post(
                base,
                headers=headers_a,
                json={"title": "  A 的会话  ", "user_id": 999, "userId": 999},
            )
            a = response_a.json()
            a_id = a.get("conversation_id", "")
            check("A 创建会话 → 201", response_a.status_code == 201)
            check("响应只有约定的四个字段", set(a) == {"conversation_id", "title", "created_at", "updated_at"})
            check("conversation_id 是 32 位十六进制", len(a_id) == 32 and all(c in "0123456789abcdef" for c in a_id))
            check("创建时去掉标题首尾空格", a.get("title") == "A 的会话")
            check("请求体伪造 user_id 不改变归属", store.get_conversation(101, a_id) is not None and store.get_conversation(999, a_id) is None)
            check("创建响应不回显 token", token_a not in response_a.text)

            response_b = client.post(
                base,
                headers={**headers_b, "X-User-Id": "101"},
                json={"title": "B 的会话", "user_id": 101},
            )
            b = response_b.json()
            b_id = b.get("conversation_id", "")
            check("B 创建会话 → 201", response_b.status_code == 201)
            check("X-User-Id 和请求体 user_id 都不改变 B 的归属", store.get_conversation(102, b_id) is not None and store.get_conversation(101, b_id) is None)

            response_default = client.post(base, headers=headers_a)
            default = response_default.json()
            default_id = default.get("conversation_id", "")
            check("POST 不传 body 使用默认标题", response_default.status_code == 201 and default.get("title") == store.DEFAULT_TITLE)

            listed_a = client.get(base, headers=headers_a)
            a_list = listed_a.json().get("conversations", [])
            a_ids = {item.get("conversation_id") for item in a_list}
            check("A 的列表只包含 A 的两个会话", listed_a.status_code == 200 and a_ids == {a_id, default_id} and len(a_list) == 2)
            check("刚创建的默认会话排在最前", a_list[0].get("conversation_id") == default_id)
            listed_b = client.get(base, headers=headers_b).json().get("conversations", [])
            check("B 的列表只包含 B 的会话", [item.get("conversation_id") for item in listed_b] == [b_id])
            check("列表项不暴露 user_id", all("user_id" not in item for item in a_list))

            blocked_rename = client.patch(base + "/" + a_id, headers=headers_b, json={"title": "被 B 改了"})
            check("B 改 A 的会话 → 404", blocked_rename.status_code == 404 and blocked_rename.json().get("detail") == "会话不存在")
            after_blocked = client.get(base, headers=headers_a).json().get("conversations", [])
            still_a = next((item for item in after_blocked if item.get("conversation_id") == a_id), {})
            check("B 改名没有修改 A 的标题", still_a.get("title") == "A 的会话")

            renamed_response = client.patch(base + "/" + a_id, headers=headers_a, json={"title": "  更新后的标题  "})
            renamed = renamed_response.json()
            check("A 改自己的会话 → 200", renamed_response.status_code == 200)
            check("改名结果规范化标题并保留 created_at", renamed.get("title") == "更新后的标题" and renamed.get("created_at") == a.get("created_at"))
            check("改名推进 updated_at", renamed.get("updated_at", "") > a.get("updated_at", ""))
            refreshed = client.get(base, headers=headers_a).json().get("conversations", [])
            check("更新后的会话排到首位", refreshed[0].get("conversation_id") == a_id)

            blank_response = client.patch(base + "/" + a_id, headers=headers_a, json={"title": "   "})
            check("空白标题 → 400", blank_response.status_code == 400 and blank_response.json().get("detail") == "会话标题不能为空")
            missing_response = client.patch(base + "/" + "0" * 32, headers=headers_a, json={"title": "x"})
            check("A 改不存在的会话 → 404", missing_response.status_code == 404)

            blocked_delete = client.delete(base + "/" + a_id, headers=headers_b)
            check("B 删 A 的会话 → 404", blocked_delete.status_code == 404 and blocked_delete.json().get("detail") == "会话不存在")
            ids_after_blocked_delete = [item.get("conversation_id") for item in client.get(base, headers=headers_a).json().get("conversations", [])]
            check("B 删除失败后 A 的会话仍在", a_id in ids_after_blocked_delete)

            own_delete = client.delete(base + "/" + a_id, headers=headers_a)
            check("A 删自己的会话 → 204 且无响应体", own_delete.status_code == 204 and own_delete.content == b"")
            ids_after_delete = [item.get("conversation_id") for item in client.get(base, headers=headers_a).json().get("conversations", [])]
            check("删除后 A 列表不再包含该会话", a_id not in ids_after_delete)
            check("重复删除同一个 id → 404", client.delete(base + "/" + a_id, headers=headers_a).status_code == 404)
            b_ids_after = [item.get("conversation_id") for item in client.get(base, headers=headers_b).json().get("conversations", [])]
            check("A 删除自己的会话不影响 B 的会话", b_ids_after == [b_id])

    if failures:
        print("结果：" + str(len(failures)) + " 项失败，" + str(passed) + " 项通过。")
        return 1
    print("结果：第 3 步会话 API 自检通过（" + str(passed) + " 项）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
