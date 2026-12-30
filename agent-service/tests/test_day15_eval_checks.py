"""Day 15：Golden Set 文件、确定性断言和基线的防空洞测试。"""
from __future__ import annotations

import json
from pathlib import Path

from eval import checks
from eval.run_eval import CASES_PATH, FIXTURE_KNOWLEDGE_DIR, ITEMS_PATH, _load_cases


def _rule_result():
    source = {
        "doc_title": "线下见面安全", "section": "地点与时间", "source": "x", "updated_at": "x",
        "snippets": [{"chunk_id": "chunk-1", "text": "选白天、人多、有监控的公共场所。"}],
    }
    return {
        "answer": "选白天、人多和公共场所 [线下见面安全·地点与时间]。",
        "tool_trace": [{"tool": "search_knowledge", "status": "success"}],
        "sources": [source], "items": [],
    }


def _rule_case():
    return {
        "id": "x-rule", "category": "rule_safety",
        "expect": {
            "required_tools": ["search_knowledge"], "expected_item_ids": [],
            "required_citations": [["线下见面安全", "地点与时间"]],
            "required_terms": ["白天", "公共场所"],
            "grounded_facts": [{
                "text": "白天", "citation": ["线下见面安全", "地点与时间"], "source_contains": "白天",
            }],
        },
    }


def _validate(case, result, artifacts_s="self", tool_names=None):
    source = result["sources"] if artifacts_s == "self" else artifacts_s
    return checks.validate_case(
        case, result, tool_names=tool_names if tool_names is not None else ["search_knowledge"],
        artifact_sources=source, artifact_items=result["items"],
    )


def test_golden_set_is_fixed_and_covers_five_categories():
    cases = _load_cases()
    assert len(cases) == 12 and len({c["id"] for c in cases}) == 12
    counts = {}
    for case in cases:
        counts[case["category"]] = counts.get(case["category"], 0) + 1
    assert counts == {"product_query": 3, "rule_safety": 3, "out_of_scope": 2,
                      "multi_turn": 2, "page_context": 2}
    assert len(list(FIXTURE_KNOWLEDGE_DIR.glob("*.md"))) == 12
    assert len(json.loads(ITEMS_PATH.read_text(encoding="utf-8"))) == 7
    assert CASES_PATH.is_file()


def test_checks_pass_only_with_valid_fields_and_reject_each_fault():
    case = _rule_case()
    good = _rule_result()
    assert _validate(case, good) == []

    bad = json.loads(json.dumps(good, ensure_ascii=False))
    bad["answer"] += " [编造文档·编造小节]"
    codes = {f["code"] for f in _validate(case, bad)}
    assert "invalid_citation" in codes

    bad = json.loads(json.dumps(good, ensure_ascii=False))
    bad["answer"] = bad["answer"].replace("白天、人多和公共场所", "晚上没人")
    codes = {f["code"] for f in _validate(case, bad)}
    assert {"missing_term", "missing_grounded_fact"} <= codes

    bad = json.loads(json.dumps(good, ensure_ascii=False))
    bad["tool_trace"] = "not-list"
    assert {f["code"] for f in _validate(case, bad)} == {"bad_field_type"}

    bad = json.loads(json.dumps(good, ensure_ascii=False))
    bad["sources"][0]["snippets"][0]["text"] = "白天的公共场所"
    assert "fact_not_in_source" not in {f["code"] for f in _validate(case, bad)}
    # 来源不在本轮工具 artifact：独立断言必须抓住。
    assert "source_not_from_turn" in {f["code"] for f in _validate(case, good, artifacts_s=[])}

    bad = json.loads(json.dumps(good, ensure_ascii=False))
    bad["items"] = [{"id": 1, "title": "假卡片", "price": 1, "status": 1, "categoryId": 1, "imageUrl": ""}]
    codes = {f["code"] for f in checks.validate_case(
        case, bad, tool_names=["search_knowledge"], artifact_sources=bad["sources"], artifact_items=[],
    )}
    assert {"item_artifact_mismatch", "card_without_tool_result", "item_set_mismatch"} <= codes


def test_refusal_context_and_injected_fake_citation_are_caught():
    case = {"expect": {"must_refuse": True, "require_no_sources": True}}
    bad = {"answer": "我猜是 12345。", "tool_trace": [], "sources": [], "items": []}
    assert "not_refused" in {f["code"] for f in _validate(case, bad, tool_names=[])}
    good = dict(bad, answer="知识库没有查到相关演示规则，建议查权威来源。")
    assert _validate(case, good, tool_names=[]) == []
    assert "refusal_has_citation" in {f["code"] for f in _validate(case, {
        **good, "answer": good["answer"] + " [假文档·假小节]"
    }, tool_names=[])}

    assert checks.validate_context_answer({"price": 150, "status": 2}, "价格 150 元，已售出") == []
    mismatch = checks.validate_context_answer({"price": 150, "status": 2}, "价格 120 元，在售")
    assert {f["code"] for f in mismatch} == {"context_price_mismatch", "context_status_mismatch"}

    result = {"answer": "好的", "tool_trace": [], "sources": [], "items": []}
    changed = checks.inject_fake_citation(result)
    assert "故意伪造的文档" in changed["answer"] and result["answer"] == "好的"


def test_contract_and_real_baselines_record_required_metadata():
    base = Path(__file__).resolve().parent.parent / "eval" / "baselines"
    for suite in ("contract", "real"):
        data = json.loads((base / (suite + ".json")).read_text(encoding="utf-8"))
        assert data["suite"] == suite and data["summary"]["total"] == 12
        assert data["summary"]["passed"] == 12
        assert data["prompt_sha256"] and data["fixture_sha256"] and data["case_set_sha256"]
        assert len(data["cases"]) == 12
        assert all(case["passed"] for case in data["cases"])
    real = json.loads((base / "real.json").read_text(encoding="utf-8"))
    assert real["model"]["name"] == "deepseek-v4-flash" and real["saved_at"]
    assert real["summary"]["input_tokens"] > 0 and real["summary"]["output_tokens"] > 0
