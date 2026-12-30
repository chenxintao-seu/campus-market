"""第 3 步自检：Chroma 持久化、chunk 元数据、切块覆盖与检索基线。"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np

from app import config, knowledge, tools as tools_module

REQUIRED_METADATA = {
    "doc_id", "doc_title", "section", "source", "updated_at",
    "category", "file", "chunk_index", "chunk_count", "demo_only",
}
BGE_MAX_INPUT_TOKENS = 512
# Day 16：Day 15 管理端可以合法发布实验文档，实际题库已从 seed 的 12 篇变为 13 篇。
# 这里比对“当前发布快照”，库外阈值引用工具真正使用的 0.42，而不是 Day10 前的 0.40 候选值。
MAX_OFF_TOPIC_SIMILARITY = tools_module._KNOWLEDGE_MIN_SIMILARITY


def _published_chunks():
    """从已发布工作副本构造期望块；没有管理端数据时退回仓库 seed。

    published_revision != revision 表示管理端有尚未重建的暂存修改；此时当前 Chroma
    本来就不应与工作副本一致，提示先完成管理端重建再运行这个旧检查。
    """
    db = sqlite3.connect(str(config.AGENT_DB_PATH))
    db.row_factory = sqlite3.Row
    try:
        try:
            rows = db.execute(
                "SELECT filename, content, revision, published_revision FROM knowledge_documents ORDER BY filename"
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
    finally:
        db.close()
    if not rows:
        return knowledge.build_chunks()
    pending = [row["filename"] for row in rows if row["published_revision"] != row["revision"]]
    if pending:
        raise RuntimeError("存在待重建的工作副本，请先完成管理端重建再运行：" + ", ".join(pending[:3]))
    with tempfile.TemporaryDirectory(prefix="campus-kb-index-check-") as tmp:
        dir_path = Path(tmp)
        for row in rows:
            (dir_path / row["filename"]).write_text(row["content"], encoding="utf-8", newline="\n")
        return knowledge.build_chunks(dir_path)

# 第 3 步只做检索 smoke；第 6 步再做完整的 8+ 题、带引用对照验收。
RETRIEVAL_CASES = [
    ("买家取消预约后，商品会恢复在售吗？", "预约与取消规则", "买家取消的边界"),
    ("约卖家见面，应该选择什么样的地点？", "线下见面安全", "地点与时间"),
    ("处方药可以在平台上卖吗？", "禁售与限制物品", "绝对不要发布的物品"),
    ("充电宝鼓包了还能买吗？", "见面验货指南", "电池与充电宝"),
    ("账号的短信验证码可以告诉客服吗？", "账号与验证码安全", "账号只归你自己用"),
    ("投诉时要保留哪些证据？", "投诉证据清单", None),
    ("发布商品照片时要注意什么隐私？", "隐私与图片保护", "发布图片前"),
    ("怎么判断对方是不是诈骗？", "常见诈骗信号", "这些信号要暂停"),
    ("卖家确认预约后商品会变成什么状态？", "预约与取消规则", "卖家确认之前"),
    ("平台会提供资金托管吗？", "付款与定金安全", "先认清平台边界"),
]
OFF_TOPIC_QUERIES = [
    "火星第一座城市的邮编是多少？",
    "2026 年诺贝尔文学奖得主是谁？",
    "川菜鱼香肉丝怎么做？",
]


def main() -> int:
    errors: list[str] = []

    def need(ok: bool, message: str) -> None:
        if not ok:
            errors.append(message)

    try:
        chunks = _published_chunks()
        expected = {c.chunk_id: c for c in chunks}
        doc_count = len({c.doc_id for c in chunks})
        section_count = len({(c.doc_title, c.section) for c in chunks})
        need(len(expected) == len(chunks), "chunk_id 不唯一")
        need(10 <= doc_count <= 15, f"文档数不在 10-15：{doc_count}")

        groups: dict[tuple[str, str], list] = defaultdict(list)
        for c in chunks:
            groups[(c.doc_id, c.section)].append(c)
        overlap_pairs = 0
        overlap_ok = 0
        for group in groups.values():
            need([c.chunk_index for c in group] == list(range(1, len(group) + 1)),
                 f"chunk_index 不连续：{group[0].chunk_id}")
            need(all(c.chunk_count == len(group) for c in group),
                 f"chunk_count 不一致：{group[0].chunk_id}")
            for a, b in zip(group, group[1:]):
                overlap_pairs += 1
                last_line = [x.strip() for x in a.text.splitlines() if x.strip()][-1]
                overlap_ok += int(last_line in b.text)
        need(overlap_pairs > 0 and overlap_ok == overlap_pairs,
             f"相邻拆分块 overlap 不完整：{overlap_ok}/{overlap_pairs}")

        max_chars = max(len(c.text) for c in chunks)
        model = knowledge.get_embedding_model()
        max_tokens = max(model.token_count(c.embedding_text()) for c in chunks)
        need(max_tokens <= BGE_MAX_INPUT_TOKENS,
             f"embedding_text 最大 {max_tokens} token > {BGE_MAX_INPUT_TOKENS}")
        print(f"[chunks] {doc_count} 篇 -> {section_count} 个标题+小节 -> {len(chunks)} 块；"
              f"拆分块 {sum(c.chunk_count > 1 for c in chunks)}；最长 {max_chars} 字符；"
              f"embedding_text 最长 {max_tokens} token；overlap {overlap_ok}/{overlap_pairs}")

        with knowledge._client() as client:
            collection = client.get_collection(name=knowledge.COLLECTION_NAME, embedding_function=None)
            count = collection.count()
            data = collection.get(include=["documents", "metadatas", "embeddings"])
            collection_meta = collection.metadata or {}

        ids = data["ids"]
        need(count == len(chunks), f"Chroma count={count} != 源块数 {len(chunks)}")
        need(len(ids) == len(set(ids)), "Chroma ids 有重复")
        need(set(ids) == set(expected), "Chroma ids 与源切块没有一一对应")
        for cid, doc, meta in zip(ids, data["documents"], data["metadatas"]):
            if cid not in expected:
                continue
            src = expected[cid]
            need(doc == src.text, f"正文不一致：{cid}")
            need(dict(meta) == src.metadata(), f"metadata 不一致：{cid}")
            need(REQUIRED_METADATA.issubset(meta), f"metadata 缺字段：{cid}")
            need(meta.get("demo_only") is True, f"demo_only 非 true：{cid}")
            need("自拟" in str(meta.get("source", "")) and "非官方" in str(meta.get("source", "")),
                 f"source 未标非官方：{cid}")

        embeddings = np.asarray(data["embeddings"], dtype=np.float32)
        need(embeddings.shape == (len(chunks), knowledge.EMBEDDING_DIM),
             f"向量形状 {embeddings.shape} 不等于 ({len(chunks)}, {knowledge.EMBEDDING_DIM})")
        need(bool(np.isfinite(embeddings).all()), "向量含 NaN/Inf")
        need(bool(np.allclose(np.linalg.norm(embeddings, axis=1), 1.0, atol=1e-3)),
             "向量不是单位长度")
        need(collection_meta.get("embedding_model") == knowledge.EMBEDDING_MODEL_NAME, "collection 模型元数据不对")
        need(collection_meta.get("embedding_dim") == knowledge.EMBEDDING_DIM, "collection 维度元数据不对")
        need(collection_meta.get("chunk_target_chars") == knowledge.CHUNK_TARGET_CHARS, "collection 块长元数据不对")
        need(collection_meta.get("chunk_overlap_items") == knowledge.CHUNK_OVERLAP_ITEMS, "collection overlap 元数据不对")
        print(f"[chroma] count={count}；ids 一一对应；metadata/正文一致；"
              f"embeddings={embeddings.shape} finite；模型={collection_meta.get('embedding_model')}")

        passed = 0
        for query, want_title, want_section in RETRIEVAL_CASES:
            rows = knowledge.search_chunks(query, top_k=3)
            hit = any(
                r["metadata"].get("doc_title") == want_title
                and (want_section is None or r["metadata"].get("section") == want_section)
                for r in rows
            )
            passed += int(hit)
            if not hit:
                errors.append(f"检索没进 top3：{query} -> {want_title}·{want_section}")
            top = rows[0]["metadata"] if rows else {}
            print(f"  {'OK  ' if hit else 'FAIL'} top3 | {query} | top1={top.get('doc_title')}·{top.get('section')}")
        print(f"[retrieval smoke] top3 命中 {passed}/{len(RETRIEVAL_CASES)}")

        off_scores = []
        for query in OFF_TOPIC_QUERIES:
            rows = knowledge.search_chunks(query, top_k=1)
            off_scores.append(rows[0]["similarity"] if rows else 0.0)
        need(max(off_scores) < MAX_OFF_TOPIC_SIMILARITY,
             f"库外问题相似度 >= {MAX_OFF_TOPIC_SIMILARITY}: {off_scores}")
        print("[off-topic top1 similarity] " + ", ".join(f"{x:.4f}" for x in off_scores)
              + f"；都低于实际工具阈值 {MAX_OFF_TOPIC_SIMILARITY}")

    except Exception as exc:
        print(f"自检异常：{type(exc).__name__}: {exc}")
        raise

    if errors:
        print(f"\nFAIL：{len(errors)} 项")
        for message in errors[:20]:
            print(" - " + message)
        return 1
    print("\nPASS：第 3 步 Chroma 持久化、metadata、切块覆盖与检索 smoke 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
