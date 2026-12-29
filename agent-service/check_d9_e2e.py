"""第 6 步真实网络验收：真实 Spring Boot 登录 JWT、真实 Uvicorn、真模型、真 SQLite。

前置：MySQL80 正在运行，Spring Boot 已在 BACKEND_BASE_URL（默认 8080）启动。
本脚本会自行在 127.0.0.1:8000 启动、终止、再启动 Uvicorn；会新建两个随机测试用户
（密码随机且不打印）并在结尾删除自己创建的会话。不打印 JWT。
"""
from __future__ import annotations

import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
AGENT_URL = "http://127.0.0.1:8000"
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


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def normalize_backend(url: str) -> str:
    url = url.rstrip("/")
    if url.startswith("http://localhost"):
        url = "http://127.0.0.1" + url[len("http://localhost"):]
    return url


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_port_closed(port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not port_open(port):
            return True
        time.sleep(0.1)
    return not port_open(port)


def log_tail(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-1600:]
    except OSError:
        return ""


class UvicornServer:
    """独立的 Uvicorn 子进程，可按真正进程重启来验收持久化。"""

    def __init__(self, log_path: Path, db_path: Path) -> None:
        self.log_path = log_path
        self.db_path = db_path
        self.proc: subprocess.Popen | None = None
        self.log_handle = None

    def start(self) -> None:
        env = os.environ.copy()
        env["AGENT_DB_PATH"] = str(self.db_path)
        env["PYTHONUTF8"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.log_handle = self.log_path.open("wb")
        self.proc = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning",
            ],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 60
        probe = httpx.Client(trust_env=False, timeout=1.0)
        try:
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError("Uvicorn 提前退出：" + log_tail(self.log_path))
                try:
                    if probe.get(AGENT_URL + "/health").status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            raise RuntimeError("Uvicorn 60 秒未就绪：" + log_tail(self.log_path))
        finally:
            probe.close()

    def stop(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            self.proc = None
        if self.log_handle is not None:
            self.log_handle.close()
            self.log_handle = None


def db_counts(db_path: Path, thread_id: str) -> tuple[int, int, int | None]:
    """返回 (checkpoints 行数, writes 行数, 元数据行数)；没有元数据表时第三项为 None。"""
    conn = sqlite3.connect(str(db_path))
    try:
        checkpoints = conn.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (thread_id,)).fetchone()[0]
        writes = conn.execute("SELECT COUNT(*) FROM writes WHERE thread_id = ?", (thread_id,)).fetchone()[0]
        try:
            meta = conn.execute("SELECT COUNT(*) FROM conversations WHERE id = ?", (thread_id,)).fetchone()[0]
        except sqlite3.OperationalError:
            meta = None
        return checkpoints, writes, meta
    finally:
        conn.close()


def main() -> int:
    os.chdir(ROOT)
    from app import config as app_config

    backend = normalize_backend(app_config.BACKEND_BASE_URL)
    db_path = app_config.AGENT_DB_PATH
    base = AGENT_URL + "/api/agent/conversations"
    chat_url = AGENT_URL + "/api/agent/chat"
    client = httpx.Client(trust_env=False, timeout=httpx.Timeout(240.0, connect=5.0))
    first_server = UvicornServer(Path(tempfile.gettempdir()) / "d9-none.log", db_path)
    second_server = UvicornServer(Path(tempfile.gettempdir()) / "d9-none.log", db_path)
    token_a = token_b = None
    conv_a = conv_b = None

    with tempfile.TemporaryDirectory(prefix="campus-market-d9-e2e-") as log_dir:
        first_server.log_path = Path(log_dir) / "uvicorn-1.log"
        second_server.log_path = Path(log_dir) / "uvicorn-2.log"
        try:
            ready = client.get(backend + "/api/categories")
            if ready.status_code != 200:
                print("PRECONDITION_FAIL: Spring Boot/MySQL 未就绪，/api/categories HTTP " + str(ready.status_code))
                return 1
            check("真实 Spring Boot 公共分类接口 → 200", ready.status_code == 200)
            if port_open(8000):
                print("PRECONDITION_FAIL: 8000 已被占用，请先停止已有 Uvicorn；本验收要自行重启进程")
                return 1

            suffix = secrets.token_hex(4)
            users = [
                ("d9e2e_a_" + suffix, "Aa9_" + secrets.token_hex(12), "D9验收甲" + suffix),
                ("d9e2e_b_" + suffix, "Aa9_" + secrets.token_hex(12), "D9验收乙" + suffix),
            ]
            tokens: list[str] = []
            user_ids: list[int] = []
            for index, (username, password, nickname) in enumerate(users):
                tag = "A" if index == 0 else "B"
                register = client.post(
                    backend + "/api/auth/register",
                    json={"username": username, "password": password, "nickname": nickname},
                )
                check(tag + " 在 Spring Boot 真实注册 → 201", register.status_code == 201)
                login = client.post(
                    backend + "/api/auth/login",
                    json={"username": username, "password": password},
                )
                data = login.json().get("data") or {}
                token = data.get("token") or ""
                user = data.get("user") or {}
                check(tag + " 真实登录 → 200 且拿到 token", login.status_code == 200 and bool(token))
                if not token:
                    raise RuntimeError(tag + " 登录没有返回 token，停止后续验收")
                tokens.append(token)
                user_ids.append(int(user["id"]))
                me = client.get(backend + "/api/user/me", headers=bearer(token))
                check(tag + " token 调 /api/user/me → 200 且 id 对齐", me.status_code == 200 and (me.json().get("data") or {}).get("id") == user_ids[-1])
            token_a, token_b = tokens
            check("A、B 是两个不同的真实用户且 JWT 不同", user_ids[0] != user_ids[1] and token_a != token_b)

            candidates = client.get(
                backend + "/api/items",
                params={"current": 1, "size": 20, "sort": "latest", "status": 1, "maxPrice": 500},
            )
            candidate_data = (candidates.json().get("data") or {})
            records = candidate_data.get("records") or []
            check("真实 500 元内候选商品非空", candidates.status_code == 200 and bool(records))
            if not records:
                raise RuntimeError("没有可验收的商品；当前环境没有 500 元内在售商品")
            expected_min = min(Decimal(str(item["price"])) for item in records)
            expected_text = format(expected_min.normalize(), "f")
            print("expected_min_price=" + expected_text + "; candidate_returned=" + str(len(records)))

            first_server.start()
            first_pid = first_server.proc.pid
            check("第一次 Uvicorn 真实监听 /health → 200", client.get(AGENT_URL + "/health").status_code == 200)
            check("无 token 列会话 → 401", client.get(base).status_code == 401)
            check("无效 token 列会话 → 401", client.get(base, headers=bearer("not.a.jwt")).status_code == 401)

            created_a = client.post(base, headers=bearer(token_a), json={"title": "D9 真实网络验收 A"})
            created_b = client.post(base, headers=bearer(token_b), json={"title": "D9 真实网络验收 B"})
            check("A、B 都用自己的真实 token 创建会话 → 201", created_a.status_code == 201 and created_b.status_code == 201)
            conv_a = (created_a.json() or {}).get("conversation_id")
            conv_b = (created_b.json() or {}).get("conversation_id")
            if not conv_a or not conv_b:
                raise RuntimeError("创建会话未返回 conversation_id")
            original_updated = created_a.json().get("updated_at", "")

            ids_a = [c["conversation_id"] for c in client.get(base, headers=bearer(token_a)).json().get("conversations", [])]
            ids_b = [c["conversation_id"] for c in client.get(base, headers=bearer(token_b)).json().get("conversations", [])]
            check("会话列表按登录用户隔离", conv_a in ids_a and conv_b not in ids_a and conv_b in ids_b and conv_a not in ids_b)

            hist_a = base + "/" + conv_a + "/messages"
            check("B 读 A 的历史 → 404", client.get(hist_a, headers=bearer(token_b)).status_code == 404)
            check("B 改 A 的标题 → 404", client.patch(base + "/" + conv_a, headers=bearer(token_b), json={"title": "B 不应成功"}).status_code == 404)
            check("B 删 A 的会话 → 404", client.delete(base + "/" + conv_a, headers=bearer(token_b)).status_code == 404)
            check("B 往 A 的会话发消息 → 404", client.post(chat_url, headers=bearer(token_b), json={"conversation_id": conv_a, "message": "B 不应写入"}).status_code == 404)
            check("B 的越权尝试后 A 的会话仍在且历史为空", len(client.get(hist_a, headers=bearer(token_a)).json().get("messages", [])) == 0)
            check("chat 无 token → 401", client.post(chat_url, json={"conversation_id": conv_a, "message": "你好"}).status_code == 401)
            check("chat 无效 token → 401", client.post(chat_url, headers=bearer("not.a.jwt"), json={"conversation_id": conv_a, "message": "你好"}).status_code == 401)

            first = client.post(chat_url, headers=bearer(token_a), json={"conversation_id": conv_a, "message": "500 元内的在售商品有哪些？"})
            first_body = first.json()
            answer1 = first_body.get("answer", "")
            trace1 = first_body.get("tool_trace", [])
            check("A 第一次真实 /chat → 200", first.status_code == 200)
            check("第一轮 tool_trace 含真实 search_items 调用", any(item.get("tool") == "search_items" for item in trace1))
            check("第一轮回答引用真实最低价（不编造）", expected_text in answer1)
            check("第一轮响应与 trace 未回显 JWT", token_a not in first.text and token_a not in str(trace1))
            print("first_answer_preview=" + answer1[:650].replace("\n", " "))

            history1 = client.get(hist_a, headers=bearer(token_a))
            visible1 = history1.json().get("messages", [])
            check("第一轮后历史接口返回 2 条 user/assistant", history1.status_code == 200 and len(visible1) == 2)
            check("历史里第一轮回答与 chat 返回一致", visible1[0].get("role") == "user" and visible1[0].get("content") == "500 元内的在售商品有哪些？" and visible1[1] == {"role": "assistant", "content": answer1})
            listed_after_first = client.get(base, headers=bearer(token_a)).json().get("conversations", [])
            updated1 = next(item["updated_at"] for item in listed_after_first if item["conversation_id"] == conv_a)
            check("聊天后 updated_at 被推进", updated1 > original_updated)

            first_server.stop()
            first_closed = wait_port_closed(8000)
            check("旧 Uvicorn 进程已退出，8000 不再监听", first_closed)
            if not first_closed:
                raise RuntimeError("旧 Uvicorn 的 8000 未释放，不能证明重启")
            counts1 = db_counts(db_path, conv_a)
            check("关闭旧进程后 SQLite 仍有 checkpoints 和 writes", counts1[0] > 0 and counts1[1] > 0)
            client.close()
            client = httpx.Client(trust_env=False, timeout=httpx.Timeout(240.0, connect=5.0))

            second_server.start()
            check("新 Uvicorn 进程启动后 /health → 200", client.get(AGENT_URL + "/health").status_code == 200)
            check("重启后的 Uvicorn PID 与旧进程不同", second_server.proc.pid != first_pid and second_server.proc.pid is not None)
            second = client.post(chat_url, headers=bearer(token_a), json={"conversation_id": conv_a, "message": "这些里面最便宜那件多少钱？只回答价格。"})
            second_body = second.json()
            answer2 = second_body.get("answer", "")
            trace2 = second_body.get("tool_trace", [])
            check("真正重启 Uvicorn 后同一 conversation_id 第二轮 → 200", second.status_code == 200)
            check("重启后续聊引用前一轮的真实最低价", expected_text in answer2)
            check("第二轮没有重新调用工具，tool_trace 为空", trace2 == [])
            check("第二轮响应未回显 JWT", token_a not in second.text and token_a not in str(trace2))
            print("second_answer_preview=" + answer2[:300].replace("\n", " "))

            history2 = client.get(hist_a, headers=bearer(token_a)).json().get("messages", [])
            check("重启后历史接口仍返回累计 4 条可见消息", len(history2) == 4 and [m.get("role") for m in history2] == ["user", "assistant", "user", "assistant"])
            check("重启后历史中保留第一轮问答", history2[0].get("content") == "500 元内的在售商品有哪些？" and history2[1].get("content") == answer1)
            check("历史最新一条等于第二轮回答", history2[-1] == {"role": "assistant", "content": answer2})
            check("重启后 B 仍读不到 A 的历史", client.get(hist_a, headers=bearer(token_b)).status_code == 404)
            listed_after_second = client.get(base, headers=bearer(token_a)).json().get("conversations", [])
            updated2 = next(item["updated_at"] for item in listed_after_second if item["conversation_id"] == conv_a)
            check("第二轮后 updated_at 再次推进", updated2 > updated1)

            deleted_a = client.delete(base + "/" + conv_a, headers=bearer(token_a))
            deleted_b = client.delete(base + "/" + conv_b, headers=bearer(token_b))
            check("A、B 删除自己的验收会话 → 204", deleted_a.status_code == 204 and deleted_b.status_code == 204)
            check("删除后 A 的历史接口 → 404", client.get(hist_a, headers=bearer(token_a)).status_code == 404)
            check("删除后 SQLite 元数据、checkpoints、writes 都为 0", db_counts(db_path, conv_a) == (0, 0, 0) and db_counts(db_path, conv_b) == (0, 0, 0))

            second_server.stop()
            check("第二次 Uvicorn 进程已退出，8000 不再监听", wait_port_closed(8000))
            combined_logs = first_server.log_path.read_bytes() + second_server.log_path.read_bytes()
            check("两次 Uvicorn 日志都未出现真实 JWT", token_a.encode() not in combined_logs and token_b.encode() not in combined_logs)
        except Exception as exc:
            print("[ERROR] " + type(exc).__name__ + "：" + str(exc)[:1000])
            failures.append("未预期异常" + type(exc).__name__)
        finally:
            first_server.stop()
            second_server.stop()
            try:
                client.close()
            except Exception:
                pass
            cleanup = httpx.Client(trust_env=False, timeout=5.0)
            try:
                if conv_a and token_a:
                    cleanup.delete(base + "/" + conv_a, headers=bearer(token_a))
                if conv_b and token_b:
                    cleanup.delete(base + "/" + conv_b, headers=bearer(token_b))
            except Exception:
                pass
            finally:
                cleanup.close()

    if failures:
        print("结果：第 6 步真实网络验收失败，" + str(len(failures)) + " 项失败，" + str(passed) + " 项通过。")
        return 1
    print("结果：第 6 步真实网络验收通过（" + str(passed) + " 项）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
