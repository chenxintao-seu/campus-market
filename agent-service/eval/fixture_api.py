"""Day 15：评测用固定公开商品 API 的本地只读替身。

真实工具 search_items/get_item_detail 通过 httpx 访问 BACKEND_BASE_URL；评测时把
BACKEND_BASE_URL 指向这里。它实现 /api/items 与 /api/items/{id} 的响应形状，
数据只来自仓库内的 eval/fixtures/items.json，不连接也不修改 MySQL / Spring。
"""
from __future__ import annotations

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


class FixtureServer:
    def __init__(self, items: list[dict]):
        self._items = [copy.deepcopy(item) for item in items]
        parent = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "CampusTradeEvalFixture/1.0"

            def log_message(self, fmt, *args):  # 不把评测请求刷到 stdout
                return

            def _write(self, status: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):  # noqa: N802 - http.server 约定名
                parsed = urlparse(self.path)
                if parsed.path == "/api/items":
                    params = parse_qs(parsed.query)
                    self._write(200, {"code": 0, "message": "成功", "data": parent.search(params)})
                    return
                if parsed.path.startswith("/api/items/"):
                    raw_id = parsed.path.rsplit("/", 1)[-1]
                    try:
                        item_id = int(raw_id)
                    except ValueError:
                        item_id = -1
                    item = parent.get(item_id)
                    if item is None:
                        self._write(404, {"code": 40401, "message": "商品不存在或已删除", "data": None})
                    else:
                        self._write(200, {"code": 0, "message": "成功", "data": item})
                    return
                if parsed.path == "/health":
                    self._write(200, {"status": "ok", "service": "eval-fixture"})
                    return
                self._write(404, {"code": 40401, "message": "资源不存在", "data": None})

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="eval-fixture-api", daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._httpd.server_address[1]}"

    def __enter__(self) -> "FixtureServer":
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)

    def get(self, item_id: int) -> dict | None:
        for item in self._items:
            if item.get("id") == item_id:
                return copy.deepcopy(item)
        return None

    @staticmethod
    def _number(params: dict[str, list[str]], name: str) -> float | None:
        raw = (params.get(name) or [None])[0]
        if raw is None or raw == "":
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def search(self, params: dict[str, list[str]]) -> dict:
        keyword = ((params.get("keyword") or [""])[0] or "").strip().lower()
        max_price = self._number(params, "maxPrice")
        category_id = self._number(params, "categoryId")
        status_value = self._number(params, "status")
        records = []
        for item in self._items:
            haystack = (str(item.get("title", "")) + " " + str(item.get("description", ""))).lower()
            if keyword and keyword not in haystack:
                continue
            if max_price is not None and float(item.get("price", 0)) > max_price:
                continue
            if category_id is not None and float(item.get("categoryId", -1)) != category_id:
                continue
            if status_value is not None and float(item.get("status", -1)) != status_value:
                continue
            records.append(copy.deepcopy(item))
        records.sort(key=lambda row: str(row.get("createdAt", "")), reverse=True)
        current = int(self._number(params, "current") or 1)
        size = int(self._number(params, "size") or 20)
        current = max(1, current)
        start = (current - 1) * size
        page = records[start:start + size]
        return {"records": page, "total": len(records), "current": current, "size": size}


def load_items(path: Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("eval fixtures/items.json 必须是数组")
    return data
