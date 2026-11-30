"""这个文件测买卖卡上每个空格怎么说，以及一个数字和它的货币怎么连着说。
它存在是为了防账本里的格名和「none none」这样的话直接露给用户看。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.marks import Field
from ledger_hand.flows.cell_words import CELL_WORDS, EMPTY_CELL, cell_names, with_money

# 账本的每个格名，和它说出来的词（照 2026-11-28 定下的那张表）。
SAID = {
    "occurredDate": "the day",
    "occurredTime": "the time of day",
    "occurredTimeZone": "the time zone",
    "type": "the side",
    "assetId": "the asset",
    "quantity": "the quantity",
    "price": "the price",
    "totalValue": "the total",
    "quoteAssetId": "the money used",
    "fee": "the fee",
    "feeAssetId": "the fee's money",
    "costRate": "the rate",
    "platform": "the platform",
    "note": "the note",
}


@pytest.mark.parametrize(("name", "words"), sorted(SAID.items()))
def test_each_cell_the_ledger_names_is_said_in_the_cards_words(name: str, words: str) -> None:
    """账本里的 14 个格名，每个都说成卡上用的词。例如 `fee` 说成「the fee」，
    `feeAssetId` 说成「the fee's money」。
    """
    assert cell_names((name,)) == words


def test_every_cell_that_can_carry_a_mark_has_its_words() -> None:
    """能被标记的每个格都有对应的说法。
    说法表里的格名、标记用的格名和上面那张表，三者是同一批 14 个。"""
    assert set(CELL_WORDS) == {field.value for field in Field} == set(SAID)


def test_a_name_not_on_the_list_is_said_as_it_is() -> None:
    """表里没有的格名（这里是 `settlementDate`）原样说出来。
    和 `fee` 连着说时是「the fee and settlementDate」。
    """
    assert cell_names(("settlementDate",)) == "settlementDate"
    assert cell_names(("fee", "settlementDate")) == "the fee and settlementDate"


def test_two_cells_are_joined_by_and_and_more_by_commas_then_and() -> None:
    """两个格用 and 连。四个格时前面用逗号，最后一个前面用 and。没有格时是空串。"""
    assert cell_names(("fee", "feeAssetId")) == "the fee and the fee's money"
    assert cell_names(("price", "totalValue")) == "the price and the total"
    assert (
        cell_names(("occurredDate", "quantity", "fee", "feeAssetId"))
        == "the day, the quantity, the fee and the fee's money"
    )
    assert cell_names(()) == ""


@pytest.mark.parametrize(
    ("figure", "money", "said"),
    [
        ("0", "USD", "0 USD"),
        ("2,650", "USDT", "2,650 USDT"),
        (None, None, "none"),
        ("1", None, "1 (money: none)"),
        (None, "USD", "none (USD)"),
        (None, "", "none"),
        ("1", "", "1 (money: none)"),
    ],
)
def test_a_figure_and_its_money_are_said_once_each_and_none_never_twice(
    figure: str | None, money: str | None, said: str
) -> None:
    """数字和货币连着说，例如「2,650 USDT」。数字缺货币说成「1 (money: none)」，
    货币缺数字说成「none (USD)」。两样都空只说一个「none」，不会说成两遍。
    这里共 7 组，货币是空串和 `None` 一样处理。
    """
    assert with_money(figure, money) == said
    assert f"{EMPTY_CELL} {EMPTY_CELL}" not in with_money(figure, money)
