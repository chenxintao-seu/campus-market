"""第 6 步回归：同一轮多个 search_knowledge 并发时，本地检索必须线程安全。"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

from app import knowledge


def main() -> int:
    errors: list[str] = []
    def one(i: int) -> str | None:
        try:
            rows = knowledge.search_chunks("平台官方投诉电话 客服联系方式", top_k=4)
            if not rows:
                return f"第 {i} 次没有返回结果"
            return None
        except Exception as exc:
            return f"第 {i} 次：{type(exc).__name__}: {str(exc)[:160]}"
    for _ in range(20):
        with ThreadPoolExecutor(max_workers=2) as pool:
            for err in pool.map(one, range(2)):
                if err:
                    errors.append(err)
    if errors:
        print(f"FAIL：{len(errors)} / 40 次并发检索失败")
        for e in errors[:5]: print(" -", e)
        return 1
    print("PASS：20 轮 × 2 线程并发 search_chunks，40 次都成功，无 Chroma 竞态")
    return 0


if __name__ == "__main__":
    sys.exit(main())
