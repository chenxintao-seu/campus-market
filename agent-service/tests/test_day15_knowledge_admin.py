"""Day 15：管理端知识库的鉴权、暂存、重建、失败回滚（不调真实模型）。"""
from __future__ import annotations

import hashlib
import math
import os
import sqlite3
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, knowledge, knowledge_admin, main as main_module, session_store
from tests.test_day14_stream import make_headers

TOKEN = "day15-unit-internal-token"
TOKEN_HEADERS = {"X-Agent-Internal-Token": TOKEN}

NEW_DOC = '''---
doc_id: "kb-day15-whale"
title: "蓝鲸测试规则"
source: "CampusTrade Day15 测试夹具（非官方）"
category: "测试"
updated_at: "2026-12-30"
demo_only: true
---

# 蓝鲸测试规则

## 蓝鲸测试时限
- 蓝鲸测试必须在 30 分钟内完成。
'''


class FakeEmbeddingModel:
    def __init__(self):
        self.fail_embedding = False
        self.calls = 0

    @staticmethod
    def _vector(text: str):
        vector = np.zeros(knowledge.EMBEDDING_DIM, dtype=np.float32)
        vector[0] = 1.0
        for index, term in enumerate(("蓝鲸", "预约", "见面", "禁售", "退款", "验货"), start=1):
            if term in str(text):
                vector[index] = 5.0
        norm = math.sqrt(float(np.dot(vector, vector))) or 1.0
        return vector / norm

    def embed(self, texts, batch_size=16):
        self.calls += 1
        if self.fail_embedding:
            raise RuntimeError("模拟 embedding 故障")
        for text in texts:
            yield self._vector(text)

    def query_embed(self, query):
        yield self._vector(query)


def _tree_hash(path: Path) -> str:
    digest = hashlib.sha256()
    for file in sorted(path.rglob("*")):
        if file.is_file():
            digest.update(str(file.relative_to(path)).encode("utf-8"))
            digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def _prepare(tmp_path, monkeypatch):
    model = FakeEmbeddingModel()
    monkeypatch.setattr(config, "AGENT_DB_PATH", tmp_path / "agent.sqlite3")
    monkeypatch.setattr(config, "KNOWLEDGE_ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(knowledge, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(knowledge_admin, "ADMIN_DATA_DIR", tmp_path / "knowledge_admin")
    monkeypatch.setattr(knowledge, "get_embedding_model", lambda: model)
    session_store.init_db()
    knowledge_admin.init_db()
    chunks = knowledge.build_chunks()
    knowledge.create_index_at(chunks, [model._vector(c.embedding_text()) for c in chunks], knowledge.CHROMA_DIR)
    return model, chunks


def _wait_task(client: TestClient, task_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        response = client.get(f"/internal/admin/knowledge/rebuilds/{task_id}", headers=TOKEN_HEADERS)
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in ("done", "failed"):
            return last
        time.sleep(0.05)
    raise AssertionError(f"知识库任务超时：{last}")


def _create_new_doc(client: TestClient) -> dict:
    response = client.post(
        "/internal/admin/knowledge/documents",
        headers=TOKEN_HEADERS,
        json={"filename": "13-day15-whale.md", "content": NEW_DOC},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_internal_knowledge_requires_service_token_and_shows_staging(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    with TestClient(main_module.app) as client:
        assert client.get("/internal/admin/knowledge/documents").status_code == 403
        assert client.get(
            "/internal/admin/knowledge/documents", headers=make_headers(123456)
        ).status_code == 403
        assert client.get(
            "/internal/admin/knowledge/documents", headers={"X-Agent-Internal-Token": "wrong"}
        ).status_code == 403
        state = client.get("/internal/admin/knowledge/documents", headers=TOKEN_HEADERS)
        assert state.status_code == 200
        body = state.json()
        assert body["doc_count"] == 12 and body["pending_count"] == 0
        assert body["index"]["last_task_id"] is None  # 还没通过管理端重建，原知识库仍可搜
        assert any(knowledge.search_chunks("预约取消规则", top_k=4))

        created = _create_new_doc(client)
        assert created["doc_id"] == "kb-day15-whale" and created["pending"] is True
        assert created["published_revision"] is None and created["revision"] == 1
        state = client.get("/internal/admin/knowledge/documents", headers=TOKEN_HEADERS).json()
        assert state["doc_count"] == 13 and state["pending_count"] == 1

        # 只暂存，重建前搜索不包含它。
        before_rows = knowledge.search_chunks("蓝鲸测试规则", top_k=20)
        assert all(row["metadata"]["doc_title"] != "蓝鲸测试规则" for row in before_rows)
        hit = client.get("/internal/admin/knowledge/documents/kb-day15-whale", headers=TOKEN_HEADERS)
        assert hit.status_code == 200 and hit.json()["content"] == NEW_DOC

        invalid = client.post(
            "/internal/admin/knowledge/documents",
            headers=TOKEN_HEADERS,
            json={"filename": "14-invalid.md", "content": "---\ntitle: \"没有doc_id\"\n---\n# x\n## y\nz"},
        )
        assert invalid.status_code == 422
        assert "doc_id" in invalid.json()["detail"]
        bad_name = client.post(
            "/internal/admin/knowledge/documents",
            headers=TOKEN_HEADERS,
            json={"filename": "../bad.md", "content": NEW_DOC.replace("kb-day15-whale", "kb-other")},
        )
        assert bad_name.status_code == 422
        too_big = client.post(
            "/internal/admin/knowledge/documents",
            headers=TOKEN_HEADERS,
            json={"filename": "14-big.md", "content": NEW_DOC.replace("# 蓝鲸", "x" * (knowledge_admin.MAX_DOCUMENT_BYTES + 1))},
        )
        assert too_big.status_code == 413
        duplicate = client.post(
            "/internal/admin/knowledge/documents",
            headers=TOKEN_HEADERS,
            json={"filename": "14-other.md", "content": NEW_DOC},
        )
        assert duplicate.status_code == 409

        edit = client.get("/internal/admin/knowledge/documents/kb-01", headers=TOKEN_HEADERS).json()
        assert edit["content"].startswith("---")
        bad_edit = client.put(
            "/internal/admin/knowledge/documents/kb-01",
            headers=TOKEN_HEADERS,
            json={"content": edit["content"].replace('doc_id: "kb-01"', 'doc_id: "kb-changed"')},
        )
        assert bad_edit.status_code == 422
        assert client.put(
            "/internal/admin/knowledge/documents/kb-01",
            headers=TOKEN_HEADERS,
            json={"content": "not frontmatter"},
        ).status_code == 422


def test_rebuild_switches_only_after_validation_and_survives_failed_build(tmp_path, monkeypatch):
    model, initial_chunks = _prepare(tmp_path, monkeypatch)
    original_hash = _tree_hash(knowledge.CHROMA_DIR)
    with TestClient(main_module.app) as client:
        _create_new_doc(client)
        started = client.post("/internal/admin/knowledge/rebuilds", headers=TOKEN_HEADERS)
        assert started.status_code == 202, started.text
        task = _wait_task(client, started.json()["task_id"])
        assert task["status"] == "done", task
        assert task["progress_current"] == task["progress_total"] == task["chunk_count"]
        assert task["chunk_count"] == task["progress_total"] and task["error"] == ""
        assert task["doc_count"] == 13

        state = client.get("/internal/admin/knowledge/documents", headers=TOKEN_HEADERS).json()
        assert state["pending_count"] == 0 and state["index"]["doc_count"] == 13
        assert state["index"]["chunk_count"] == task["chunk_count"]
        assert _tree_hash(knowledge.CHROMA_DIR) != original_hash
        rows = knowledge.search_chunks("蓝鲸测试规则", top_k=8)
        assert rows and rows[0]["metadata"]["doc_title"] == "蓝鲸测试规则"
        assert rows[0]["metadata"]["section"] == "蓝鲸测试时限" and "30 分钟" in rows[0]["text"]
        assert any("预约与取消规则" == r["metadata"]["doc_title"] for r in knowledge.search_chunks("预约取消", top_k=8))

        # 修改已上线文档只进入暂存；故意让下一次 embedding 失败，旧索引逐字节不变。
        old_doc = client.get("/internal/admin/knowledge/documents/kb-day15-whale", headers=TOKEN_HEADERS).json()
        edit = client.put(
            "/internal/admin/knowledge/documents/kb-day15-whale",
            headers=TOKEN_HEADERS,
            json={"content": old_doc["content"].replace("30 分钟", "99 分钟")},
        )
        assert edit.status_code == 200 and edit.json()["pending"] is True
        assert edit.json()["revision"] == 2
        stable_hash = _tree_hash(knowledge.CHROMA_DIR)
        model.fail_embedding = True
        failed_start = client.post("/internal/admin/knowledge/rebuilds", headers=TOKEN_HEADERS)
        assert failed_start.status_code == 202
        failed = _wait_task(client, failed_start.json()["task_id"])
        assert failed["status"] == "failed"
        assert "模拟 embedding 故障" in failed["error"] and "旧索引" in failed["message"]
        assert _tree_hash(knowledge.CHROMA_DIR) == stable_hash
        assert "30 分钟" in knowledge.search_chunks("蓝鲸测试规则", top_k=8)[0]["text"]
        state = client.get("/internal/admin/knowledge/documents", headers=TOKEN_HEADERS).json()
        assert state["pending_count"] == 1 and state["index"]["last_task_id"] == task["task_id"]

        # 用同一份暂存继续修好 embedding 后重试成功，旧回答内容没被提前改掉。
        model.fail_embedding = False
        retry = client.post("/internal/admin/knowledge/rebuilds", headers=TOKEN_HEADERS)
        assert retry.status_code == 202
        retried = _wait_task(client, retry.json()["task_id"])
        assert retried["status"] == "done"
        assert "99 分钟" in knowledge.search_chunks("蓝鲸测试规则", top_k=8)[0]["text"]


def test_active_task_is_rejected_with_409(tmp_path, monkeypatch):
    _prepare(tmp_path, monkeypatch)
    with TestClient(main_module.app) as client:
        conn = sqlite3.connect(config.AGENT_DB_PATH)
        try:
            conn.execute(
                "INSERT INTO knowledge_rebuild_tasks (id, status, progress_current, progress_total, message, created_at) "
                "VALUES ('kbt_manual_active', 'pending', 0, 0, '人工占位', '2026-12-30T00:00:00.000000Z')"
            )
            conn.commit()
        finally:
            conn.close()
        try:
            conflict = client.post("/internal/admin/knowledge/rebuilds", headers=TOKEN_HEADERS)
            assert conflict.status_code == 409
            assert conflict.json()["task"]["task_id"] == "kbt_manual_active"
        finally:
            conn = sqlite3.connect(config.AGENT_DB_PATH)
            conn.execute("DELETE FROM knowledge_rebuild_tasks WHERE id = 'kbt_manual_active'")
            conn.commit()
            conn.close()


def test_swap_failure_restores_old_index_directory(tmp_path, monkeypatch):
    old = tmp_path / "chroma"
    old.mkdir()
    (old / "old.marker").write_text("旧索引", encoding="utf-8")
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "new.marker").write_text("新索引", encoding="utf-8")
    monkeypatch.setattr(knowledge, "CHROMA_DIR", old)
    monkeypatch.setattr(knowledge_admin, "ADMIN_DATA_DIR", tmp_path / "knowledge_admin")
    real_replace = os.replace

    def flaky_replace(src, dst):
        if Path(src) == candidate and Path(dst) == old:
            raise OSError("模拟切换失败")
        return real_replace(src, dst)

    monkeypatch.setattr(knowledge_admin.os, "replace", flaky_replace)
    with pytest.raises(OSError, match="模拟切换失败"):
        knowledge_admin._swap_candidate_in(candidate)

    assert (old / "old.marker").read_text(encoding="utf-8") == "旧索引"
    assert not (old / "new.marker").exists()
    assert not knowledge_admin._backup_dir().exists()
    assert (candidate / "new.marker").exists()
