"""这个文件写下账本助手连接的八个工具，并和连接列出的工具对比。

EXPECTED_TOOLS 写下本程序照着造的八个工具名，以及各自必填的字段。
出处是账本 assistant-link/README.md 在 dev@a6ba639 的「八个工具」一节。
SENT_FIELDS 写下账本插头（link_ledger）可能发出的全部字段。
differences 一句一条，说出工具清单哪里和本程序对不上。
对得上要同时满足三条（2026-11-25 定，因为账本把买卖多数字段改成可选）：
1. 八个工具清单里都有。
2. 账本必填的字段本程序都发。
3. 本程序发的字段工具都收。
账本多列的工具、不再必填的字段都不算差别，只是说出来。
第十个工具 list_exchange_rates 由程序自己去问，不在八个之内（2026-11-27 定）。
没有它的旧账本仍算对得上。
这个文件只比较传进来的数据，不启动什么，也不读什么。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

# 工具自己的必填字段用这个键，和买卖里面的字段分开。
TOP = ""

_TRADE_FIELDS = frozenset(
    {"type", "assetId", "quantity", "price", "totalValue", "quoteAssetId", "fee", "feeAssetId"}
)

EXPECTED_TOOLS: Mapping[str, Mapping[str, frozenset[str]]] = MappingProxyType(
    {
        "list_assets": {TOP: frozenset()},
        "list_trades": {TOP: frozenset()},
        "get_period_summary": {TOP: frozenset({"startDate", "endDate"})},
        "get_positions": {TOP: frozenset()},
        "propose_trade_add": {
            TOP: frozenset({"trades"}),
            "trades[]": _TRADE_FIELDS | {"occurredDate"},
        },
        "propose_trade_update": {TOP: frozenset({"tradeId", "trade"}), "trade": _TRADE_FIELDS},
        "propose_trade_delete": {TOP: frozenset({"tradeId"})},
        "get_proposal_status": {TOP: frozenset({"proposalId"})},
    }
)


# 买卖里插头可能发的全部字段，不管是记一笔还是改一笔。
_TRADE_SENT = _TRADE_FIELDS | {
    "costRate",
    "platform",
    "note",
    "occurredDate",
    "occurredTime",
    "occurredTimeZone",
}
_WHO = frozenset({"sourceText", "modelName"})

SENT_FIELDS: Mapping[str, Mapping[str, frozenset[str]]] = MappingProxyType(
    {
        "list_assets": {TOP: frozenset()},
        "list_trades": {TOP: frozenset({"startDate", "endDate", "assetId", "side", "pageToken"})},
        "get_period_summary": {TOP: frozenset({"startDate", "endDate"})},
        "get_positions": {TOP: frozenset()},
        # 牌的开关和标记，只发给列出了它们的账本（2026-11-26 定）。
        "propose_trade_add": {
            TOP: _WHO | {"trades", "allowUnfinished"},
            "trades[]": _TRADE_SENT | {"fieldMarks"},
        },
        "propose_trade_update": {TOP: _WHO | {"tradeId", "trade"}, "trade": _TRADE_SENT},
        "propose_trade_delete": {TOP: _WHO | {"tradeId"}},
        "get_proposal_status": {TOP: frozenset({"proposalId"})},
    }
)


# 账本汇率工具的字段，名字取自账本 dev 1b016ec。
# 本程序发前两个（哪两种钱），再加 endDate 和 pageToken，不发 startDate。
RATE_FIELDS = frozenset(
    {"currencyAssetId", "otherCurrencyAssetId", "startDate", "endDate", "pageToken"}
)
_RATE_TOOL = "list_exchange_rates"


def _nested(schema: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """这个函数返回工具自己的 schema（放在 TOP 下），以及里面每个对象、每个对象列表的 schema。"""
    found: dict[str, Mapping[str, Any]] = {TOP: schema}
    for name, value in (schema.get("properties") or {}).items():
        if not isinstance(value, dict):
            continue
        if value.get("type") == "object":
            found[name] = value
        items = value.get("items")
        if value.get("type") == "array" and isinstance(items, dict):
            found[f"{name}[]"] = items
    return found


def taken_fields(schema: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    """这个函数返回工具输入 schema 收的全部字段：它自己的，和里面嵌套对象的。"""
    return {
        where: frozenset(part.get("properties") or ()) for where, part in _nested(schema).items()
    }


def required_fields(schema: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    """这个函数返回工具输入 schema 里必填的字段：它自己的，和里面嵌套买卖的。

    属性本身是带必填字段的对象，就记在它的名字下。
    属性是这种对象的列表，就记在名字后面加 [] 下。更深的不看。
    """
    found = {TOP: frozenset(schema.get("required") or ())}
    for name, value in (schema.get("properties") or {}).items():
        if not isinstance(value, dict):
            continue
        if value.get("type") == "object" and value.get("required"):
            found[name] = frozenset(value["required"])
        items = value.get("items")
        if value.get("type") == "array" and isinstance(items, dict) and items.get("required"):
            found[f"{name}[]"] = frozenset(items["required"])
    return found


def differences(tools: Sequence[Mapping[str, Any]]) -> list[str]:
    """这个函数返回连接列出的 tools 和 EXPECTED_TOOLS 哪里对不上，一条一句；全对得上就返回空。"""
    names = [str(tool.get("name")) for tool in tools]
    missing = [name for name in EXPECTED_TOOLS if name not in names]
    if missing:
        return [f"the tools {missing} are not among the ledger's {names}"]
    found: list[str] = []
    for tool in tools:
        name = str(tool["name"])
        if name not in EXPECTED_TOOLS:
            continue
        schema = tool.get("inputSchema") or {}
        required, taken = required_fields(schema), taken_fields(schema)
        sent = SENT_FIELDS[name]
        for where in sorted(set(required) | set(sent)):
            place = f"{name}.{where}" if where else name
            not_sent = required.get(where, frozenset()) - sent.get(where, frozenset())
            if not_sent:
                found.append(f"{place} requires {sorted(not_sent)}, which this program never sends")
            not_taken = sent.get(where, frozenset()) - taken.get(where, frozenset())
            if not_taken:
                found.append(f"{place} does not take {sorted(not_taken)}, which this program sends")
    return found


def no_longer_required(tools: Sequence[Mapping[str, Any]]) -> list[str]:
    """这个函数返回 EXPECTED_TOOLS 曾要求、账本现在不要求的字段，只用来说出来。"""
    found: list[str] = []
    for tool in tools:
        name = str(tool.get("name"))
        if name not in EXPECTED_TOOLS:
            continue
        required = required_fields(tool.get("inputSchema") or {})
        for where, fields in EXPECTED_TOOLS[name].items():
            dropped = fields - required.get(where, frozenset())
            if dropped:
                place = f"{name}.{where}" if where else name
                found.append(f"{place}: {', '.join(sorted(dropped))}")
    return found


def unused(tools: Sequence[Mapping[str, Any]]) -> list[str]:
    """这个函数按连接列出的顺序，返回本程序不用的那些工具名。"""
    return [str(tool.get("name")) for tool in tools if tool.get("name") not in EXPECTED_TOOLS]


def rate_tool(tools: Sequence[Mapping[str, Any]]) -> tuple[bool, list[str]]:
    """这个函数说 tools 里有没有账本的汇率工具，以及它哪里和本程序对不上。

    没有这个工具不算差别：这时汇率仍和上一笔同样付法的买卖比，和以前一样。
    有它时，RATE_FIELDS 里它不收的字段、它要求而本程序不发的字段，各算一条差别。
    """
    found = next((tool for tool in tools if tool.get("name") == _RATE_TOOL), None)
    if found is None:
        return False, []
    schema = found.get("inputSchema") or {}
    taken = taken_fields(schema).get(TOP, frozenset())
    required = required_fields(schema).get(TOP, frozenset())
    words: list[str] = []
    not_taken = RATE_FIELDS - taken
    if not_taken:
        words.append(f"{_RATE_TOOL} does not take {sorted(not_taken)}")
    not_sent = required - RATE_FIELDS
    if not_sent:
        words.append(f"{_RATE_TOOL} requires {sorted(not_sent)}, which this program never sends")
    return True, words
