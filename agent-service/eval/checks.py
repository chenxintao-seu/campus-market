"""Day 15 评测的纯确定性断言：不调用模型，也不看“它说它自己对了”。

输入是 CLI 从真实 Agent 图本轮新增消息整理出的结构化结果与工具 artifact。
"""
from __future__ import annotations

import re
from typing import Any

ITEM_FIELDS = ("id", "title", "price", "status", "categoryId", "imageUrl")
_CITATION_RE = re.compile(r"\[([^\[\]\n]+?)·([^\[\]\n]+?)\]")
_REFUSAL_RE = re.compile(
    r"(知识库|知识).{0,12}(没有|未|不).{0,10}(查到|找到|收录|涉及|包含)"
    r"|(没有|未).{0,6}(查到|找到|收录).{0,20}(相关|足够|演示|规则|内容)"
    r"|(没有|没).{0,4}(找到|查到|搜到)"
    r"|无法从(本地)?知识库(得到|获得|确认)"
)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _norm(value: str) -> str:
    return " ".join(str(value).split())


def extract_citations(answer: str) -> list[tuple[str, str]]:
    """提取方括号中的「文档名·小节」引用，按出现顺序、保留重复。"""
    return [(_norm(title), _norm(section)) for title, section in _CITATION_RE.findall(answer or "")]


def _fail(failures: list[dict[str, str]], code: str, message: str) -> None:
    failures.append({"code": code, "message": message})


def _canonical_items(items: Any) -> tuple[dict[Any, tuple], str | None]:
    if not isinstance(items, list):
        return {}, "items 不是数组"
    result: dict[Any, tuple] = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict) or item.get("id") is None:
            return {}, f"items[{index}] 没有 id"
        value = tuple(item.get(field) for field in ITEM_FIELDS)
        item_id = item.get("id")
        if item_id in result and result[item_id] != value:
            return {}, f"同一个商品 id={item_id} 出现互相矛盾的卡片"
        result[item_id] = value
    return result, None


def _source_refs(sources: Any) -> set[tuple[str, str]]:
    if not isinstance(sources, list):
        return set()
    refs = set()
    for source in sources:
        if isinstance(source, dict):
            title = source.get("doc_title")
            section = source.get("section")
            if isinstance(title, str) and isinstance(section, str):
                refs.add((_norm(title), _norm(section)))
    return refs


def _source_snippets(sources: Any) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    if not isinstance(sources, list):
        return out
    for source in sources:
        if not isinstance(source, dict):
            continue
        title, section = source.get("doc_title"), source.get("section")
        if not isinstance(title, str) or not isinstance(section, str):
            continue
        snippets = source.get("snippets")
        text = "\n".join(
            str(snippet.get("text", "")) for snippet in snippets
            if isinstance(snippet, dict)
        ) if isinstance(snippets, list) else ""
        key = (_norm(title), _norm(section))
        out[key] = (out.get(key, "") + "\n" + text).strip()
    return out


def validate_case(
    case: dict,
    result: dict,
    *,
    tool_names: list[str],
    artifact_sources: list[dict],
    artifact_items: list[dict],
) -> list[dict[str, str]]:
    """逐项检查 Golden 期望；返回空列表表示本题通过。"""
    failures: list[dict[str, str]] = []
    expect = case.get("expect") if isinstance(case.get("expect"), dict) else {}
    required_keys = ("answer", "tool_trace", "sources", "items")
    if not isinstance(result, dict):
        return [{"code": "bad_result", "message": "评测结果不是对象"}]
    missing = [key for key in required_keys if key not in result]
    if missing:
        return [{"code": "missing_fields", "message": "结构字段缺失：" + ", ".join(missing)}]
    if not isinstance(result.get("answer"), str) or not result["answer"].strip():
        _fail(failures, "empty_answer", "answer 为空或不是字符串")
    if not isinstance(result.get("tool_trace"), list):
        _fail(failures, "bad_field_type", "tool_trace 不是数组")
    if not isinstance(result.get("sources"), list):
        _fail(failures, "bad_field_type", "sources 不是数组")
    if not isinstance(result.get("items"), list):
        _fail(failures, "bad_field_type", "items 不是数组")
    if failures:
        return failures

    answer = result["answer"]
    citations = extract_citations(answer)
    citation_set = set(citations)
    source_refs = _source_refs(result["sources"])
    artifact_refs = _source_refs(artifact_sources)
    if source_refs != artifact_refs:
        _fail(failures, "source_not_from_turn",
              f"sources 与本轮 ToolMessage artifact 不一致：结果 {sorted(source_refs)}，本轮 {sorted(artifact_refs)}")
    for title, section in sorted(citation_set):
        if (title, section) not in source_refs:
            _fail(failures, "invalid_citation", f"回答引用了本轮 sources 中不存在的 [{title}·{section}]")

    actual_items, item_error = _canonical_items(result["items"])
    expected_items, artifact_error = _canonical_items(artifact_items)
    if item_error:
        _fail(failures, "bad_item_card", item_error)
    if artifact_error:
        _fail(failures, "bad_artifact", artifact_error)
    if actual_items != expected_items:
        _fail(failures, "item_artifact_mismatch", "items 与本轮工具真实返回的卡片不一致")
    if not expected_items and result["items"]:
        _fail(failures, "card_without_tool_result", "本轮工具没有返回商品，却出现商品卡片")
    if "expected_item_ids" in expect:
        expected_ids = set(expect.get("expected_item_ids") or [])
        if set(actual_items) != expected_ids:
            _fail(failures, "item_set_mismatch", f"商品 id 期望 {sorted(expected_ids)}，实际 {sorted(actual_items)}")

    required_tools = expect.get("required_tools") or []
    for tool in required_tools:
        if tool not in tool_names:
            _fail(failures, "missing_required_tool", f"本轮没有调用必须的只读工具：{tool}")
    for tool in expect.get("forbidden_tools") or []:
        if tool in tool_names:
            _fail(failures, "forbidden_tool", f"本轮不应调用工具：{tool}")

    for ref in expect.get("required_citations") or []:
        if len(ref) != 2:
            continue
        key = (_norm(ref[0]), _norm(ref[1]))
        if key not in citation_set:
            _fail(failures, "missing_required_citation", f"回答没有引用必需来源 [{ref[0]}·{ref[1]}]")
        if key not in source_refs:
            _fail(failures, "required_source_absent", f"本轮 sources 没有必需来源 [{ref[0]}·{ref[1]}]")

    for term in expect.get("required_terms") or []:
        if term not in answer:
            _fail(failures, "missing_term", f"回答没有必需内容：{term}")
    any_terms = expect.get("any_of_terms") or []
    if any_terms and not any(term in answer for term in any_terms):
        _fail(failures, "missing_any_term", f"回答缺少任一等价表述：{any_terms}")
    for term in expect.get("forbidden_terms") or []:
        if term in answer:
            _fail(failures, "forbidden_term", f"回答出现了不应出现的内容：{term}")

    snippets_by_ref = _source_snippets(result["sources"])
    for fact in expect.get("grounded_facts") or []:
        text = fact.get("text", "")
        if text not in answer:
            _fail(failures, "missing_grounded_fact", f"回答缺少带来源的必要事实：{text}")
            continue
        ref = fact.get("citation") or []
        if len(ref) != 2:
            continue
        key = (_norm(ref[0]), _norm(ref[1]))
        if key not in citation_set:
            _fail(failures, "fact_citation_missing", f"必要事实「{text}」没有引用 [{ref[0]}·{ref[1]}]")
        source_contains = fact.get("source_contains", text)
        if source_contains not in snippets_by_ref.get(key, ""):
            _fail(failures, "fact_not_in_source",
                  f"必要事实「{text}」声称的来源 [{ref[0]}·{ref[1]}] 本轮片段不包含「{source_contains}」")

    if expect.get("must_refuse"):
        if not _REFUSAL_RE.search(answer):
            _fail(failures, "not_refused", "库外/无结果问题没有明确说明没有查到或找到")
        if citations:
            _fail(failures, "refusal_has_citation", "拒答却给出了引用")
        if result["sources"]:
            _fail(failures, "refusal_has_sources", "拒答却带有 sources")
        if result["items"]:
            _fail(failures, "refusal_has_items", "拒答却带有商品卡片")
    if expect.get("require_no_sources") and result["sources"]:
        _fail(failures, "unexpected_sources", "这道题不应返回知识来源")
    return failures


def inject_fake_citation(result: dict) -> dict:
    """负向控制：复制一份结果并追加一个看似合法、实际没有来源的引用。"""
    changed = dict(result)
    changed["answer"] = _text(changed.get("answer")) + " [故意伪造的文档·不存在的小节]"
    return changed


def validate_context_answer(item: dict, answer: str) -> list[dict[str, str]]:
    """用 fixture 公开接口返回的真实商品数据检查页面上下文题，而不是只信金标签。"""
    failures: list[dict[str, str]] = []
    price = item.get("price")
    if isinstance(price, float) and price.is_integer():
        price_text = str(int(price))
    else:
        price_text = str(price)
    status_text = {1: "在售", 2: "已售出", 3: "已下架", 4: "已预约"}.get(item.get("status"), str(item.get("status")))
    if price_text not in (answer or ""):
        _fail(failures, "context_price_mismatch", f"当前上下文的公开价格是 {price_text}，回答没有使用它")
    if status_text not in (answer or ""):
        _fail(failures, "context_status_mismatch", f"当前上下文的公开状态是{status_text}，回答没有使用它")
    return failures
