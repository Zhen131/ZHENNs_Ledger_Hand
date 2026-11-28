"""Tests of how a price cell is read: "a piece" before or after the price of one.

``read_price_cell`` is tested straight, with the unit words and counters a
row is read with, and then through ``extract`` with the scripted model.
Every passage and reply is invented.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.numbers import Doubt, NotANumber, Recognised, Unsure
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.row_draft import read_price_cell
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS
from tests.extraction.scripted_runs import row, run, table

_EURO = table_of(DEMO_EURO_ASSETS)
assert _EURO is not None
# The demo ledger's asset table with a euro: shares, "股" a counter, and moneys.
EURO: AssetTable = _EURO


def read(text: str, assets: AssetTable = BUILT_IN_ASSETS) -> object:
    """``read_price_cell`` with the unit words and counters of a row of ``assets``."""
    units = (*assets.extra_units, *assets.money_units)
    return read_price_cell(text, units, tuple(assets.extra_units)).reading


@pytest.mark.parametrize(
    ("text", "assets", "value", "unit"),
    [
        ("一个65000", BUILT_IN_ASSETS, "65000", None),
        ("65000一个", BUILT_IN_ASSETS, "65000", None),
        ("412.5美元一股", EURO, "412.5", "美元"),
        ("一股70.5美元", EURO, "70.5", "美元"),
        ("每股69.5美元", EURO, "69.5", "美元"),
        ("2650 USDT一个", BUILT_IN_ASSETS, "2650", "USDT"),
        ("412.5 USD each", EURO, "412.5", "USD"),
        ("0.5一个", BUILT_IN_ASSETS, "0.5", None),
        ("六万五一个", BUILT_IN_ASSETS, "65000", None),
    ],
)
def test_a_price_said_with_a_piece_is_read_as_the_price_of_one(
    text: str, assets: AssetTable, value: str, unit: str | None
) -> None:
    assert read(text, assets) == Recognised(Decimal(value), unit)


@pytest.mark.parametrize(
    ("text", "assets"),
    [
        ("30万一个", BUILT_IN_ASSETS),
        ("两万一个", BUILT_IN_ASSETS),
        ("一万一个", BUILT_IN_ASSETS),
        ("一千一个", BUILT_IN_ASSETS),
        ("三千一个", BUILT_IN_ASSETS),
        ("十一个", BUILT_IN_ASSETS),
        ("一百一十一个", BUILT_IN_ASSETS),
        ("一百一十一股", EURO),
    ],
)
def test_a_price_that_reads_two_ways_is_not_read_either_way(text: str, assets: AssetTable) -> None:
    assert read(text, assets) == Unsure(Doubt.UNCLEAR_WORDING)


@pytest.mark.parametrize("text", ["一个", "一 个", "一个ETH", "一个65000一个"])
def test_a_piece_with_no_price_beside_it_is_not_a_price(text: str) -> None:
    assert read(text) == NotANumber()


def test_a_piece_beside_an_approximate_price_keeps_the_readers_reason() -> None:
    assert read("一个65000左右") == Unsure(Doubt.APPROXIMATE)


@pytest.mark.parametrize(
    ("text", "assets", "value", "unit"),
    [
        ("30万一", BUILT_IN_ASSETS, "301000", None),
        ("三千一", BUILT_IN_ASSETS, "3100", None),
        ("一", BUILT_IN_ASSETS, "1", None),
        ("一万", BUILT_IN_ASSETS, "10000", None),
        ("1个", BUILT_IN_ASSETS, "1", "个"),
        ("1 share", EURO, "1", "share"),
    ],
)
def test_a_price_without_a_piece_is_read_as_before(
    text: str, assets: AssetTable, value: str, unit: str | None
) -> None:
    assert read(text, assets) == Recognised(Decimal(value), unit)


def test_a_coin_name_is_no_counter_for_a_price() -> None:
    units = ("BTC",)

    assert read_price_cell("一BTC", units).reading == Recognised(Decimal("1"), "BTC")


def test_where_the_price_was_read_from_leaves_the_a_piece_out() -> None:
    assert (read_price_cell("一个65000").start, read_price_cell("一个65000").end) == (2, 7)
    assert (read_price_cell("65000").start, read_price_cell("65000").end) == (0, 5)


# --- through extract ------------------------------------------------------------


def extracted(passage: str, cells: dict[str, str], assets: AssetTable) -> Extracted:
    result, _ = run(passage, table(cells), assets=assets)
    assert isinstance(result, Extracted)
    return result


def issue_kinds(result: Extracted) -> list[IssueKind]:
    return [issue.kind for issue in result.issues if issue.field is Field.PRICE]


def test_a_copied_price_with_a_piece_fills_the_price_and_its_money() -> None:
    passage = "2026年9月24号15点30分在IBKR买了2股KO，一股70.5美元"
    cells = row(side="buy", coin="KO", quantity="2股", price="一股70.5美元")

    result = extracted(passage, cells, EURO)

    assert result.drafts[0].price == Decimal("70.5")
    assert result.drafts[0].quote == "美元"
    assert issue_kinds(result) == []


def test_a_copied_price_that_reads_two_ways_is_left_empty_and_its_number_named() -> None:
    passage = "买了0.1个BTC，30万一个"
    cells = row(side="buy", coin="BTC", quantity="0.1个BTC", price="30万一个")

    result = extracted(passage, cells, BUILT_IN_ASSETS)

    assert result.drafts[0].price is None
    assert issue_kinds(result) == [IssueKind.NUMBER_UNSURE]
    left = [issue.numbers for issue in result.issues if issue.kind is IssueKind.NUMBERS_LEFT_OVER]
    assert left == [("30万一",)]


def test_the_three_numbers_said_are_kept_when_the_price_had_a_piece() -> None:
    passage = "2026年9月20号11点在Binance买了0.1个BTC，一个65000，一共6000 USDT，手续费5 USDT"
    cells = row(
        side="buy",
        coin="BTC",
        quantity="0.1个BTC",
        price="一个65000",
        total="6000 USDT",
        fee="5 USDT",
        time="2026年9月20号11点",
        platform="Binance",
    )

    draft = extracted(passage, cells, EURO).drafts[0]

    assert (draft.quantity, draft.price, draft.total) == (
        Decimal("0.1"),
        Decimal("65000"),
        Decimal("6000"),
    )


def test_a_quantity_cell_is_not_read_as_a_price() -> None:
    passage = "买了一个BTC，价格65000"
    cells = row(side="buy", coin="BTC", quantity="一个BTC", price="65000")

    assert extracted(passage, cells, BUILT_IN_ASSETS).drafts[0].quantity == Decimal("1")
