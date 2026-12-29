"""第 1 步自检：知识库文档数量、frontmatter、小节与演示声明。"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

import yaml

SERVICE_ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = SERVICE_ROOT / "knowledge"

MIN_DOCS, MAX_DOCS = 10, 15
MIN_SECTIONS, MAX_SECTIONS = 3, 5
MIN_SECTION_CHARS = 60
MIN_DOC_CHARS, MAX_DOC_CHARS = 400, 2200
REQUIRED = ("doc_id", "title", "source", "category", "updated_at", "demo_only")
DEMO_NOTICE = "> **演示规则声明**：本文由 CampusTrade 项目为教学演示自拟"
FILENAME_RE = re.compile(r"^(\d{2})-([a-z0-9-]+)\.md$")
H2_RE = re.compile(r"^##\s+(.+?)\s*$")


def _body_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def check_document(path: Path) -> tuple[dict, list[tuple[str, str]], str, list[str]]:
    """返回 (metadata, 小节列表, 正文, 错误列表)；不在遇到第一个错误时中止。"""
    errors: list[str] = []
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        return {}, [], "", ["开头不是 YAML frontmatter"]

    parts = raw.split("---", 2)
    if len(parts) != 3:
        return {}, [], "", ["frontmatter 没有用 --- 正确闭合"]
    try:
        meta = yaml.safe_load(parts[1])
    except yaml.YAMLError as exc:
        return {}, [], "", [f"YAML 语法错误：{exc}"]
    if not isinstance(meta, dict):
        return {}, [], "", ["frontmatter 必须是键值对"]

    body = parts[2].strip()
    for key in REQUIRED:
        if key not in meta:
            errors.append(f"缺少 metadata：{key}")

    if meta.get("demo_only") is not True:
        errors.append("demo_only 必须是 true（是演示语料）")
    if not isinstance(meta.get("source"), str) or "自拟" not in meta["source"] or "非官方" not in meta["source"]:
        errors.append("source 必须写明「自拟」且标注「非官方」")
    updated = meta.get("updated_at")
    if not isinstance(updated, str):
        errors.append("updated_at 必须是 YYYY-MM-DD 字符串（加引号）")
    else:
        try:
            date.fromisoformat(updated)
        except ValueError:
            errors.append(f"updated_at 不是合法日期：{updated}")

    m = FILENAME_RE.match(path.name)
    if not m:
        errors.append("文件名必须是两位编号加短横线（例如 01-topic.md）")
    else:
        expected_id = f"kb-{m.group(1)}"
        if meta.get("doc_id") != expected_id:
            errors.append(f"doc_id 应为 {expected_id}，与文件名编号一致")

    h1 = [line[2:].strip() for line in body.splitlines() if line.startswith("# ")]
    if h1 != [meta.get("title")]:
        errors.append("正文必须恰好有一个 H1，且与 metadata title 完全一致")
    if DEMO_NOTICE not in body:
        errors.append("正文缺少「演示规则声明」引用块")

    lines = body.splitlines()
    starts = [i for i, line in enumerate(lines) if H2_RE.match(line)]
    sections: list[tuple[str, str]] = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        heading = H2_RE.match(lines[start]).group(1).strip()
        sections.append((heading, "\n".join(lines[start + 1:end]).strip()))

    if not (MIN_SECTIONS <= len(sections) <= MAX_SECTIONS):
        errors.append(f"H2 小节数应在 {MIN_SECTIONS}-{MAX_SECTIONS}，当前 {len(sections)}")
    headings = [name for name, _ in sections]
    if len(headings) != len(set(headings)):
        errors.append("同一文档内 H2 小节标题必须唯一，避免引用歧义")
    for name, content in sections:
        if _body_chars(content) < MIN_SECTION_CHARS:
            errors.append(f"小节「{name}」过短或为空（{_body_chars(content)} 字）")

    chars = _body_chars(body)
    if not (MIN_DOC_CHARS <= chars <= MAX_DOC_CHARS):
        errors.append(f"正文字符数应在 {MIN_DOC_CHARS}-{MAX_DOC_CHARS}，当前 {chars}")
    return meta, sections, body, errors


def main() -> int:
    if not KNOWLEDGE_DIR.is_dir():
        print(f"找不到知识库目录：{KNOWLEDGE_DIR}")
        return 1
    paths = sorted(KNOWLEDGE_DIR.glob("*.md"))
    all_errors: list[str] = []
    titles: dict[str, str] = {}
    doc_ids: dict[str, str] = {}
    total_sections = 0

    print("== 知识库第 1 步自检 ==")
    print(f"目录：{KNOWLEDGE_DIR}")
    if not (MIN_DOCS <= len(paths) <= MAX_DOCS):
        all_errors.append(f"文档数应为 {MIN_DOCS}-{MAX_DOCS}，当前 {len(paths)}")

    for path in paths:
        meta, sections, body, errors = check_document(path)
        for e in errors:
            all_errors.append(f"{path.name}: {e}")
        title = str(meta.get("title", "?"))
        doc_id = str(meta.get("doc_id", "?"))
        if title in titles:
            all_errors.append(f"title 重复：{title}（{titles[title]} 与 {path.name}）")
        titles[title] = path.name
        if doc_id in doc_ids:
            all_errors.append(f"doc_id 重复：{doc_id}（{doc_ids[doc_id]} 与 {path.name}）")
        doc_ids[doc_id] = path.name
        total_sections += len(sections)
        state = "OK  " if not errors else "FAIL"
        print(f"{state} {doc_id:<5} {title:<8} {len(sections)} 节 {_body_chars(body):>4} 字  {path.name}")

    if all_errors:
        print("\n自检失败：")
        for e in all_errors:
            print(f" - {e}")
        return 1
    print(f"\n通过：{len(paths)} 篇文档、{total_sections} 个小节；数量、frontmatter、非官方声明、小节长度全部满足。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
