"""Day 15：管理端知识库的暂存文档、进度任务和临时索引重建。

单 Uvicorn worker 内一个后台线程消费 SQLite 任务表；搜索始终读取当前 CHROMA_DIR。
重建在数据目录中的临时 Chroma 完成并校验后，才在 knowledge._search_lock 内
先备份旧索引、再切换到新索引；失败恢复备份，不会提前清空旧库。
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import config, knowledge, session_store

logger = logging.getLogger(__name__)

MAX_DOCUMENT_BYTES = 256 * 1024
MAX_DOCUMENTS = 200
FILENAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.md")
ACTIVE_STATUSES = ("pending", "validating", "embedding", "swapping")
TERMINAL_STATUSES = ("done", "failed")

ADMIN_DATA_DIR = config.SERVICE_ROOT / "data" / "knowledge_admin"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_documents (
    doc_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    published_revision INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_rebuild_tasks (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN (
        'pending', 'validating', 'embedding', 'swapping', 'done', 'failed'
    )),
    progress_current INTEGER NOT NULL DEFAULT 0 CHECK (progress_current >= 0),
    progress_total INTEGER NOT NULL DEFAULT 0 CHECK (progress_total >= 0),
    message TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    doc_count INTEGER,
    chunk_count INTEGER,
    snapshot_manifest TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_one_active_task
    ON knowledge_rebuild_tasks((1))
    WHERE status IN ('pending', 'validating', 'embedding', 'swapping');

CREATE TABLE IF NOT EXISTS knowledge_index_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    last_task_id TEXT NOT NULL,
    built_at TEXT NOT NULL,
    doc_count INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL
);
"""


class KnowledgeAdminError(Exception):
    """可直接给管理员看的中文业务错误（不含内部路径或凭据）。"""

    def __init__(self, detail: str, status_code: int = 422):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class RebuildConflict(KnowledgeAdminError):
    def __init__(self, task: dict | None):
        super().__init__("已有知识库重建任务正在进行，请等待完成或失败。", 409)
        self.task = task


@dataclass(frozen=True, slots=True)
class ValidDocument:
    filename: str
    content: str
    meta: dict


def _utc_now() -> str:
    return session_store._utc_now()


def _normalize_newlines(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n")


def validate_document_content(filename: str, content: str) -> ValidDocument:
    """上传/编辑/构建共用：格式、字段、大小都在服务端检查。"""
    if not isinstance(filename, str) or not FILENAME_RE.fullmatch(filename):
        raise KnowledgeAdminError(
            "文件名必须是以 .md 结尾的安全文件名，只能包含英文字母、数字、点、下划线和连字符，最长 100 字符。"
        )
    if not isinstance(content, str):
        raise KnowledgeAdminError("文档内容必须是 Markdown 文本。")
    normalized = _normalize_newlines(content.lstrip("\ufeff"))
    if not normalized.strip():
        raise KnowledgeAdminError("文档内容不能为空。")
    if len(normalized.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise KnowledgeAdminError("单篇 Markdown 不能超过 256 KiB。", 413)
    if len(normalized) > MAX_DOCUMENT_BYTES:
        raise KnowledgeAdminError("单篇 Markdown 不能超过 256 KiB。", 413)
    try:
        meta, body = knowledge.parse_document_content(normalized, filename)
        knowledge._split_sections(body)
    except ValueError as exc:
        raise KnowledgeAdminError(f"Markdown 不符合约定：{exc}") from None
    if len(str(meta.get("doc_id", ""))) > 100:
        raise KnowledgeAdminError("frontmatter 的 doc_id 不能超过 100 字符。")
    if len(str(meta.get("title", ""))) > 200:
        raise KnowledgeAdminError("frontmatter 的 title 不能超过 200 字符。")
    return ValidDocument(filename=filename, content=normalized, meta=meta)


def init_db() -> None:
    """创建知识库管理表；首次把仓库的 knowledge/*.md 作为已发布工作副本导入。"""
    ADMIN_DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = session_store._connect()
    try:
        conn.executescript(_SCHEMA)
        count = conn.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0]
        if count == 0:
            docs = []
            for path in sorted(knowledge.KNOWLEDGE_DIR.glob("*.md")):
                content = path.read_text(encoding="utf-8")
                valid = validate_document_content(path.name, content)
                docs.append(valid)
            if not docs:
                raise RuntimeError("knowledge 目录没有可导入的 Markdown 文档")
            now = _utc_now()
            with conn:
                for doc in docs:
                    conn.execute(
                        "INSERT INTO knowledge_documents "
                        "(doc_id, filename, content, revision, published_revision, created_at, updated_at) "
                        "VALUES (?, ?, ?, 1, 1, ?, ?)",
                        (doc.meta["doc_id"], doc.filename, doc.content, now, now),
                    )
    finally:
        conn.close()


def _check_document_limit(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0]
    if count >= MAX_DOCUMENTS:
        raise KnowledgeAdminError(f"知识库最多允许 {MAX_DOCUMENTS} 篇文档。", 409)


def _meta_for_row(row: sqlite3.Row) -> dict:
    try:
        meta, _body = knowledge.parse_document_content(row["content"], row["filename"])
        return meta
    except Exception:
        return {"doc_id": row["doc_id"], "title": row["doc_id"], "category": "", "source": "", "updated_at": ""}


def _document_view(row: sqlite3.Row, *, include_content: bool = False) -> dict:
    meta = _meta_for_row(row)
    view = {
        "doc_id": row["doc_id"],
        "filename": row["filename"],
        "title": meta.get("title", ""),
        "category": meta.get("category", ""),
        "source": meta.get("source", ""),
        "document_updated_at": meta.get("updated_at", ""),
        "revision": int(row["revision"]),
        "published_revision": row["published_revision"],
        "pending": row["published_revision"] != row["revision"],
        "saved_at": row["updated_at"],
        "size_bytes": len(row["content"].encode("utf-8")),
    }
    if include_content:
        view["content"] = row["content"]
    return view


def list_documents() -> list[dict]:
    conn = session_store._connect()
    try:
        rows = conn.execute("SELECT * FROM knowledge_documents ORDER BY filename ASC, doc_id ASC").fetchall()
        return [_document_view(row) for row in rows]
    finally:
        conn.close()


def get_document(doc_id: str) -> dict:
    conn = session_store._connect()
    try:
        row = conn.execute("SELECT * FROM knowledge_documents WHERE doc_id = ?", (doc_id,)).fetchone()
        if row is None:
            raise KnowledgeAdminError("知识库文档不存在。", 404)
        return _document_view(row, include_content=True)
    finally:
        conn.close()


def create_document(filename: str, content: str) -> dict:
    valid = validate_document_content(filename, content)
    conn = session_store._connect()
    try:
        with conn:
            _check_document_limit(conn)
            existing_doc = conn.execute(
                "SELECT doc_id FROM knowledge_documents WHERE doc_id = ?", (valid.meta["doc_id"],)
            ).fetchone()
            if existing_doc is not None:
                raise KnowledgeAdminError("已经存在相同 doc_id 的文档，请使用另一个 doc_id。", 409)
            existing_file = conn.execute(
                "SELECT doc_id FROM knowledge_documents WHERE filename = ?", (valid.filename,)
            ).fetchone()
            if existing_file is not None:
                raise KnowledgeAdminError("已经存在同名文件，请更换文件名。", 409)
            now = _utc_now()
            conn.execute(
                "INSERT INTO knowledge_documents "
                "(doc_id, filename, content, revision, published_revision, created_at, updated_at) "
                "VALUES (?, ?, ?, 1, NULL, ?, ?)",
                (valid.meta["doc_id"], valid.filename, valid.content, now, now),
            )
        return get_document(valid.meta["doc_id"])
    finally:
        conn.close()


def update_document(doc_id: str, content: str) -> dict:
    conn = session_store._connect()
    try:
        existing = conn.execute("SELECT * FROM knowledge_documents WHERE doc_id = ?", (doc_id,)).fetchone()
        if existing is None:
            raise KnowledgeAdminError("知识库文档不存在。", 404)
        valid = validate_document_content(existing["filename"], content)
        if valid.meta["doc_id"] != doc_id:
            raise KnowledgeAdminError("编辑文档时不能修改 frontmatter 的 doc_id；如需新文档请新建。")
        with conn:
            conn.execute(
                "UPDATE knowledge_documents SET content = ?, revision = revision + 1, updated_at = ? "
                "WHERE doc_id = ?",
                (valid.content, _utc_now(), doc_id),
            )
        return get_document(doc_id)
    finally:
        conn.close()


def _task_view(row: sqlite3.Row) -> dict:
    return {
        "task_id": row["id"],
        "status": row["status"],
        "progress_current": int(row["progress_current"]),
        "progress_total": int(row["progress_total"]),
        "message": row["message"],
        "error": row["error"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "doc_count": row["doc_count"],
        "chunk_count": row["chunk_count"],
    }


def _get_task_row(conn: sqlite3.Connection, task_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM knowledge_rebuild_tasks WHERE id = ?", (task_id,)).fetchone()


def get_task(task_id: str) -> dict | None:
    conn = session_store._connect()
    try:
        row = _get_task_row(conn, task_id)
        return _task_view(row) if row is not None else None
    finally:
        conn.close()


def latest_task() -> dict | None:
    conn = session_store._connect()
    try:
        row = conn.execute(
            "SELECT * FROM knowledge_rebuild_tasks ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        return _task_view(row) if row is not None else None
    finally:
        conn.close()


def list_state() -> dict:
    conn = session_store._connect()
    try:
        docs = conn.execute("SELECT * FROM knowledge_documents ORDER BY filename ASC").fetchall()
        task = conn.execute(
            "SELECT * FROM knowledge_rebuild_tasks ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        state = conn.execute("SELECT * FROM knowledge_index_state WHERE singleton = 1").fetchone()
        active = conn.execute(
            "SELECT id FROM knowledge_rebuild_tasks WHERE status IN ('pending','validating','embedding','swapping') LIMIT 1"
        ).fetchone()
        pending_count = sum(1 for row in docs if row["published_revision"] != row["revision"])
        return {
            "documents": [_document_view(row) for row in docs],
            "doc_count": len(docs),
            "pending_count": pending_count,
            "active_task_id": active["id"] if active is not None else None,
            "latest_task": _task_view(task) if task is not None else None,
            "index": {
                "last_task_id": state["last_task_id"] if state is not None else None,
                "built_at": state["built_at"] if state is not None else None,
                "doc_count": state["doc_count"] if state is not None else None,
                "chunk_count": state["chunk_count"] if state is not None else None,
            },
        }
    finally:
        conn.close()


# ----- one worker thread + SQLite tasks -----

_WORKER_LOCK = threading.Lock()
_WORKER_THREAD: threading.Thread | None = None
_STOP_EVENT = threading.Event()
_WORK_QUEUE: "queue.Queue[str | None]" = queue.Queue()


def _update_task(task_id: str, **fields: Any) -> None:
    allowed = {
        "status", "progress_current", "progress_total", "message", "error",
        "started_at", "finished_at", "doc_count", "chunk_count", "snapshot_manifest",
    }
    keys = [key for key in fields if key in allowed]
    if not keys:
        return
    conn = session_store._connect()
    try:
        with conn:
            placeholders = ", ".join(f"{key} = ?" for key in keys)
            conn.execute(
                f"UPDATE knowledge_rebuild_tasks SET {placeholders} WHERE id = ?",
                (*[fields[key] for key in keys], task_id),
            )
    finally:
        conn.close()


def _fail_task(task_id: str, exc: BaseException | str) -> None:
    if isinstance(exc, BaseException):
        detail = f"{type(exc).__name__}: {exc}"
        logger.exception("知识库重建任务失败：%s", task_id, exc_info=exc)
    else:
        detail = str(exc)
    _update_task(
        task_id,
        status="failed",
        message="重建失败，旧索引仍在使用。",
        error=detail[:2000],
        finished_at=_utc_now(),
    )


def enqueue_rebuild() -> dict:
    """排队重建。同一条 SQLite partial unique index 保证至多一个活动任务。"""
    task_id = "kbt_" + uuid.uuid4().hex
    now = _utc_now()
    conn = session_store._connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM knowledge_rebuild_tasks "
            "WHERE status IN ('pending','validating','embedding','swapping') LIMIT 1"
        ).fetchone()
        if existing is not None:
            conn.rollback()
            raise RebuildConflict(_task_view(existing))
        doc_count = conn.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0]
        if doc_count == 0:
            conn.rollback()
            raise KnowledgeAdminError("知识库没有文档，不能重建。", 422)
        conn.execute(
            "INSERT INTO knowledge_rebuild_tasks "
            "(id, status, progress_current, progress_total, message, created_at, doc_count) "
            "VALUES (?, 'pending', 0, 0, '已排队，等待后台线程…', ?, ?)",
            (task_id, now, doc_count),
        )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    _WORK_QUEUE.put(task_id)
    return get_task(task_id) or {}


def _embed_with_progress(chunks: list[knowledge.Chunk], task_id: str) -> list[list[float]]:
    total = len(chunks)
    model = knowledge.get_embedding_model()
    vectors: list[list[float]] = []
    for index, vector in enumerate(
        model.embed([chunk.embedding_text() for chunk in chunks], batch_size=16), start=1
    ):
        if _STOP_EVENT.is_set():
            raise RuntimeError("服务正在关闭，重建任务已中断")
        vectors.append(vector.tolist())
        _update_task(
            task_id,
            progress_current=index,
            progress_total=total,
            message=f"正在生成向量：{index}/{total}",
        )
        if index % 16 == 0:
            logger.info("知识库重建 %s embedding %s/%s", task_id, index, total)
    if len(vectors) != total or any(len(vector) != knowledge.EMBEDDING_DIM for vector in vectors):
        raise RuntimeError("embedding 数量或维度不符合预期")
    return vectors


def _backup_dir() -> Path:
    return ADMIN_DATA_DIR / "chroma_backup"


def _build_root(task_id: str) -> Path:
    return ADMIN_DATA_DIR / "builds" / task_id


def _write_snapshot_docs(snapshot_dir: Path, rows: list[sqlite3.Row]) -> None:
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    for row in rows:
        (snapshot_dir / row["filename"]).write_text(row["content"], encoding="utf-8", newline="\n")


def _swap_candidate_in(candidate_dir: Path) -> tuple[bool, Path]:
    """必须在 knowledge._search_lock 内调用；失败立即恢复原 CHROMA_DIR。"""
    backup = _backup_dir()
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists():
        raise RuntimeError("发现上次未清理的索引备份，无法切换")
    old_moved = False
    if knowledge.CHROMA_DIR.exists():
        os.replace(knowledge.CHROMA_DIR, backup)
        old_moved = True
    try:
        os.replace(candidate_dir, knowledge.CHROMA_DIR)
    except BaseException:
        if old_moved and backup.exists() and not knowledge.CHROMA_DIR.exists():
            os.replace(backup, knowledge.CHROMA_DIR)
        raise
    return old_moved, backup


def _rollback_swap(old_moved: bool, backup: Path) -> None:
    """数据库提交失败时，把刚换上的新索引换回旧备份。"""
    if knowledge.CHROMA_DIR.exists():
        shutil.rmtree(knowledge.CHROMA_DIR, ignore_errors=True)
    if old_moved and backup.exists():
        os.replace(backup, knowledge.CHROMA_DIR)
    elif not old_moved and backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def _cleanup_build(root: Path) -> None:
    try:
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
    except OSError:
        logger.warning("清理临时知识库目录失败：%s", root)


def _run_task(task_id: str) -> None:
    now = _utc_now()
    _update_task(
        task_id, status="validating", started_at=now, message="正在校验暂存文档…",
        error="", finished_at=None,
    )
    root = _build_root(task_id)
    candidate = root / "chroma"
    try:
        conn = session_store._connect()
        try:
            rows = conn.execute(
                "SELECT doc_id, filename, content, revision FROM knowledge_documents ORDER BY doc_id"
            ).fetchall()
        finally:
            conn.close()
        if not rows:
            raise RuntimeError("没有可重建的知识库文档")
        for row in rows:
            validate_document_content(row["filename"], row["content"])
        snapshot_dir = root / "docs"
        _write_snapshot_docs(snapshot_dir, rows)
        manifest = [[row["doc_id"], int(row["revision"])] for row in rows]
        _update_task(task_id, doc_count=len(rows), snapshot_manifest=json.dumps(manifest))

        chunks = knowledge.build_chunks(snapshot_dir)
        if not chunks:
            raise RuntimeError("文档没有产生任何知识块")
        total = len(chunks)
        _update_task(
            task_id, status="embedding", progress_current=0, progress_total=total,
            chunk_count=total, message=f"正在生成向量：0/{total}",
        )
        vectors = _embed_with_progress(chunks, task_id)
        count = knowledge.create_index_at(chunks, vectors, candidate)
        if count != total:
            raise RuntimeError("临时 Chroma 的块数量不正确")
        knowledge.verify_index_at(chunks, candidate)
        _update_task(task_id, status="swapping", message="候选索引已校验，正在原子切换…")

        with knowledge._search_lock:
            old_moved, backup = _swap_candidate_in(candidate)
            try:
                conn = session_store._connect()
                try:
                    with conn:
                        for doc_id, revision in manifest:
                            conn.execute(
                                "UPDATE knowledge_documents SET published_revision = ? "
                                "WHERE doc_id = ? AND revision = ?",
                                (revision, doc_id, revision),
                            )
                        conn.execute(
                            "UPDATE knowledge_rebuild_tasks SET status = 'done', progress_current = ?, "
                            "progress_total = ?, message = ?, error = '', finished_at = ? WHERE id = ?",
                            (total, total, "重建完成，新索引已经生效。", _utc_now(), task_id),
                        )
                        conn.execute(
                            "INSERT INTO knowledge_index_state "
                            "(singleton, last_task_id, built_at, doc_count, chunk_count) "
                            "VALUES (1, ?, ?, ?, ?) ON CONFLICT(singleton) DO UPDATE SET "
                            "last_task_id = excluded.last_task_id, built_at = excluded.built_at, "
                            "doc_count = excluded.doc_count, chunk_count = excluded.chunk_count",
                            (task_id, _utc_now(), len(rows), total),
                        )
                finally:
                    conn.close()
            except BaseException:
                _rollback_swap(old_moved, backup)
                raise
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        _cleanup_build(root)
        logger.info("知识库重建完成：%s，%s 篇，%s 块", task_id, len(rows), total)
    except BaseException as exc:
        # 这里只处理出错；切换成功后的数据库提交失败已经在上面的内层回滚。
        try:
            _fail_task(task_id, exc)
        except Exception:
            logger.exception("标记知识库重建失败时再出错：%s", task_id)
        _cleanup_build(root)


def _rollback_unfinished_swap() -> None:
    """进程在 swapping 中断时，旧 backup 仍可恢复；新索引绝不冒充成功。"""
    backup = _backup_dir()
    if backup.exists():
        if knowledge.CHROMA_DIR.exists():
            shutil.rmtree(knowledge.CHROMA_DIR, ignore_errors=True)
        os.replace(backup, knowledge.CHROMA_DIR)


def recover_interrupted_tasks() -> int:
    """启动时把上次进程遗留的非终态任务标失败，并按需恢复旧索引。"""
    conn = session_store._connect()
    try:
        active = conn.execute(
            "SELECT id, status FROM knowledge_rebuild_tasks "
            "WHERE status IN ('pending','validating','embedding','swapping')"
        ).fetchall()
        if active:
            _rollback_unfinished_swap()
            with conn:
                for row in active:
                    conn.execute(
                        "UPDATE knowledge_rebuild_tasks SET status = 'failed', "
                        "message = ?, error = ?, finished_at = ? WHERE id = ?",
                        ("服务重启，重建任务已中断；旧索引保留。", "进程重启导致任务中断", _utc_now(), row["id"]),
                    )
        elif _backup_dir().exists():
            # 已完成任务崩溃在清理 backup 之前：保留已提交的新索引，只清理备份。
            shutil.rmtree(_backup_dir(), ignore_errors=True)
        return len(active)
    finally:
        conn.close()


def _worker_loop() -> None:
    while True:
        task_id = _WORK_QUEUE.get()
        if task_id is None:
            return
        try:
            row = get_task(task_id)
            if row is None or row["status"] != "pending":
                continue
            _run_task(task_id)
        except Exception:
            logger.exception("知识库后台线程处理任务异常：%s", task_id)


def start_worker() -> None:
    global _WORKER_THREAD
    with _WORKER_LOCK:
        if _WORKER_THREAD is not None and _WORKER_THREAD.is_alive():
            return
        recover_interrupted_tasks()
        _STOP_EVENT.clear()
        _WORKER_THREAD = threading.Thread(target=_worker_loop, name="knowledge-rebuild-worker", daemon=True)
        _WORKER_THREAD.start()


def stop_worker() -> None:
    global _WORKER_THREAD
    with _WORKER_LOCK:
        thread = _WORKER_THREAD
        if thread is None:
            return
        _STOP_EVENT.set()
        _WORK_QUEUE.put(None)
        thread.join(timeout=15)
        if thread.is_alive():
            logger.warning("知识库后台线程未在 15 秒内结束，进程退出时会中止它")
        else:
            _WORKER_THREAD = None
