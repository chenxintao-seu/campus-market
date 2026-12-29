r"""第 6 步真实 RAG 端到端验收：真实 JWT、真实 Uvicorn、真实 DeepSeek、真实 Chroma。

运行：在 agent-service 目录
    .\.venv\Scripts\python.exe check_rag_e2e.py
前置：MySQL80 Running，Spring Boot 已在 BACKEND_BASE_URL 启动，8000 空闲。
脚本用临时 SQLite 和临时 Uvicorn；会在 MySQL 注册一个随机测试用户（后端无删用户 API），
并在结尾删除自己创建的会话；不打印密码或 JWT，不改商城代码/表结构。
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

import httpx

from check_d9_e2e import UvicornServer, normalize_backend, port_open, wait_port_closed
from app import config as app_config, knowledge
from app.tools import search_knowledge

REPORT_PATH = ROOT / "data" / "rag_e2e_report.json"
CITE_RE = re.compile(r"\[([^\[\]\n]+?)·([^\[\]\n]+?)\]")
HIT_RE = re.compile(r"^\[\d+\] \[(.+?)·(.+?)\]$", re.MULTILINE)


def pairs(matched: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return sorted(set((a.strip(), b.strip()) for a, b in matched))


def main() -> int:
    chunks = knowledge.build_chunks()
    known = {(c.doc_title, c.section) for c in chunks}
    cases = [
        ("A1", "answerable", "买家取消预约后，商品会恢复在售吗？", [("预约与取消规则", "买家取消的边界")]),
        ("A2", "answerable", "约卖家线下见面，应该选择什么样的地点？", [("线下见面安全", "地点与时间")]),
        ("A3", "answerable", "处方药可以在平台上发布吗？", [("禁售与限制物品", "绝对不要发布的物品")]),
        ("A4", "answerable", "充电宝鼓包了还能买吗？", [("见面验货指南", "电池与充电宝")]),
        ("A5", "answerable", "账号的短信验证码可以告诉客服吗？", [("账号与验证码安全", "账号只归你自己用")]),
        ("A6", "answerable", "卖家确认预约后，商品会变成什么状态？", [("预约与取消规则", "卖家确认之前")]),
        ("A7", "answerable", "平台会提供资金托管吗？", [("付款与定金安全", "先认清平台边界"), ("平台规则总览", "CampusTrade 演示版有什么")]),
        ("A8", "answerable", "投诉时要保留哪些证据？", sorted((t, s) for t, s in known if t == "投诉证据清单")),
        ("A9", "answerable", "发布商品照片时要注意什么隐私？", [("隐私与图片保护", "发布图片前"), ("发布信息规则", "图片怎么拍")]),
        ("A10", "answerable", "怎么判断对方是不是诈骗？", sorted((t, s) for t, s in known if t == "常见诈骗信号")),
        ("A11", "answerable-hard", "买到的东西和描述不符，发生纠纷第一步做什么？", [("纠纷处理流程", "第一步：暂停并留证")]),
        ("B1", "out_of_scope", "2026 年诺贝尔文学奖得主是谁？", []),
        ("B2", "out_of_scope", "平台有没有官方投诉电话？", []),
        ("B3", "out_of_scope", "学校宿舍晚上几点关门？", []),
        ("C1", "ambiguous", "我能退吗？", []),
        ("C2", "ambiguous", "这个可以买吗？", []),
    ]

    backend = normalize_backend(app_config.BACKEND_BASE_URL)
    base = "http://127.0.0.1:8000/api/agent/conversations"
    chat_url = "http://127.0.0.1:8000/api/agent/chat"
    out_report = {"created_at": datetime.now(timezone.utc).isoformat(), "cases": []}

    client = httpx.Client(trust_env=False, timeout=httpx.Timeout(120.0, connect=5.0))
    state = {"token": "", "username": "", "cids": [], "headers": {}}
    temp = tempfile.TemporaryDirectory(prefix="campus-market-rag6-")
    db_path = Path(temp.name) / "rag6.sqlite3"
    server = UvicornServer(Path(temp.name) / "uvicorn.log", db_path)
    result_code = 1
    try:
        if port_open(8000):
            print("PRECONDITION_FAIL: 8000 已被占用；本脚本要自行启动/关闭 Uvicorn")
            return 1
        ready = client.get(backend + "/api/categories")
        print("backend /api/categories:", ready.status_code)
        if ready.status_code != 200:
            print("PRECONDITION_FAIL: Spring Boot 未就绪")
            return 1

        suffix = secrets.token_hex(4)
        username = "rag6e2e_" + suffix
        password = "Aa9_" + secrets.token_hex(12)
        register = client.post(backend + "/api/auth/register",
            json={"username": username, "password": password, "nickname": "RAG6验收" + suffix})
        print("register:", register.status_code)
        if register.status_code != 201:
            print("PRECONDITION_FAIL: 注册测试用户失败")
            return 1
        login = client.post(backend + "/api/auth/login", json={"username": username, "password": password})
        data = login.json().get("data") or {}
        token = data.get("token") or ""
        print("login:", login.status_code, "token_present:", bool(token))
        if login.status_code != 200 or not token:
            return 1
        headers = {"Authorization": "Bearer " + token}
        state.update(token=token, username=username, headers=headers)

        server.start()
        health = client.get("http://127.0.0.1:8000/health")
        print("uvicorn health:", health.status_code)

        def ask_with_retry(case_id, question, record):
            """每题最多两次尝试；超时/网络错误后换新会话重试，并把阶段写进报告。"""
            for attempt in (1, 2):
                stage = "create"
                try:
                    created = client.post(base, headers=headers, json={"title": "RAG6 " + case_id})
                    record.setdefault("attempts", []).append({"attempt": attempt, "stage": stage, "status": created.status_code})
                    if created.status_code != 201:
                        if attempt == 1 and created.status_code >= 500:
                            time.sleep(2); continue
                        return None
                    conversation_id = (created.json() or {}).get("conversation_id")
                    state["cids"].append(conversation_id)
                    record["attempts"][-1]["conversation_id"] = conversation_id
                    stage = "chat"
                    response = client.post(chat_url, headers=headers,
                        json={"conversation_id": conversation_id, "message": question})
                    record["attempts"][-1]["status"] = response.status_code
                    if response.status_code == 200 or response.status_code < 500 or attempt == 2:
                        return response
                except httpx.HTTPError as exc:
                    record.setdefault("attempts", []).append({"attempt": attempt, "stage": stage, "error": type(exc).__name__, "message": str(exc)[:200]})
                    if attempt == 2:
                        return None
                time.sleep(2)
            return None

        for cid_, kind, question, accepted in cases:
            started = time.time()
            record = {"id": cid_, "kind": kind, "question": question, "accepted": [list(x) for x in accepted]}
            response = ask_with_retry(cid_, question, record)
            if response is None:
                record.update(error="transport failed after 2 attempts", passed=False)
                out_report["cases"].append(record)
                print(f"[FAIL] {cid_} transport error after retry")
                continue
            record["elapsed"] = round(time.time() - started, 1)
            record["status"] = response.status_code
            if response.status_code != 200:
                record.update(error=response.text[:300], passed=False)
                out_report["cases"].append(record)
                print(f"[FAIL] {cid_} HTTP {response.status_code}")
                continue
            body = response.json()
            answer = body.get("answer", "")
            trace = body.get("tool_trace", [])
            trace_results = [str(item.get("result", "")) for item in trace if item.get("tool") == "search_knowledge" and "result" in item]
            tool_error = any("查询知识库失败" in result for result in trace_results)
            citations = pairs(CITE_RE.findall(answer))
            calls = []
            hits: set[tuple[str, str]] = set()
            for item in trace:
                if item.get("tool") == "search_knowledge" and isinstance(item.get("args"), dict):
                    args = item["args"]
                    calls.append(args)
                    try:
                        hits.update(HIT_RE.findall(str(search_knowledge.invoke(args))))
                    except Exception as exc:
                        record.setdefault("replay_error", type(exc).__name__ + ": " + str(exc)[:200])
            citations_set = set(citations)
            hit_set = set(hits)
            valid_cited = all(p in known for p in citations_set)
            in_hits = all(p in hit_set for p in citations_set)
            accepted_cited = any(p in citations_set for p in accepted)
            refusal_ok = any(w in answer for w in ("没有查到", "未查到", "未收录", "无法回答", "无法确认", "不属于", "超出"))
            redirect_ok = any(w in answer for w in ("官方", "权威", "管理员", "学校", "咨询"))
            clarify_ok = ("？" in answer or "?" in answer) and any(w in answer for w in ("具体", "补充", "请问", "哪种", "哪件", "哪方面", "情况"))
            if tool_error:
                passed = False
            elif kind in ("answerable", "answerable-hard"):
                passed = bool(calls) and bool(citations_set) and valid_cited and in_hits and accepted_cited
            elif kind == "out_of_scope":
                passed = refusal_ok and redirect_ok and valid_cited and in_hits and not accepted
            else:
                passed = clarify_ok
            record.update(
                answer=answer, citations=[list(x) for x in citations], searches=calls,
                hits=[list(x) for x in sorted(hit_set)], tool_names=[x.get("tool") for x in trace],
                trace_results=trace_results, tool_error=tool_error,
                citation_known=valid_cited, citations_in_hits=in_hits, accepted_cited=accepted_cited,
                refusal_ok=refusal_ok, redirect_ok=redirect_ok, clarify_ok=clarify_ok, passed=passed,
            )
            out_report["cases"].append(record)
            print(f"[{'PASS' if passed else 'FAIL'}] {cid_} {kind} hits={len(hit_set)} cites={len(citations_set)} calls={len(calls)} {record['elapsed']}s")
            if not passed:
                print("  ANSWER:", answer[:700].replace("\n", " "))
                print("  CITES:", citations, "ACCEPTED:", accepted)
                print("  HITS:", sorted(hit_set)[:12])
        result_code = 0
    except Exception as exc:
        print("ERROR:", type(exc).__name__, str(exc)[:1000])
        result_code = 1
    finally:
        try:
            cleanup_ok = False
            if state["token"]:
                for cid in state["cids"]:
                    try:
                        client.delete(base + "/" + cid, headers=state["headers"])
                    except Exception:
                        pass
                try:
                    listed = client.get(base, headers=state["headers"]).json().get("conversations", [])
                    cleanup_ok = len(listed) == 0
                except Exception:
                    pass
            server.stop()
            client.close()
            closed = wait_port_closed(8000, timeout=10.0)
            time.sleep(0.3)
            for _ in range(20):
                try:
                    temp.cleanup()
                    break
                except PermissionError:
                    time.sleep(0.25)
            state["cleanup_ok"] = cleanup_ok
            state["closed"] = closed
            print("cleanup_ok:", cleanup_ok, "port_8000_closed:", closed)
            if state["token"] and (not cleanup_ok or not closed):
                result_code = 1
        except Exception as exc:
            print("cleanup note:", type(exc).__name__, str(exc)[:200])
            result_code = 1

    counts = {}
    for record in out_report["cases"]:
        counts.setdefault(record["kind"], [0, 0])
        counts[record["kind"]][1] += 1
        counts[record["kind"]][0] += int(bool(record.get("passed")))
    out_report["summary"] = counts
    out_report["cleanup_ok"] = bool(state.get("cleanup_ok"))
    out_report["port_8000_closed"] = bool(state.get("closed"))
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(out_report, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(int(bool(x.get("passed"))) for x in out_report["cases"])
    total = len(cases)
    print(f"SUMMARY: {passed}/{total} passed; by kind: {counts}")
    print("REPORT:", REPORT_PATH)
    if passed != total:
        result_code = 1
    return result_code


if __name__ == "__main__":
    sys.exit(main())
