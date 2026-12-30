"""本地 RAG 的离线知识索引层（第 3 步）。

流程：knowledge/*.md -> 按 H2 小节切块 -> 本地 bge 中文向量 -> Chroma 持久化。
不调用远程 API；向量模型只从 data/models/ 的本地目录加载。
"""
from __future__ import annotations

import shutil
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
import yaml
from chromadb.config import Settings
from fastembed import TextEmbedding

SERVICE_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = SERVICE_ROOT / "knowledge"
CHROMA_DIR = SERVICE_ROOT / "chroma"
EMBEDDING_MODEL_DIR = SERVICE_ROOT / "data" / "models" / "bge-small-zh-v1.5"

EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
COLLECTION_NAME = "campus_knowledge"
EMBEDDING_DIM = 512

# 对比实验结果（12 个自测问题，只看检索命中，不是最终评测）：
#   · 以整个 H2 小节为一块（52 块）：top3 命中 9/12，长小节的多个 bullet 会稀释向量；
#   · 按 bullet 打包到 160 字符、相邻块重复上一条 bullet（64 块）：top3 命中 11/12。
# 实测中文约 1 字符 ≈ 1 token，BGE 输入上限 512 token；160 字符给 bullet 边界、
# overlap 和“文档名·小节”前缀留足余量。软上限：为保留整条 bullet 可能略超。
CHUNK_TARGET_CHARS = 160
CHUNK_OVERLAP_ITEMS = 1        # 相邻块重复上一块最后 1 条 bullet
CHUNK_OVERLAP_CHARS = 50       # 仅单条 bullet 本身过长时的字符兜底重叠

# 同一轮 AI 消息可能含多个 search_knowledge 调用；LangGraph ToolNode 会并发执行。
# Chroma 1.5.9 的 PersistentClient 创建/关闭不是线程安全的：实测并发时出现
# RustBindingsAPI/KeyError。当前单 Uvicorn worker 下用锁把一次检索串行化。
_search_lock = threading.Lock()


@dataclass(frozen=True, slots=True)
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    section: str
    source: str
    category: str
    updated_at: str
    file: str
    text: str
    chunk_index: int
    chunk_count: int

    def embedding_text(self) -> str:
        # 把文档名和小节名也算进向量，减少“正文里没重复关键词”的漏召回。
        return f"{self.doc_title} · {self.section}\n{self.text}"

    def metadata(self) -> dict[str, str | int | bool]:
        return {
            "doc_id": self.doc_id,
            "doc_title": self.doc_title,
            "section": self.section,
            "source": self.source,
            "category": self.category,
            "updated_at": self.updated_at,
            "file": self.file,
            "chunk_index": self.chunk_index,
            "chunk_count": self.chunk_count,
            "demo_only": True,
        }


def parse_document_content(raw: str, label: str = "document") -> tuple[dict, str]:
    """解析一份 Markdown 文本的 frontmatter/正文；管理端上传与离线构建共用。"""
    if not raw.startswith("---\n"):
        raise ValueError(f"{label}: 缺少 YAML frontmatter")
    parts = raw.split("---", 2)
    if len(parts) != 3:
        raise ValueError(f"{label}: frontmatter 没有正确闭合")
    meta = yaml.safe_load(parts[1])
    if not isinstance(meta, dict):
        raise ValueError(f"{label}: frontmatter 不是键值对")
    for key in ("doc_id", "title", "source", "category", "updated_at"):
        if not isinstance(meta.get(key), str) or not meta[key].strip():
            raise ValueError(f"{label}: metadata {key} 必须是非空字符串")
    if meta.get("demo_only") is not True:
        raise ValueError(f"{label}: demo_only 必须为 true")
    return meta, parts[2].strip()


def _parse_document(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    return parse_document_content(raw, path.name)


def _split_sections(body: str) -> list[tuple[str, str]]:
    """按 H2（## 标题）拆小节；返回 (小节名, 小节正文)。"""
    lines = body.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("## ")]
    if not starts:
        raise ValueError("正文没有 H2 小节")
    sections: list[tuple[str, str]] = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        heading = lines[start][3:].strip()
        text = "\n".join(lines[start + 1:end]).strip()
        if not heading or not text:
            raise ValueError(f"空小节或空小节标题：{heading!r}")
        sections.append((heading, text))
    return sections


def split_long_text(
    text: str,
    max_chars: int = CHUNK_TARGET_CHARS,
    overlap_chars: int = CHUNK_OVERLAP_CHARS,
) -> list[str]:
    """单条超长 bullet 的字面兜底：按句末/换行断开，相邻块有字符重叠。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars 必须满足 0 <= overlap_chars < max_chars")
    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        hard_end = min(start + max_chars, n)
        end = hard_end
        if hard_end < n:
            window = text[start:hard_end]
            cut = 0
            for sep in ("\n", "。", "！", "？", "；"):
                pos = window.rfind(sep)
                if pos >= max_chars // 2:
                    cut = max(cut, pos + len(sep))
            if cut:
                end = start + cut
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        next_start = end - overlap_chars
        start = next_start if next_start > start else start + 1
    return chunks


def _pack_section(text: str) -> list[str]:
    """H2 小节内按 bullet 打包；超过目标字符时再开一块，并重复上一块末尾 bullet。"""
    text = text.strip()
    if len(text) <= CHUNK_TARGET_CHARS:
        return [text]
    units: list[str] = []
    for line in (line.strip() for line in text.splitlines()):
        if not line:
            continue
        # 正常文档没有这种超长单条；真遇到时先按字面切，避免超 BGE 输入上限。
        units.extend(split_long_text(line) if len(line) > CHUNK_TARGET_CHARS else [line])
    pieces: list[str] = []
    current: list[str] = []
    current_len = 0
    for unit in units:
        if current and current_len + 1 + len(unit) > CHUNK_TARGET_CHARS:
            pieces.append("\n".join(current))
            current = current[-CHUNK_OVERLAP_ITEMS:] if CHUNK_OVERLAP_ITEMS else []
            current_len = sum(len(x) for x in current) + max(0, len(current) - 1)
        current.append(unit)
        current_len += len(unit) + (1 if len(current) > 1 else 0)
    if current:
        pieces.append("\n".join(current))
    return pieces


def build_chunks(knowledge_dir: Path = KNOWLEDGE_DIR) -> list[Chunk]:
    """读文档 -> 按 H2 小节和 bullet 长度打包 -> Chunk 列表（稳定顺序）。"""
    chunks: list[Chunk] = []
    for path in sorted(Path(knowledge_dir).glob("*.md")):
        meta, body = _parse_document(path)
        for s_idx, (section, text) in enumerate(_split_sections(body), start=1):
            pieces = _pack_section(text)
            for c_idx, piece in enumerate(pieces, start=1):
                chunks.append(Chunk(
                    chunk_id=f"{meta['doc_id']}-s{s_idx:02d}-c{c_idx:02d}",
                    doc_id=meta["doc_id"],
                    doc_title=meta["title"],
                    section=section,
                    source=meta["source"],
                    category=meta["category"],
                    updated_at=meta["updated_at"],
                    file=path.name,
                    text=piece,
                    chunk_index=c_idx,
                    chunk_count=len(pieces),
                ))
    return chunks


@lru_cache(maxsize=1)
def get_embedding_model() -> TextEmbedding:
    model_file = EMBEDDING_MODEL_DIR / "model_optimized.onnx"
    if not model_file.is_file():
        raise FileNotFoundError(
            f"找不到本地 embedding 模型：{model_file}；请先按 README 准备模型，不会自动联网下载"
        )
    return TextEmbedding(
        model_name=EMBEDDING_MODEL_NAME,
        specific_model_path=str(EMBEDDING_MODEL_DIR),
        local_files_only=True,
    )


def embed_documents(texts: list[str]) -> list[list[float]]:
    model = get_embedding_model()
    return [v.tolist() for v in model.embed(list(texts), batch_size=16)]


def embed_query(query: str) -> list[float]:
    model = get_embedding_model()
    return next(iter(model.query_embed(query))).tolist()


def _client(path: Path | None = None):
    """默认打开当前 Chroma；构建校验时可显式传入临时目录。"""
    index_dir = Path(path) if path is not None else CHROMA_DIR
    return chromadb.PersistentClient(
        path=str(index_dir),
        settings=Settings(anonymized_telemetry=False),
    )


def create_index_at(chunks: list[Chunk], vectors: list[list[float]], index_dir: Path) -> int:
    """在指定空目录创建一个完整 collection；不碰当前正在服务的 CHROMA_DIR。"""
    index_dir.mkdir(parents=True, exist_ok=False)
    with _client(index_dir) as client:
        collection = client.create_collection(
            name=COLLECTION_NAME,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
            metadata={
                "description": "CampusTrade 演示知识库（非官方）",
                "embedding_model": EMBEDDING_MODEL_NAME,
                "embedding_dim": EMBEDDING_DIM,
                "chunk_target_chars": CHUNK_TARGET_CHARS,
                "chunk_overlap_items": CHUNK_OVERLAP_ITEMS,
                "chunk_long_bullet_overlap_chars": CHUNK_OVERLAP_CHARS,
            },
        )
        collection.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata() for c in chunks],
            embeddings=vectors,
        )
        return collection.count()


def verify_index_at(chunks: list[Chunk], index_dir: Path) -> int:
    """验证候选/当前索引与源块一一对应，返回 collection.count()。"""
    expected = {c.chunk_id: c for c in chunks}
    if len(expected) != len(chunks):
        raise ValueError("chunk_id 有重复")
    with _client(index_dir) as client:
        collection = client.get_collection(name=COLLECTION_NAME, embedding_function=None)
        count = collection.count()
        data = collection.get(include=["documents", "metadatas", "embeddings"])
    ids = data["ids"]
    if count != len(chunks) or len(ids) != len(chunks):
        raise ValueError(f"索引块数量不对：{count} != {len(chunks)}")
    if len(set(ids)) != len(ids) or set(ids) != set(expected):
        raise ValueError("索引 id 与源块的 id 不一一对应")
    for chunk_id, document, metadata in zip(ids, data["documents"], data["metadatas"]):
        source = expected[chunk_id]
        if document != source.text:
            raise ValueError(f"索引正文与源块不一致：{chunk_id}")
        if dict(metadata) != source.metadata():
            raise ValueError(f"索引 metadata 与源块不一致：{chunk_id}")
    embeddings = data.get("embeddings")
    if embeddings is None or len(embeddings) != len(chunks):
        raise ValueError("索引缺少 embedding")
    for vector in embeddings:
        if len(vector) != EMBEDDING_DIM:
            raise ValueError("索引 embedding 维度不对")
    return count


def rebuild_index() -> dict[str, int]:
    """完全重建 Chroma 里的知识 collection（只动本地生成目录 chroma/）。"""
    chunks = build_chunks()
    if not chunks:
        raise RuntimeError("knowledge 目录没有可用的 Markdown 文档")
    vectors = embed_documents([c.embedding_text() for c in chunks])
    if len(vectors) != len(chunks) or any(len(v) != EMBEDDING_DIM for v in vectors):
        raise RuntimeError("embedding 数量或维度不符合预期")
    # 嵌入已成功后才清空旧生成目录；如嵌入失败，旧库仍然在。
    # Chroma 的 delete_collection 会留下旧 HNSW 段目录；直接清空这个已知的
    # 生成目录（agent-service/chroma，已 gitignore）才能保证反复重建不积累垃圾。
    if CHROMA_DIR.exists():
        shutil.rmtree(CHROMA_DIR)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    with _client() as client:
        collection = client.create_collection(
            name=COLLECTION_NAME,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
            metadata={
                "description": "CampusTrade 演示知识库（非官方）",
                "embedding_model": EMBEDDING_MODEL_NAME,
                "embedding_dim": EMBEDDING_DIM,
                "chunk_target_chars": CHUNK_TARGET_CHARS,
                "chunk_overlap_items": CHUNK_OVERLAP_ITEMS,
                "chunk_long_bullet_overlap_chars": CHUNK_OVERLAP_CHARS,
            },
        )
        collection.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata() for c in chunks],
            embeddings=vectors,
        )
        count = collection.count()
    return {
        "documents": len({c.doc_id for c in chunks}),
        "chunks": count,
        "dimension": EMBEDDING_DIM,
    }


def search_chunks(query: str, top_k: int = 4) -> list[dict[str, Any]]:
    """线程安全的检索入口：同一个 Uvicorn worker 内串行执行 Chroma 查询。"""
    with _search_lock:
        return _search_chunks_unlocked(query, top_k)


def _search_chunks_unlocked(query: str, top_k: int = 4) -> list[dict[str, Any]]:
    """第 3 步的检索核心：返回 top_k 块及距离；工具文案/阈值留给第 4 步。"""
    query = (query or "").strip()
    if not query or top_k <= 0:
        return []
    if not CHROMA_DIR.is_dir():
        raise FileNotFoundError("chroma 向量库不存在，请先运行 ingest_knowledge.py")
    query_vector = embed_query(query)
    with _client() as client:
        collection = client.get_collection(name=COLLECTION_NAME, embedding_function=None)
        n_results = min(top_k, collection.count())
        if n_results == 0:
            return []
        result = collection.query(
            query_embeddings=[query_vector],
            n_results=n_results,
            include=["documents", "metadatas", "distances"],
        )
    rows: list[dict[str, Any]] = []
    for i, chunk_id in enumerate(result["ids"][0]):
        distance = float(result["distances"][0][i])
        rows.append({
            "chunk_id": chunk_id,
            "text": result["documents"][0][i],
            "metadata": result["metadatas"][0][i],
            "distance": distance,
            "similarity": 1.0 - distance,
        })
    return rows
