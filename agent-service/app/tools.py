"""两个只读业务工具：通过 HTTP 调用 Spring Boot 公开接口。

只做只读查询，不调用任何写接口（发布/收藏/预约/管理）。
工具函数不抛异常：所有可预期错误都作为字符串返回，由 Agent 转述给用户。
"""
import httpx
from langchain.tools import tool

from . import config

_TIMEOUT = 5.0  # 后端请求超时（秒）

_STATUS_TEXT = {1: "在售", 2: "已售出", 3: "已下架", 4: "已预约"}


def _get_json(url: str, params: dict | None = None) -> dict:
    """GET 并解析 JSON；连接失败/超时/非 JSON 时抛出可读 RuntimeError。"""
    try:
        resp = httpx.get(url, params=params, timeout=_TIMEOUT)
    except httpx.ConnectError:
        raise RuntimeError("连不上后端：Spring Boot 未启动或不可达")
    except httpx.TimeoutException:
        raise RuntimeError(f"后端响应超时（超过 {_TIMEOUT} 秒）")
    except httpx.HTTPError as e:
        raise RuntimeError(f"请求后端失败：{type(e).__name__}")

    try:
        body = resp.json()
    except Exception:
        raise RuntimeError(f"后端返回非 JSON（HTTP {resp.status_code}）")

    if not isinstance(body, dict):
        raise RuntimeError("后端返回非预期的 JSON 结构")

    return body


def _fmt_desc(desc) -> str:
    if not desc:
        return ""
    text = str(desc).strip().replace("\n", " ")
    return text if len(text) <= 80 else text[:80] + "…"


def _status_text(s) -> str:
    return _STATUS_TEXT.get(s, str(s))


@tool
def search_items(
    keyword: str = "",
    max_price: float | None = None,
    category_id: int | None = None,
    status: int = 1,
) -> str:
    """搜索校园二手商品（只读）。
    keyword: 关键词，同时匹配标题和描述，可空。
    max_price: 最高价格（元），不填表示不限价。
    category_id: 分类ID，不填表示不限分类。
    status: 1=在售 2=已售出 3=已下架 4=已预约，默认 1（在售）。
    返回精简的商品列表：id、标题、价格、状态、分类ID、描述摘要。"""
    params = {"current": 1, "size": 20, "sort": "latest", "status": status}
    if keyword:
        params["keyword"] = keyword
    if max_price is not None:
        params["maxPrice"] = max_price
    if category_id is not None:
        params["categoryId"] = category_id

    try:
        body = _get_json(config.BACKEND_BASE_URL + "/api/items", params=params)
    except RuntimeError as e:
        return f"查询失败：{e}"

    if body.get("code") != 0:
        return f"搜索失败（code={body.get("code")}）：{body.get("message", "")}"

    data = body.get("data") or {}
    records = data.get("records") or []
    total = data.get("total", 0)

    if not records:
        return "没有找到匹配的商品。建议放宽关键词、提高价格上限，或去掉分类限制。"

    lines = [f"找到 {len(records)} 件商品（共 {total} 件）："]
    for it in records:
        lines.append(
            f"- [id={it.get("id")}] {it.get("title")} | {it.get("price")}元 | "
            f"{_status_text(it.get("status"))} | 分类ID={it.get("categoryId")} | {_fmt_desc(it.get("description"))}"
        )
    return "\n".join(lines)


@tool
def get_item_detail(item_id: int) -> str:
    """查询单个商品详情（只读）。
    item_id: 商品ID（正整数）。
    返回：标题、价格、状态、分类ID、卖家昵称、描述、图片地址。"""
    if item_id <= 0:
        return f"非法商品ID：{item_id}，必须是正整数"

    try:
        body = _get_json(config.BACKEND_BASE_URL + f"/api/items/{item_id}")
    except RuntimeError as e:
        return f"查询失败：{e}"

    code = body.get("code")
    if code != 0:
        if code == 40401:
            return f"商品 {item_id} 不存在或已被删除"
        return f"查询失败（code={code}）：{body.get("message", "")}"

    it = body.get("data") or {}
    if not it:
        return f"商品 {item_id} 不存在或已被删除"

    seller = it.get("seller") or {}
    lines = [
        f"[id={it.get("id")}] {it.get("title")}",
        f"价格: {it.get("price")}元",
        f"状态: {_status_text(it.get("status"))}",
        f"分类ID: {it.get("categoryId")}",
        f"卖家: {seller.get("nickname", "未知")}",
    ]
    if it.get("description"):
        lines.append(f"描述: {_fmt_desc(it.get("description"))}")
    if it.get("imageUrl"):
        lines.append(f"图片: {it.get("imageUrl")}")
    return "\n".join(lines)
