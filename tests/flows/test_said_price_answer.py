"""这个文件测读「一股用它自己的钱定价是多少」这一问的回答。
例子里 KO 用欧元付，问的是一股 KO 值多少美元。
它存在是为了防把「70 一股」读错成别的数，或把读不清的数硬读出一个成交价。数是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.followup import AskSaidPrice
from ledger_hand.core.ledger_table import table_of
from ledger_hand.flows.said_price_asking import read_said_price
from ledger_hand.ledger.demo_euro import DEMO_EURO_ASSETS

EURO = table_of(DEMO_EURO_ASSETS)
assert EURO is not None
KO_IN_USD = AskSaidPrice(money="USD", paid="EUR", asset="KO", unit="share")


@pytest.mark.parametrize("answer", ["70一股", "70 一股", "70每股", "一股70", "70美元一股"])
def test_a_share_price_said_with_a_piece_is_the_price_of_one(answer: str) -> None:
    """「70一股」「70 一股」「70每股」「一股70」「70美元一股」这几种说法，都读成一股 70。"""
    assert read_said_price(answer, KO_IN_USD, EURO).price == Decimal("70")


@pytest.mark.parametrize("answer", ["三千一股", "30万一个", "十一个"])
def test_a_share_price_that_reads_two_ways_is_asked_again(answer: str) -> None:
    """「三千一股」「30万一个」「十一个」都读不出一个成交价：读出的成交价是空。
    说明写着读不成一个大于 0 的美元成交价。
    """
    said = read_said_price(answer, KO_IN_USD, EURO)

    assert said.price is None
    assert said.not_used == f"{answer!r} could not be read as one price above 0 in USD"
