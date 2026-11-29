"""这个文件测「账本的汇率工具，怎么在工具清单里检查」。
这个工具随账本的 dev 提交 1b016ec 而来，更旧的账本没有它，仍然算对得上。
下面的 schema 是照账本的 `assistant-link/README.md` 写的，数据都是编的。
它存在是为了防两种出错。
一是没有这个工具的旧账本被误报，二是有这个工具、字段对不上却没人说。
"""

from __future__ import annotations

from typing import Any

from ledger_hand.ledger.link_tools import EXPECTED_TOOLS, RATE_FIELDS, differences, rate_tool

NULLABLE = {"type": ["string", "null"]}
RATES = {
    "name": "list_exchange_rates",
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {name: NULLABLE for name in sorted(RATE_FIELDS)},
    },
}


def test_a_ledger_without_the_tool_fits_and_says_so() -> None:
    """清单里没有汇率工具：对得上，答「没有这个工具」，没有差别。"""
    assert rate_tool([{"name": "list_assets"}]) == (False, [])


def test_the_tool_with_its_five_fields_fits() -> None:
    """汇率工具收齐五个字段、没有多余的必填：对得上，没有差别。"""
    assert rate_tool([RATES]) == (True, [])


def test_a_field_it_does_not_take_or_one_it_requires_is_a_difference() -> None:
    """汇率工具只收 `currencyAssetId`、`startDate`，还要求一个本程序不发的 `currencyCode`。
    说有这个工具，并给出两条差别：一条是不收另外三个字段，一条是多要求 `currencyCode`。
    """
    schema: dict[str, Any] = {
        "type": "object",
        "required": ["currencyCode"],
        "properties": {name: NULLABLE for name in ("currencyAssetId", "startDate")},
    }

    has, found = rate_tool([{"name": "list_exchange_rates", "inputSchema": schema}])

    assert has
    assert found == [
        "list_exchange_rates does not take ['endDate', 'otherCurrencyAssetId', 'pageToken']",
        "list_exchange_rates requires ['currencyCode'], which this program never sends",
    ]


def test_it_is_not_one_of_the_tools_every_ledger_must_list() -> None:
    """汇率工具不在「每个账本都必须列出」的八个工具之内，空清单的差别里也不提它。"""
    assert "list_exchange_rates" not in EXPECTED_TOOLS
    assert "list_exchange_rates" not in str(differences([]))
