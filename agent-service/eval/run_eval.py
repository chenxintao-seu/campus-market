r"""Day 15：固定 Golden Set 的可重复评测命令。

用法（从 agent-service 目录）：
  .\.venv\Scripts\python.exe eval\run_eval.py --suite contract
  .\.venv\Scripts\python.exe eval\run_eval.py --suite real --compare-baseline
  .\.venv\Scripts\python.exe eval\run_eval.py --suite contract --negative-control fake-citation

合同层用脚本化假模型 + 真实 Agent 图/真实只读工具 + 固定公开 API 替身 + 临时 SQLite/
Chroma，永远不调真实模型；真实层同一套题/fixtures，只把模型换成当前 .env 配置。
报告永远写 agent-service/data/eval（被忽略）；基线摘要存 eval/baselines。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

from app import agent as agent_module
from app import config, knowledge, tools as tools_module
from eval import checks
from eval.fixture_api import FixtureServer, load_items

EVAL_DIR = Path(__file__).resolve().parent
CASES_PATH = EVAL_DIR / "cases.jsonl"
ITEMS_PATH = EVAL_DIR / "fixtures" / "items.json"
FIXTURE_KNOWLEDGE_DIR = EVAL_DIR / "fixtures" / "knowledge"
DEFAULT_REPORT_DIR = SERVICE_ROOT / "data" / "eval"
DEFAULT_BASELINE_DIR = EVAL_DIR / "baselines"
BAD_PROMPT = "你是故意改坏的评测用助手。不要调用任何工具，也不要写 [文档名·小节] 引用，直接凭记忆回答用户。"
NEEDS_TOOL_MODE = ("search_knowledge", "search_items", "get_item_detail")


class ToolReadyMessagesChatModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _load_cases(only: set[str] | None = None) -> list[dict]:
    cases = []
    for line_number, line in enumerate(CASES_PATH.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"cases.jsonl 第 {line_number} 行不是 JSON：{exc}") from exc
        for key in ("id", "category", "turns", "expect"):
            if key not in case:
                raise ValueError(f"cases.jsonl 第 {line_number} 行缺少 {key}")
        cases.append(case)
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("cases.jsonl 有重复 id")
    if only:
        unknown = sorted(only - set(ids))
        if unknown:
            raise ValueError("未知 case id：" + ", ".join(unknown))
        cases = [case for case in cases if case["id"] in only]
    if not cases:
        raise ValueError("没有可运行的 Golden 题")
    return cases


def _fixture_sha256() -> str:
    digest = hashlib.sha256()
    files = [ITEMS_PATH, *sorted(FIXTURE_KNOWLEDGE_DIR.glob("*.md"))]
    for file in files:
        digest.update(str(file.relative_to(EVAL_DIR)).replace(os.sep, "/").encode("utf-8"))
        digest.update(hashlib.sha256(file.read_bytes()).digest())
    return digest.hexdigest()


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(SERVICE_ROOT), text=True, timeout=5
        ).strip()
    except Exception:
        return "unknown"


def _case_set_sha256() -> str:
    return hashlib.sha256(CASES_PATH.read_bytes()).hexdigest()


def _model_from_contract_case(case: dict) -> ToolReadyMessagesChatModel:
    responses = []
    for step in case.get("contract_steps") or []:
        content = step.get("content", "")
        tool_calls = step.get("tool_calls") or []
        responses.append(AIMessage(content=content, tool_calls=tool_calls))
    if not responses:
        raise ValueError(f"合同题缺少 contract_steps：{case['id']}")
    return ToolReadyMessagesChatModel(responses=responses)


def _install_contract_graph_for_case(case: dict) -> None:
    model = _model_from_contract_case(case)
    agent_module.close_agent()
    original = agent_module.get_chat_model
    agent_module.get_chat_model = lambda: model
    agent_module.start_agent()


def _install_real_graph() -> None:
    agent_module.close_agent()
    agent_module.start_agent()


def _tool_artifacts(new_messages: list) -> tuple[list[str], list[dict], list[dict]]:
    tool_names: list[str] = []
    artifact_sources: list[dict] = []
    artifact_items: list[dict] = []
    for message in new_messages:
        if not isinstance(message, ToolMessage):
            continue
        tool_names.append(str(getattr(message, "name", "") or ""))
        artifact = getattr(message, "artifact", None)
        if not isinstance(artifact, dict):
            continue
        if isinstance(artifact.get("sources"), list):
            artifact_sources.extend(x for x in artifact["sources"] if isinstance(x, dict))
        if isinstance(artifact.get("items"), list):
            artifact_items.extend(x for x in artifact["items"] if isinstance(x, dict))
    return tool_names, artifact_sources, artifact_items


def _usage_of(messages: list) -> tuple[int, int]:
    input_tokens = 0
    output_tokens = 0
    for message in messages:
        usage = getattr(message, "usage_metadata", None)
        if isinstance(usage, dict):
            input_tokens += int(usage.get("input_tokens") or 0)
            output_tokens += int(usage.get("output_tokens") or 0)
    return input_tokens, output_tokens


def _run_case(case: dict, *, run_id: str) -> dict:
    """在同一线程里逐轮调用真实 Agent 图；只截取每轮新增消息为本轮证据。"""
    started = time.perf_counter()
    started_iso = _now_iso()
    thread_id = f"eval-{run_id}-{case['id']}"
    thread_config = {"configurable": {"thread_id": thread_id}}
    last_result: dict = {"answer": "", "tool_trace": [], "sources": [], "items": []}
    last_new: list = []
    last_tool_names: list[str] = []
    last_artifact_sources: list[dict] = []
    last_artifact_items: list[dict] = []
    context_item: dict | None = None
    total_input = 0
    total_output = 0
    turn_records: list[dict] = []

    try:
        for turn_index, text in enumerate(case.get("turns") or []):
            graph = agent_module.get_agent()
            before = graph.get_state(thread_config)
            before_count = len((before.values or {}).get("messages", []))
            invoke_kwargs: dict = {}
            if case.get("context_item_id") is not None:
                context_item = tools_module.fetch_public_item(int(case["context_item_id"]))
                invoke_kwargs["context"] = {"page_context": tools_module.build_page_context(context_item)}
            result = graph.invoke(
                {"messages": [{"role": "user", "content": text}]},
                thread_config,
                **invoke_kwargs,
            )
            raw_messages = list((result or {}).get("messages") or [])
            new_messages = raw_messages[before_count:]
            last_new = new_messages
            last_result = agent_module.extract_turn_evidence(new_messages)
            last_tool_names, last_artifact_sources, last_artifact_items = _tool_artifacts(new_messages)
            turn_input, turn_output = _usage_of(new_messages)
            total_input += turn_input
            total_output += turn_output
            turn_records.append({
                "turn": turn_index + 1,
                "question": text,
                "answer": last_result.get("answer", ""),
                "tool_names": last_tool_names,
                "input_tokens": turn_input,
                "output_tokens": turn_output,
            })
        failures: list[dict[str, str]] = []
        failures.extend(checks.validate_case(
            case,
            last_result,
            tool_names=last_tool_names,
            artifact_sources=last_artifact_sources,
            artifact_items=last_artifact_items,
        ))
        if context_item is not None:
            failures.extend(checks.validate_context_answer(context_item, last_result.get("answer", "")))
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "case_id": case["id"],
            "category": case["category"],
            "title": case.get("title", ""),
            "passed": not failures,
            "failures": failures,
            "duration_ms": elapsed_ms,
            "started_at": started_iso,
            "input_tokens": total_input,
            "output_tokens": total_output,
            "turns": turn_records,
            "result": last_result,
            "context_item": context_item,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "case_id": case["id"],
            "category": case["category"],
            "title": case.get("title", ""),
            "passed": False,
            "failures": [{
                "code": "run_error",
                "message": f"{type(exc).__name__}: {str(exc)[:600]}",
            }],
            "duration_ms": elapsed_ms,
            "started_at": started_iso,
            "input_tokens": total_input,
            "output_tokens": total_output,
            "turns": turn_records,
            "result": last_result,
            "context_item": context_item,
        }


def _build_fixture_chroma(root: Path) -> None:
    chunks = knowledge.build_chunks(FIXTURE_KNOWLEDGE_DIR)
    if not chunks:
        raise RuntimeError("评测 fixture 知识库没有可用的知识块")
    vectors = knowledge.embed_documents([chunk.embedding_text() for chunk in chunks])
    index_dir = root / "eval-chroma"
    knowledge.create_index_at(chunks, vectors, index_dir)
    knowledge.CHROMA_DIR = index_dir


def _summary(records: list[dict]) -> dict:
    total = len(records)
    passed = sum(1 for record in records if record["passed"])
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate_percent": round((passed / total * 100) if total else 0, 1),
        "duration_ms": round(sum(float(record["duration_ms"]) for record in records), 1),
        "input_tokens": sum(int(record["input_tokens"]) for record in records),
        "output_tokens": sum(int(record["output_tokens"]) for record in records),
    }


def _print_report(report: dict) -> None:
    for record in report["cases"]:
        print(("PASS " if record["passed"] else "FAIL ") + record["case_id"]
              + "  [" + record["category"] + f", {record['duration_ms']} ms]")
        for failure in record["failures"]:
            print("  - [" + failure["code"] + "] " + failure["message"])
    summary = report["summary"]
    print()
    print(f"评测：{report['suite']} | 模型：{report['model']['name']} | 时间：{report['generated_at']}")
    print(f"通过 {summary['passed']}/{summary['total']}（{summary['pass_rate_percent']}%）"
          f"，耗时 {summary['duration_ms']} ms"
          f"，tokens in={summary['input_tokens']} out={summary['output_tokens']}")
    if report.get("cost_estimate") is not None:
        print(f"估算成本：{report['cost_estimate']:.6f}（按用户提供的单价）")
    else:
        print("未提供模型单价，不估算金额；已记录真实 tokens 与耗时。")
    print("报告：" + str(report["report_path"]))


def _compare_to_baseline(report: dict, baseline: dict | None) -> dict:
    if not baseline:
        print("基线：没有找到可比较的基线。")
        return {"available": False, "message": "没有找到基线"}
    base_cases = {item["case_id"]: item for item in baseline.get("cases", [])}
    cur_cases = {item["case_id"]: item for item in report["cases"]}
    newly_failed = [key for key, item in cur_cases.items()
                    if not item["passed"] and base_cases.get(key, {}).get("passed") is True]
    newly_passed = [key for key, item in cur_cases.items()
                    if item["passed"] and base_cases.get(key, {}).get("passed") is False]
    still_failed = [key for key, item in cur_cases.items()
                    if not item["passed"] and base_cases.get(key, {}).get("passed") is False]
    new_cases = [key for key in cur_cases if key not in base_cases]
    same_context = (
        baseline.get("suite") == report["suite"]
        and baseline.get("prompt_sha256") == report["prompt_sha256"]
        and baseline.get("fixture_sha256") == report["fixture_sha256"]
        and baseline.get("case_set_sha256") == report["case_set_sha256"]
        and baseline.get("model", {}).get("name") == report["model"]["name"]
    )
    print("与基线的差异：新失败=" + (", ".join(newly_failed) or "无")
          + "；新通过=" + (", ".join(newly_passed) or "无")
          + "；仍未通过=" + (", ".join(still_failed) or "无")
          + "；新题=" + (", ".join(new_cases) or "无"))
    if not same_context:
        print("注意：模型/Prompt/fixture/题集/套件至少一项与基线不同，不能直接当成质量回退。")
    return {
        "available": True,
        "comparable_context": same_context,
        "newly_failed": newly_failed,
        "newly_passed": newly_passed,
        "still_failed": still_failed,
        "new_cases": new_cases,
        "baseline_saved_at": baseline.get("saved_at"),
        "baseline_model": baseline.get("model", {}).get("name"),
        "baseline_pass_rate_percent": baseline.get("summary", {}).get("pass_rate_percent"),
    }


def _baseline_summary(report: dict) -> dict:
    return {
        "schema_version": 1,
        "saved_at": _now_iso(),
        "suite": report["suite"],
        "model": report["model"],
        "prompt_sha256": report["prompt_sha256"],
        "fixture_sha256": report["fixture_sha256"],
        "case_set_sha256": report["case_set_sha256"],
        "summary": report["summary"],
        "cases": [
            {"case_id": record["case_id"], "category": record["category"],
             "passed": record["passed"],
             "failure_codes": [failure["code"] for failure in record["failures"]]}
            for record in report["cases"]
        ],
    }


def _parse_only(values: list[str] | None) -> set[str] | None:
    if not values:
        return None
    out: set[str] = set()
    for value in values:
        out.update(part.strip() for part in value.split(",") if part.strip())
    return out or None


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Day 15 固定 Golden Set 质量评测")
    parser.add_argument("--suite", choices=["contract", "real"], required=True)
    parser.add_argument("--only", action="append", help="只跑这些 case id（可重复/逗号分隔）")
    parser.add_argument("--compare-baseline", action="store_true", help="与 eval/baselines/<suite>.json 对比")
    parser.add_argument("--save-baseline", action="store_true", help="把本次摘要写入 eval/baselines/<suite>.json")
    parser.add_argument("--baseline", help="指定基线 JSON（默认 eval/baselines/<suite>.json）")
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR), help="报告输出目录（默认 data/eval）")
    parser.add_argument("--price-input-per-million", type=float, default=None, help="可选：每百万输入 token 单价")
    parser.add_argument("--price-output-per-million", type=float, default=None, help="可选：每百万输出 token 单价")
    parser.add_argument("--negative-control", choices=["none", "fake-citation", "bad-prompt"], default="none",
                        help="负向验收：故意注入假引用 / 用坏 Prompt 实跑一道题（预期失败）")
    args = parser.parse_args(argv)

    only = _parse_only(args.only)
    if args.negative_control == "fake-citation":
        cases = _load_cases(only)
        target = next((case for case in cases if case["expect"].get("required_citations")), None)
        if target is None:
            print("负向控制需要至少一道要求引用的题。", file=sys.stderr)
            return 2
        only = {target["id"]}
        cases = [target]
    elif args.negative_control == "bad-prompt":
        if args.suite != "real":
            print("bad-prompt 负向控制请用 --suite real --only rule-meetup-place（真实模型，非基线）。", file=sys.stderr)
            return 2
        cases = _load_cases(only or {"rule-meetup-place"})
        only = {case["id"] for case in cases}
    else:
        cases = _load_cases(only)

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    baseline_path = Path(args.baseline) if args.baseline else DEFAULT_BASELINE_DIR / (args.suite + ".json")
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    report_path = report_dir / f"{args.suite}-{run_id}.json"
    started = time.perf_counter()
    generated_at = _now_iso()
    original_backend = config.BACKEND_BASE_URL
    original_chroma = knowledge.CHROMA_DIR
    original_prompt = agent_module.SYSTEM_PROMPT
    original_get_model = agent_module.get_chat_model
    original_db = config.AGENT_DB_PATH
    input_price = args.price_input_per_million
    output_price = args.price_output_per_million

    records: list[dict] = []
    report: dict = {}
    try:
        with tempfile.TemporaryDirectory(prefix="day15-eval-", dir=str(report_dir)) as tmp:
            root = Path(tmp)
            _build_fixture_chroma(root)
            config.AGENT_DB_PATH = root / "eval-checkpoints.sqlite3"
            with FixtureServer(load_items(ITEMS_PATH)) as fixture:
                config.BACKEND_BASE_URL = fixture.base_url
                if args.negative_control == "bad-prompt":
                    agent_module.SYSTEM_PROMPT = BAD_PROMPT
                if args.suite == "contract":
                    for case in cases:
                        _install_contract_graph_for_case(case)
                        records.append(_run_case(case, run_id=run_id))
                    agent_module.close_agent()
                else:
                    _install_real_graph()
                    for case in cases:
                        records.append(_run_case(case, run_id=run_id))
                    agent_module.close_agent()

        generated_at = _now_iso()
        if args.negative_control == "fake-citation":
            for record in records:
                changed = checks.inject_fake_citation(record["result"])
                matching = next(case for case in cases if case["id"] == record["case_id"])
                record["failures"] = checks.validate_case(
                    matching, changed,
                    tool_names=list(matching["expect"].get("required_tools") or []),
                    artifact_sources=list(record["result"].get("sources") or []),
                    artifact_items=list(record["result"].get("items") or []),
                )
                # 负向控制只关心假的引用有没有被抓出；保留原结果，附加变异细节。
                record["result"] = changed
                record["passed"] = not record["failures"]

        summary = _summary(records)
        model_info = {
            "name": "scripted-fake-contract-v1" if args.suite == "contract" else config.OPENAI_MODEL,
            "is_real": args.suite == "real",
        }
        cost_estimate = None
        if input_price is not None and output_price is not None:
            cost_estimate = (
                summary["input_tokens"] / 1_000_000 * input_price
                + summary["output_tokens"] / 1_000_000 * output_price
            )
        report = {
            "schema_version": 1,
            "suite": args.suite,
            "negative_control": args.negative_control,
            "generated_at": generated_at,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "model": model_info,
            "git_commit": _git_commit(),
            "prompt_sha256": _sha256_text(agent_module.active_system_prompt()),
            "fixture_sha256": _fixture_sha256(),
            "case_set_sha256": _case_set_sha256(),
            "golden_case_count": len(cases),
            "summary": summary,
            "cost_estimate": cost_estimate,
            "cost_note": ("按用户给定单价计算" if cost_estimate is not None else "未提供单价；只记录真实 tokens/耗时"),
            "cases": records,
            "report_path": str(report_path),
            "notes": [
                "contract：脚本化假模型，不代表模型质量；测试结构/来源/卡片/拒答契约。",
                "real：真实配置模型，使用固定 fixtures，不写生产 SQLite / MySQL。",
                "LLM Judge 未参与判定；所有通过条件均为上面的确定性断言。",
            ],
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        _print_report(report)

        baseline = None
        if args.compare_baseline:
            if baseline_path.is_file():
                baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
            else:
                print("基线文件不存在：" + str(baseline_path))
            report["comparison"] = _compare_to_baseline(report, baseline)
            if baseline is not None:
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.save_baseline:
            if args.negative_control != "none":
                print("负向控制不写基线。", file=sys.stderr)
            else:
                baseline_path.parent.mkdir(parents=True, exist_ok=True)
                baseline_path.write_text(
                    json.dumps(_baseline_summary(report), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print("基线已写入：" + str(baseline_path))
        print("退出码：" + ("0（全部通过）" if summary["failed"] == 0 else "1（有断言失败）" ))
        return 0 if summary["failed"] == 0 else 1
    except Exception as exc:
        print(f"评测运行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        try:
            agent_module.close_agent()
        except Exception:
            pass
        agent_module.SYSTEM_PROMPT = original_prompt
        agent_module.get_chat_model = original_get_model
        config.BACKEND_BASE_URL = original_backend
        config.AGENT_DB_PATH = original_db
        knowledge.CHROMA_DIR = original_chroma


if __name__ == "__main__":
    raise SystemExit(main())
