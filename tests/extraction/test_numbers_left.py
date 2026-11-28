"""Tests of the numbers left over: which numbers of a passage no trade used.

Each test plays one reply of the model with the scripted model and reads the
one issue that lists the numbers no trade used. Every passage and reply is
invented.
"""

from __future__ import annotations

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.ledger_table import table_of
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS
from tests.extraction.scripted_runs import row, run, table

_EURO = table_of(DEMO_EURO_ASSETS)
assert _EURO is not None
# The demo ledger's asset table with a euro: shares, "股" a counter, and moneys.
EURO: AssetTable = _EURO


def left(
    passage: str, *rows: dict[str, str], assets: AssetTable = BUILT_IN_ASSETS
) -> tuple[str, ...]:
    """The numbers of ``passage`` no trade used, when the model hands back ``rows``."""
    result, _ = run(passage, table(*rows), assets=assets)
    assert isinstance(result, Extracted)
    found = [issue.numbers for issue in result.issues if issue.kind is IssueKind.NUMBERS_LEFT_OVER]
    assert len(found) <= 1
    return tuple(found[0]) if found else ()


# --- a quantity, price or total that is not read uses none of its numbers ----


@pytest.mark.parametrize(
    ("passage", "cells", "expected"),
    [
        ("大概 9 点多买了 1,5 个 ETH", {"quantity": "1,5 个 ETH", "time": "大概 9 点多"}, ("1,5",)),
        ("买了0.1个BTC，价格65000左右", {"quantity": "0.1个BTC", "price": "65000左右"}, ("65000",)),
        ("买了0.1个BTC，总共6000多", {"quantity": "0.1个BTC", "total": "6000多"}, ("6000",)),
    ],
)
def test_the_numbers_of_an_unread_quantity_price_or_total_are_left_over(
    passage: str, cells: dict[str, str], expected: tuple[str, ...]
) -> None:
    coin = "ETH" if "ETH" in passage else "BTC"
    assert left(passage, row(side="buy", coin=coin, **cells)) == expected


def test_a_total_said_in_two_moneys_and_not_read_leaves_both_amounts() -> None:
    passage = "2026年9月20号15点30分在IBKR花了128欧元（约139美元）买了2股KO，价格69.5美元"
    cells = row(
        side="buy",
        coin="KO",
        quantity="2股",
        price="69.5美元",
        total="128欧元（约139美元）",
        time="2026年9月20号15点30分",
        platform="IBKR",
    )

    assert left(passage, cells, assets=EURO) == ("128", "139")


@pytest.mark.parametrize("fee", ["1块多", "零手续费"])
def test_the_numbers_of_an_unread_fee_still_count_as_used(fee: str) -> None:
    passage = f"买了0.1个BTC，价格65000，{'手续费1块多' if fee == '1块多' else fee}"
    cells = row(side="buy", coin="BTC", quantity="0.1个BTC", price="65000", fee=fee)

    assert left(passage, cells) == ()


def test_the_numbers_of_an_unread_time_still_count_as_used() -> None:
    passage = "大概 9 点多买了 0.5 个 ETH"
    cells = row(side="buy", coin="ETH", quantity="0.5 个 ETH", time="大概 9 点多")

    assert left(passage, cells) == ()
