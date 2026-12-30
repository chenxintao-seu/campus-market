"""Day 16 真实 HTTP 冒烟：真实模型 -> 待确认提案 -> JWT 确认 -> MySQL/审计 -> 清理。

无第三方 MySQL Python 驱动时使用系统 mysql.exe 子进程。只打印 HTTP 状态、
业务结果和测试数据证据；不打印 JWT、密码或数据库连接串。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
import redis

from app import config as agent_config

SERVICE_DIR = Path(__file__).resolve().parent
ROOT = SERVICE_DIR.parent
LOCAL = ROOT / "backend" / "src" / "main" / "resources" / "application-local.properties"
MYSQL = os.getenv("DAY16_MYSQL_EXE", r"D:\MySQL\MySQL Server 8.0\bin\mysql.exe")
AGENT = os.getenv("DAY16_AGENT_URL", "http://127.0.0.1:8000")
BACKEND = os.getenv("DAY16_BACKEND_URL", "http://127.0.0.1:8080")


def load_properties(path: Path) -> dict[str, str]:
    props: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        props[key.strip()] = value.strip()
    return props


def mysql_parts() -> tuple[str, str, str, str, str]:
    props = load_properties(LOCAL)
    match = re.match(r"jdbc:mysql://([^/:?]+)(?::(\d+))?/([^?]+)", props["spring.datasource.url"])
    if not match:
        raise RuntimeError("无法解析本地 JDBC 地址")
    return props["spring.datasource.username"], props["spring.datasource.password"], match[1], match[2] or "3306", match[3]


DB_USER, DB_PASS, DB_HOST, DB_PORT, DB_NAME = mysql_parts()


def db_rows(sql: str) -> list[list[str]]:
    env = os.environ.copy()
    env["MYSQL_PWD"] = DB_PASS
    completed = subprocess.run(
        [MYSQL, "--protocol=TCP", f"--host={DB_HOST}", f"--port={DB_PORT}", f"--user={DB_USER}",
         f"--database={DB_NAME}", "--default-character-set=utf8mb4", "--batch", "--raw",
         "--skip-column-names", "--execute=" + sql],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if completed.returncode != 0:
        raise RuntimeError("mysql query failed: " + completed.stderr.strip()[:300])
    text = completed.stdout.rstrip("\r\n")
    if not text:
        return []
    return [line.split("\t") for line in text.splitlines()]


def db_scalar(sql: str) -> str:
    rows = db_rows(sql)
    return rows[0][0] if rows else ""


def sql_literal(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        events.append((name, json.loads("\n".join(data_lines))))
    return events



def report_status(response: httpx.Response, name: str) -> None:
    print(f"[HTTP {response.status_code}] {name}")


class Cleanup:
    def __init__(self) -> None:
        self.user_ids: list[int] = []
        self.item_ids: list[int] = []
        self.conversation_id: str | None = None
        self.buyer_headers: dict[str, str] = {}
        self.usernames: list[str] = []


def main() -> int:
    suffix = secrets.token_hex(4)
    password = "D16Live!" + secrets.token_hex(8)
    buyer_name = "d16live_b_" + suffix
    seller_name = "d16live_s_" + suffix
    cleanup = Cleanup()
    cleanup.usernames = [buyer_name, seller_name]
    rds = redis.Redis(
        host=agent_config.REDIS_HOST, port=agent_config.REDIS_PORT, db=agent_config.REDIS_DB,
        password=agent_config.REDIS_PASSWORD or None, decode_responses=True,
    )

    with httpx.Client(timeout=180.0, trust_env=False) as client:
        try:
            def backend(method: str, path: str, *, token: str | None = None, **kwargs) -> httpx.Response:
                headers = dict(kwargs.pop("headers", {}))
                if token:
                    headers["Authorization"] = "Bearer " + token
                return client.request(method, BACKEND + path, headers=headers, **kwargs)

            def register_and_login(username: str, nickname: str) -> tuple[int, str]:
                r = backend("POST", "/api/auth/register", json={
                    "username": username, "password": password, "nickname": nickname})
                report_status(r, "POST /api/auth/register")
                assert r.status_code == 201, r.text[:300]
                r = backend("POST", "/api/auth/login", json={"username": username, "password": password})
                report_status(r, "POST /api/auth/login")
                assert r.status_code == 200, r.text[:300]
                data = r.json()["data"]
                return int(data["user"]["id"]), data["token"]

            buyer_id, buyer_token = register_and_login(buyer_name, "Day16 实时买家")
            cleanup.user_ids.append(buyer_id)
            seller_id, seller_token = register_and_login(seller_name, "Day16 实时卖家")
            cleanup.user_ids.append(seller_id)
            cleanup.buyer_headers = {"Authorization": "Bearer " + buyer_token}

            r = backend("POST", "/api/items", token=seller_token, json={
                "categoryId": 1, "title": "Day16 实时验收 " + suffix,
                "description": "Day16 真实 HTTP 冒烟临时商品，结束后清理", "price": 87.65})
            report_status(r, "POST /api/items")
            assert r.status_code == 201, r.text[:300]
            item_id = int(r.json()["data"]["id"])
            cleanup.item_ids.append(item_id)

            r = client.post(AGENT + "/api/agent/conversations", headers=cleanup.buyer_headers,
                            json={"title": "Day16 实时验收"})
            report_status(r, "POST /api/agent/conversations")
            assert r.status_code == 201, r.text[:300]
            cid = r.json()["conversation_id"]
            cleanup.conversation_id = cid

            chat_request = "live-req-" + suffix
            chat_body = {
                "conversation_id": cid,
                "message": f"我要预约商品 ID {item_id}。请调用 propose_reservation 给我生成待确认提案，我会自己点击确认。",
                "item_id": item_id,
                "request_id": chat_request,
            }
            print("[...] 真实模型处理中，等待 SSE …")
            r = client.post(AGENT + "/api/agent/chat/stream", headers=cleanup.buyer_headers, json=chat_body)
            report_status(r, "POST /api/agent/chat/stream (真实模型)")
            assert r.status_code == 200, r.text[:300]
            events = parse_sse(r.text)
            errors = [data for name, data in events if name == "error"]
            assert not errors, errors[:1]
            done = next(data for name, data in reversed(events) if name == "done")
            proposals = done.get("proposals") or []
            if not proposals:
                print("模型本轮未创建提案；再用一条明确指令重试一次。")
                r = client.post(AGENT + "/api/agent/chat/stream", headers=cleanup.buyer_headers, json={
                    "conversation_id": cid,
                    "message": f"请现在只调用 propose_reservation(item_id={item_id}) 创建待确认提案，然后提醒我在确认卡确认。",
                    "item_id": item_id, "request_id": chat_request + "-2"})
                report_status(r, "POST /api/agent/chat/stream (明确调用工具重试)")
                assert r.status_code == 200, r.text[:300]
                events = parse_sse(r.text)
                errors = [data for name, data in events if name == "error"]
                assert not errors, errors[:1]
                done = next(data for name, data in reversed(events) if name == "done")
                proposals = done.get("proposals") or []
            assert proposals, {"answer": done.get("answer"), "tools": [e.get("tool") for e in done.get("tool_trace", [])]}
            proposal = proposals[0]
            action_id = proposal["actionId"]
            assert proposal["status"] == "pending" and proposal["action"] == "create_reservation"
            assert int(proposal["target"]["itemId"]) == item_id
            assert proposal["target"]["status"] == 1 and proposal["target"]["title"].startswith("Day16 实时验收")
            print("[OK] 提案生成，action_id=" + action_id + " status=pending target=#" + str(item_id))
            print("[OK] 提案 response 无 token=" + str(buyer_token not in r.text))

            # 最关键的未确认证据：还没订单、商品仍在售、提案尚未设置订单或 resolution_request_id。
            assert db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={item_id}") == "0"
            assert db_scalar(f"SELECT status FROM item WHERE id={item_id}") == "1"
            assert db_scalar(f"SELECT status FROM reservation_proposal WHERE action_id={sql_literal(action_id)}") == "PENDING"
            print("[DB] 确认前 trade_order=0, item.status=1(在售), proposal.status=PENDING")

            r = client.post(BACKEND + f"/api/reservation-proposals/{action_id}/confirm", json={"requestId": "noauth-" + suffix})
            report_status(r, "POST /confirm 无 JWT")
            assert r.status_code == 401 and r.json()["code"] == 40100

            r = backend("POST", f"/api/reservation-proposals/{action_id}/confirm", token=seller_token,
                        json={"requestId": "wrong-owner-" + suffix})
            report_status(r, "POST /confirm 别的用户 JWT")
            assert r.status_code == 404 and r.json()["code"] == 40401
            assert db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={item_id}") == "0"
            print("[DB] 无 JWT/别人 JWT 被拒绝后 trade_order 仍为 0")

            confirm_request = "live-confirm-" + suffix
            r = backend("POST", f"/api/reservation-proposals/{action_id}/confirm", token=buyer_token,
                        json={"requestId": confirm_request})
            report_status(r, "POST /confirm（JWT 所有人，显式确认）")
            assert r.status_code == 200 and r.json()["code"] == 0, r.text[:300]
            data = r.json()["data"]
            assert data["status"] == "confirmed" and data["orderId"] and data["orderStatus"] == 0
            order_id = int(data["orderId"])
            print(f"[OK] 确认成功 order_id={order_id} orderStatus=0 商品状态已预约")

            order = db_rows(f"SELECT id,buyer_id,seller_id,item_id,CAST(price AS CHAR),status FROM trade_order WHERE id={order_id}")[0]
            assert order == [str(order_id), str(buyer_id), str(seller_id), str(item_id), "87.65", "0"], order
            assert db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={item_id}") == "1"
            assert db_scalar(f"SELECT status FROM item WHERE id={item_id}") == "4"
            assert db_scalar(f"SELECT CONCAT(status,'|',order_id,'|',resolution_request_id) FROM reservation_proposal WHERE action_id={sql_literal(action_id)}") == f"CONFIRMED|{order_id}|{confirm_request}"
            print(f"[DB] trade_order={order_id} buyer_id={buyer_id} seller_id={seller_id} item_id={item_id} price=87.65 status=0；item.status=4；proposal=CONFIRMED")

            r = backend("POST", f"/api/reservation-proposals/{action_id}/confirm", token=buyer_token,
                        json={"requestId": confirm_request})
            report_status(r, "POST /confirm 同一 request_id 重放")
            assert r.status_code == 200 and int(r.json()["data"]["orderId"]) == order_id
            assert db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={item_id}") == "1"
            print("[DB] 重放后 trade_order 仍为 1")

            r = backend("POST", f"/api/reservation-proposals/{action_id}/confirm", token=buyer_token,
                        json={"requestId": "live-confirm-second-" + suffix})
            report_status(r, "POST /confirm 新 request_id 再次确认")
            assert r.status_code == 409 and r.json()["code"] == 40912
            assert db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={item_id}") == "1"
            print("[DB] 二次确认被 40912 拒绝，trade_order 仍为 1")

            audit = db_rows(
                "SELECT actor_user_id,DATE_FORMAT(occurred_at,'%Y-%m-%dT%H:%i:%s.%f'),action_type,target_item_id,result,request_id,COALESCE(CAST(order_id AS CHAR),'NULL') "
                f"FROM reservation_action_audit WHERE action_id={sql_literal(action_id)} ORDER BY id")
            results = [row[4] for row in audit]
            for expected in ("proposal_created", "confirm_rejected_not_owner", "confirmed", "confirm_replayed", "confirm_rejected_already_confirmed"):
                assert expected in results, (expected, results)
            confirmed_row = next(row for row in audit if row[4] == "confirmed")
            assert confirmed_row[:4] == [str(buyer_id), confirmed_row[1], "CONFIRM_PROPOSAL", str(item_id)]
            assert confirmed_row[5] == confirm_request and confirmed_row[6] == str(order_id)
            assert buyer_token not in "\n".join("\t".join(row) for row in audit)
            print(f"[AUDIT] {len(audit)} 行（who/when/action/target/result/request_id/order_id）：")
            for row in audit:
                print("  " + " | ".join(row[:6]) + " | order=" + row[6])

            # 当前已不再生成新的订单；checkpoint 和日志也不应含 JWT。
            logs = [p for p in Path(os.environ.get("TEMP", ".")).glob("campus-day16-*.log")]
            assert all(buyer_token not in p.read_text(encoding="utf-8", errors="ignore") for p in logs)
            print("[OK] 本次读取的 temp 日志中未出现 JWT")

            return 0
        except Exception as exc:
            print("LIVE SMOKE FAILED: " + type(exc).__name__ + ": " + str(exc)[:1200], file=sys.stderr)
            return 1
        finally:
            # 清理仅使用本轮响应返回的 id；不按用户名模式删别人数据。
            if cleanup.conversation_id:
                resp = client.delete(AGENT + f"/api/agent/conversations/{cleanup.conversation_id}",
                                     headers=cleanup.buyer_headers)
                print(f"[CLEANUP HTTP {resp.status_code}] 删除临时会话")
            if cleanup.user_ids:
                ids = ",".join(str(i) for i in cleanup.user_ids)
                for statement in (
                    f"DELETE FROM reservation_action_audit WHERE actor_user_id IN ({ids})",
                    f"DELETE FROM reservation_proposal WHERE user_id IN ({ids})",
                    *(f"DELETE FROM trade_order WHERE item_id={i}" for i in cleanup.item_ids),
                    *(f"DELETE FROM item WHERE id={i}" for i in cleanup.item_ids),
                    f"DELETE FROM user WHERE id IN ({ids})",
                ):
                    db_rows(statement)
            if rds is not None:
                for user_id in cleanup.user_ids:
                    for key in rds.scan_iter(match=f"campus:idempotency:agent:chat:user:{user_id}:*"):
                        rds.delete(key)
                    rds.delete(f"campus:ratelimit:agent:chat:user:{user_id}")
                for username in cleanup.usernames:
                    digest = hashlib.sha256(username.strip().lower().encode("utf-8")).hexdigest()
                    rds.delete("campus:ratelimit:login:username:" + digest)
                rds.close()
            if cleanup.user_ids:
                ids = ",".join(str(i) for i in cleanup.user_ids)
                left = [db_scalar(f"SELECT COUNT(*) FROM reservation_proposal WHERE user_id IN ({ids})"),
                        db_scalar(f"SELECT COUNT(*) FROM reservation_action_audit WHERE actor_user_id IN ({ids})"),
                        db_scalar(f"SELECT COUNT(*) FROM user WHERE id IN ({ids})")]
                left += [db_scalar(f"SELECT COUNT(*) FROM trade_order WHERE item_id={i}") for i in cleanup.item_ids]
                left += [db_scalar(f"SELECT COUNT(*) FROM item WHERE id={i}") for i in cleanup.item_ids]
                print("[CLEANUP DB remaining] " + ",".join(left))
                assert all(value == "0" for value in left), left
                print("[CLEANUP OK] 临时用户/商品/订单/提案/审计和 Redis Key 已清理")


if __name__ == "__main__":
    raise SystemExit(main())
