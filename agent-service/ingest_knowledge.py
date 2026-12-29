r"""离线建立本地 RAG 知识库：knowledge -> 切块 -> 本地 embedding -> Chroma。

在 D:\projects\campus-market\agent-service 下运行：
    .\.venv\Scripts\python.exe ingest_knowledge.py
不调用远程模型 API，也不需要 Spring Boot；重复运行会重建本地 chroma/ 集合。
"""
from __future__ import annotations

import sys

from app import knowledge


def main() -> int:
    try:
        chunks = knowledge.build_chunks()
        docs = len({c.doc_id for c in chunks})
        split_sections = sum(1 for c in chunks if c.chunk_count > 1)
        print(f"读取 {docs} 篇文档 -> {len(chunks)} 个块；属于被拆分小节的块 {split_sections} 个")
        print(f"当前最长块 {max(len(c.text) for c in chunks)} 字符")
        stats = knowledge.rebuild_index()
        print(f"Chroma 已重建：collection={knowledge.COLLECTION_NAME}，{stats}，目录={knowledge.CHROMA_DIR}")
        return 0
    except Exception as exc:
        print(f"建库失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
