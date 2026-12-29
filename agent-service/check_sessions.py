"""第 2 步自检：SQLite 会话元数据 CRUD 与归属隔离。"""
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from app import session_store as store

failures: list[str] = []


def check(name: str, condition: bool) -> None:
    if condition:
        print("[PASS] " + name)
    else:
        print("[FAIL] " + name)
        failures.append(name)


def raises_value_error(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="campus-market-d9-") as temp_dir:
        db_path = Path(temp_dir) / "check.sqlite3"
        store.init_db(db_path)
        store.init_db(db_path)
        check("init_db 可重复调用并创建数据库文件", db_path.exists())

        conn = sqlite3.connect(db_path)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(conversations)")}
        conn.close()
        required = {"id", "user_id", "title", "created_at", "updated_at"}
        check("conversations 包含必需字段", required <= columns)

        first = store.create_conversation(101, "  A 的会话  ", db_path=db_path)
        time.sleep(0.01)
        second = store.create_conversation(101, db_path=db_path)
        other = store.create_conversation(102, "B 的会话", db_path=db_path)
        check("创建时 strip 标题并生成 id/时间", first.title == "A 的会话" and len(first.id) == 32 and first.created_at.endswith("Z"))
        check("标题缺省为 新会话", second.title == store.DEFAULT_TITLE)
        check("不同会话 id 不重复", len({first.id, second.id, other.id}) == 3)
        check("空标题被拒绝", raises_value_error(lambda: store.create_conversation(101, "   ", db_path=db_path)))
        check("过长标题被拒绝", raises_value_error(lambda: store.create_conversation(101, "x" * 101, db_path=db_path)))

        check("A 能读到自己的会话", store.get_conversation(101, first.id, db_path=db_path) == first)
        check("B 读 A 的会话得到 None", store.get_conversation(102, first.id, db_path=db_path) is None)
        check("不存在的会话也得到 None", store.get_conversation(101, "not-exist", db_path=db_path) is None)
        check("A 的列表只含 A 的两个会话", [c.id for c in store.list_conversations(101, db_path=db_path)] == [second.id, first.id])
        check("B 的列表只含 B 的会话", [c.id for c in store.list_conversations(102, db_path=db_path)] == [other.id])

        check("B 重命名 A 的会话返回 None", store.rename_conversation(102, first.id, "被 B 改了", db_path=db_path) is None)
        unchanged = store.get_conversation(101, first.id, db_path=db_path)
        check("B 改名没有修改 A 的数据", unchanged is not None and unchanged.title == "A 的会话")
        time.sleep(0.01)
        renamed = store.rename_conversation(101, first.id, "  新标题  ", db_path=db_path)
        check("A 重命名成功且标题被规范化", renamed is not None and renamed.title == "新标题")
        check("重命名推进 updated_at 且保留 created_at", renamed is not None and renamed.updated_at > first.updated_at and renamed.created_at == first.created_at)
        check("更新后的会话排到 A 的列表首位", store.list_conversations(101, db_path=db_path)[0].id == first.id)

        check("B 不能 touch A 的会话", store.touch_conversation(102, first.id, db_path=db_path) is False)
        time.sleep(0.01)
        check("A 能 touch 自己的会话", store.touch_conversation(101, first.id, db_path=db_path) is True)
        touched = store.get_conversation(101, first.id, db_path=db_path)
        check("touch 推进 updated_at", touched is not None and renamed is not None and touched.updated_at > renamed.updated_at)

        check("B 删除 A 的会话返回 False", store.delete_conversation(102, first.id, db_path=db_path) is False)
        check("B 删后 A 的会话仍存在", store.get_conversation(101, first.id, db_path=db_path) is not None)
        check("A 删除自己的会话返回 True", store.delete_conversation(101, first.id, db_path=db_path) is True)
        check("删除后读不到且再次删除返回 False", store.get_conversation(101, first.id, db_path=db_path) is None and store.delete_conversation(101, first.id, db_path=db_path) is False)
        check("A 删除不影响 B 的会话", store.get_conversation(102, other.id, db_path=db_path) == other)

        store.init_db(db_path)
        check("再次 init_db 不丢已有会话", store.get_conversation(102, other.id, db_path=db_path) == other)

    if failures:
        print("结果：" + str(len(failures)) + " 项失败。")
        return 1
    print("结果：第 2 步 SQLite 会话元数据自检通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
