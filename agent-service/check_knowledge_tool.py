"""第 4 步自检：search_knowledge 的 LangChain 工具契约、引用和错误返回。"""
from __future__ import annotations

import re
import sys

from app import knowledge
from app.tools import get_item_detail, search_items, search_knowledge

CITATION_RE = re.compile(r"^\[(\d+)\] \[(.+?)·(.+?)\]$", re.MULTILINE)


def main() -> int:
    errors: list[str] = []

    def need(ok: bool, message: str) -> None:
        if not ok:
            errors.append(message)

    need(search_knowledge.name == "search_knowledge", "工具名不是 search_knowledge")
    schema = search_knowledge.tool_call_schema.model_json_schema()
    props = schema.get("properties", {})
    need(set(props) == {"query", "top_k"}, f"工具参数不对：{sorted(props)}")
    need(props.get("top_k", {}).get("default") == 4, "top_k 默认值不是 4")
    need(hasattr(search_items, "invoke") and hasattr(get_item_detail, "invoke"), "旧商品工具不见了")

    try:
        good = search_knowledge.invoke({"query": "处方药可以在平台上卖吗？", "top_k": 3})
        need(isinstance(good, str), "正常结果不是字符串")
        citations = CITATION_RE.findall(good)
        need(bool(citations) and citations[0][1:] == ("禁售与限制物品", "绝对不要发布的物品"),
             f"top1 引用不对：{citations[:1]}")
        need(len(citations) <= 3, "返回小节数超过 top_k=3")
        need("来源：" in good and "非官方" in good, "返回缺少来源/非官方标注")
        need(good.count("来源：") == len(citations), "来源条数与引用条数不一致")
        need("处方药" in good, "命中片段正文不包含处方药")
        need(good.startswith("以下是本地演示知识库检索到的资料"), "返回缺少资料说明头")

        one = search_knowledge.invoke({"query": "处方药可以在平台上卖吗？", "top_k": 1})
        need(len(CITATION_RE.findall(one)) == 1, "top_k=1 没有只返回一个小节")

        money = search_knowledge.invoke({"query": "平台会提供资金托管吗？", "top_k": 4})
        pairs = [x[1:] for x in CITATION_RE.findall(money)]
        need(pairs and pairs[0] == ("付款与定金安全", "先认清平台边界"), f"资金托管 top1 不对：{pairs[:1]}")
        need(len(pairs) == len(set(pairs)), f"同一个 文档名·小节 重复返回：{pairs}")
        need(len(pairs) >= 2, "去重后候选太少")

        off = search_knowledge.invoke({"query": "火星第一座城市的邮编是多少？", "top_k": 3})
        need(isinstance(off, str) and "没有在本地知识库中检索到" in off, "库外问题没有明确返回没查到")
        need("来源：" not in off and "[禁售与限制物品" not in off, "库外问题不应带引用/来源")

        blank = search_knowledge.invoke({"query": "   "})
        need("query 不能为空" in blank, "空 query 没有返回明确提示")
        for bad_k in (0, 9):
            bad = search_knowledge.invoke({"query": "处方药可以卖吗？", "top_k": bad_k})
            need("top_k 必须是 1 到 8 之间的整数" in bad, f"top_k={bad_k} 没有返回合法范围提示")

        # 人为让底层出错，确认工具层仍把可预期异常变成字符串而不是抛出。
        original = knowledge.search_chunks
        try:
            def boom(*args, **kwargs):
                raise FileNotFoundError("simulated missing index")
            knowledge.search_chunks = boom
            missing = search_knowledge.invoke({"query": "处方药可以卖吗？", "top_k": 2})
        finally:
            knowledge.search_chunks = original
        need(isinstance(missing, str) and "查询知识库失败" in missing and "ingest_knowledge.py" in missing,
             "缺库异常没有返回可读字符串")

    except Exception as exc:
        print(f"自检异常：{type(exc).__name__}: {exc}")
        raise

    if errors:
        print(f"FAIL：{len(errors)} 项")
        for message in errors:
            print(" - " + message)
        return 1
    print("PASS：search_knowledge 的 schema、引用、来源、去重、阈值/空输入与异常字符串返回均通过")
    print(f"样例：正常 top_k=3 返回 {len(citations)} 个不同小节；库外问题明确返回没查到")
    return 0


if __name__ == "__main__":
    sys.exit(main())
