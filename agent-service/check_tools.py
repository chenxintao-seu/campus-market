"""验证两个只读工具：真实调用 search_items 与 get_item_detail。

退出码：0=全部成功，1=有失败。
"""
import sys


def main() -> int:
    from app.tools import search_items, get_item_detail

    ok = True

    tests = [
        ("search_items(keyword='自行车', max_price=500)",
         lambda: search_items.invoke({"keyword": "自行车", "max_price": 500})),
        ("search_items(keyword='zzzz不存在xyz') 空结果",
         lambda: search_items.invoke({"keyword": "zzzz不存在xyz"})),
        ("get_item_detail(item_id=276) 存在的商品",
         lambda: get_item_detail.invoke({"item_id": 276})),
        ("get_item_detail(item_id=999999) 不存在",
         lambda: get_item_detail.invoke({"item_id": 999999})),
    ]

    for label, fn in tests:
        print("=== " + label + " ===")
        try:
            print(fn())
        except Exception as e:
            ok = False
            print("失败:", type(e).__name__, e)
        print()

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
