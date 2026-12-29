"""第 4 步真实模型验收：重启服务生命周期后，同一 conversation_id 仍记得前文。

使用真实 DeepSeek 和真实 SqliteSaver；不调用商品工具，所以不依赖 Spring Boot。
脚本用临时库、本地签发的测试 JWT，不打印 token。"""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="campus-market-d9-real-") as temp_dir:
        db_path = Path(temp_dir) / "real-memory-check.sqlite3"
        os.environ["AGENT_DB_PATH"] = str(db_path)

        import jwt
        from fastapi.testclient import TestClient
        from app import config
        from app.main import app

        now = int(time.time())
        token = jwt.encode(
            {"sub": "900101", "username": "real_memory_check", "role": "USER", "iat": now, "exp": now + 300},
            config.JWT_SECRET_BYTES,
            algorithm="HS256",
        )
        headers = {"Authorization": "Bearer " + token}
        conversations_url = "/api/agent/conversations"
        chat_url = "/api/agent/chat"
        code = "青苹果七号"

        with TestClient(app) as client:
            created = client.post(conversations_url, headers=headers, json={"title": "真实多轮记忆验收"})
            if created.status_code != 201:
                print("FAIL: 创建会话失败 HTTP " + str(created.status_code))
                return 1
            conversation_id = created.json()["conversation_id"]
            first = client.post(
                chat_url,
                headers=headers,
                json={
                    "conversation_id": conversation_id,
                    "message": "记住一个测试代号：" + code + "。请只确认你记住了，不要解释。",
                },
            )
            first_answer = first.json().get("answer", "")
            print("first_status=" + str(first.status_code))
            print("first_answer=" + first_answer[:160].replace("\n", " "))
            print("first_tool_trace_len=" + str(len(first.json().get("tool_trace", []))))
            if first.status_code != 200 or not first_answer:
                return 1
            if token in first.text:
                print("FAIL: 响应泄露了 token")
                return 1

        conn = sqlite3.connect(db_path)
        try:
            checkpoint_count = conn.execute(
                "SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (conversation_id,)
            ).fetchone()[0]
        finally:
            conn.close()
        print("checkpoints_after_shutdown=" + str(checkpoint_count))
        if checkpoint_count == 0:
            return 1

        with TestClient(app) as client:
            second = client.post(
                chat_url,
                headers=headers,
                json={"conversation_id": conversation_id, "message": "我刚才让你记住的测试代号是什么？只回答代号。"},
            )
            second_answer = second.json().get("answer", "")
            print("second_status=" + str(second.status_code))
            print("second_answer=" + second_answer[:160].replace("\n", " "))
            print("second_tool_trace_len=" + str(len(second.json().get("tool_trace", []))))
            print("memory_after_restart=" + str(code in second_answer))
            if second.status_code != 200 or code not in second_answer:
                return 1
            client.delete(conversations_url + "/" + conversation_id, headers=headers)
            return 0


if __name__ == "__main__":
    sys.exit(main())
