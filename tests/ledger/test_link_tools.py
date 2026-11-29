"""这个文件测「八个工具的表」，和怎么拿连接列出的工具清单去跟它比。
表里写下了本程序照着造的八个账本工具，和各自必填的字段。
它存在是为了防账本的工具变了，本程序却没发现。
变法例如改名、少了工具、多了必填字段、不再收本程序发的字段。
也防把账本多列的工具、不再必填的字段，错当成对不上。
最后两条测读 schema 里收哪些字段、哪些必填的两个函数。
"""

from __future__ import annotations

from typing import Any

from ledger_hand.ledger.link_tools import (
    EXPECTED_TOOLS,
    SENT_FIELDS,
    TOP,
    differences,
    no_longer_required,
    required_fields,
    taken_fields,
    unused,
)


def schema_of(name: str) -> dict[str, Any]:
    """这个函数造 `name` 这个工具的 schema。
    它收本程序会发给它的所有字段，必填的字段和表里期待的一样。
    """
    expected, sent = EXPECTED_TOOLS[name], SENT_FIELDS[name]
    properties: dict[str, Any] = {field: {"type": "string"} for field in sent[TOP]}
    for where, fields in sent.items():
        part = {
            "type": "object",
            "properties": {field: {"type": "string"} for field in fields},
            "required": sorted(expected.get(where, frozenset())),
        }
        if where.endswith("[]"):
            properties[where[:-2]] = {"type": "array", "items": part}
        elif where:
            properties[where] = part
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if expected[TOP]:
        schema["required"] = sorted(expected[TOP])
    return schema


def listed() -> list[dict[str, Any]]:
    """这个函数造八个工具的清单，每个工具的 schema 都和表完全一致。"""
    return [{"name": name, "inputSchema": schema_of(name)} for name in EXPECTED_TOOLS]


def test_the_table_names_the_ledgers_eight_tools_in_its_order() -> None:
    """表里的八个工具，名字和顺序和账本的一样：从 `list_assets` 到 `get_proposal_status`。"""
    assert list(EXPECTED_TOOLS) == [
        "list_assets",
        "list_trades",
        "get_period_summary",
        "get_positions",
        "propose_trade_add",
        "propose_trade_update",
        "propose_trade_delete",
        "get_proposal_status",
    ]


def test_a_list_as_expected_has_no_differences() -> None:
    """完全照表造出的清单，和表比没有一条差别。"""
    assert differences(listed()) == []


def test_a_renamed_or_missing_tool_is_a_difference() -> None:
    """第一个工具改名成 `list_coins`，算一条差别；清单里少了 `list_assets`，也算一条。"""
    tools = listed()
    tools[0]["name"] = "list_coins"

    assert len(differences(tools)) == 1
    assert len(differences(listed()[1:])) == 1


def test_a_trade_field_no_longer_required_is_no_difference_and_is_said() -> None:
    """买卖的必填字段缩成只剩 `assetId` 和 `type`：不算差别。
    `no_longer_required` 说出一条 `propose_trade_add.trades[]` 开头的话。
    话里有 `feeAssetId`，没有仍然必填的 `assetId`。
    """
    tools = listed()
    trade = tools[4]["inputSchema"]["properties"]["trades"]["items"]
    trade["required"] = ["assetId", "type"]

    assert differences(tools) == []
    (said,) = no_longer_required(tools)
    assert said.startswith("propose_trade_add.trades[]: ")
    assert "feeAssetId" in said and "assetId," not in said


def test_a_new_required_field_this_program_never_sends_is_a_difference() -> None:
    """`list_assets` 多要求一个本程序从不发的 `ledgerId`：算一条差别，话里点明这一点。"""
    tools = listed()
    tools[0]["inputSchema"]["required"] = ["ledgerId"]

    assert differences(tools) == [
        "list_assets requires ['ledgerId'], which this program never sends"
    ]


def test_a_field_this_program_sends_that_the_tool_no_longer_takes_is_a_difference() -> None:
    """`propose_trade_add` 不再收顶层的 `sourceText`，买卖里也不再收 `note`：
    各算一条差别，一条说顶层，一条说 `trades[]`。
    """
    tools = listed()
    del tools[4]["inputSchema"]["properties"]["sourceText"]
    del tools[4]["inputSchema"]["properties"]["trades"]["items"]["properties"]["note"]

    assert differences(tools) == [
        "propose_trade_add does not take ['sourceText'], which this program sends",
        "propose_trade_add.trades[] does not take ['note'], which this program sends",
    ]


def test_a_tool_this_program_does_not_use_is_no_difference_and_is_named() -> None:
    """清单里多出一个本程序不用的 `get_cash_balances`：不算差别，`unused` 点出它的名字。"""
    tools = [*listed(), {"name": "get_cash_balances", "inputSchema": {"type": "object"}}]

    assert differences(tools) == []
    assert unused(tools) == ["get_cash_balances"]


def test_every_field_the_table_expects_is_one_this_program_sends() -> None:
    """表里期待的每一个必填字段，本程序也都会发出去。"""
    for name, expected in EXPECTED_TOOLS.items():
        for where, fields in expected.items():
            assert fields <= SENT_FIELDS[name][where], (name, where)


def test_taken_fields_reads_the_top_and_one_level_down() -> None:
    """`taken_fields` 读顶层和往下一层：顶层收 a、c，对象 a 里收 b，数组 c 的元素里收 d。"""
    schema = {
        "properties": {
            "a": {"type": "object", "properties": {"b": {}}},
            "c": {"type": "array", "items": {"type": "object", "properties": {"d": {}}}},
        },
    }

    assert taken_fields(schema) == {
        TOP: frozenset({"a", "c"}),
        "a": frozenset({"b"}),
        "c[]": frozenset({"d"}),
    }


def test_required_fields_reads_the_top_and_one_level_down() -> None:
    """`required_fields` 读顶层和往下一层：顶层必填 a，对象 a 里必填 b，数组 c 的元素里必填 d。
    没有必填字段的 e 不出现。
    """
    schema = {
        "required": ["a"],
        "properties": {
            "a": {"type": "object", "required": ["b"]},
            "c": {"type": "array", "items": {"type": "object", "required": ["d"]}},
            "e": {"type": "string"},
        },
    }

    assert required_fields(schema) == {
        TOP: frozenset({"a"}),
        "a": frozenset({"b"}),
        "c[]": frozenset({"d"}),
    }
