"""Tests of how a trade's cells are said: the cells left empty, and a figure with its money."""

from __future__ import annotations

import pytest

from ledger_hand.core.marks import Field
from ledger_hand.flows.cell_words import CELL_WORDS, EMPTY_CELL, cell_names, with_money

# Each of the ledger's names, and the words it is said in (the contract's table, 2026-11-28).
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
    assert cell_names((name,)) == words


def test_every_cell_that_can_carry_a_mark_has_its_words() -> None:
    assert set(CELL_WORDS) == {field.value for field in Field} == set(SAID)


def test_a_name_not_on_the_list_is_said_as_it_is() -> None:
    assert cell_names(("settlementDate",)) == "settlementDate"
    assert cell_names(("fee", "settlementDate")) == "the fee and settlementDate"


def test_two_cells_are_joined_by_and_and_more_by_commas_then_and() -> None:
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
    assert with_money(figure, money) == said
    assert f"{EMPTY_CELL} {EMPTY_CELL}" not in with_money(figure, money)
