"""这个文件测假账本怎么检查「用另一种钱付的买卖」，照真账本自己的规矩。
对标明了自己用哪种钱的资产：用别的钱付要有汇率，用自己的钱付不要。
汇率要大于 0。没标明的资产不检查。
有一格没填的牌，照样收下，只是说明币种对不上。
存过的买卖列出来，还带着存时的汇率。
它存在是为了防假账本的检查和真账本不一样。
不然手的测试会对着一个不真的账本通过。数字都是编的。
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.core.proposals import CheckOutcome
from ledger_hand.core.trade_card import card_of
from ledger_hand.ledger.fake_ledger import FakeLedger
from tests.flows import paid_apart_books as books

PAID_IN_EUROS = books.bought("KO", "EUR", (2026, 11, 24, 15, 30), "64", rate="1.0859375")


def _one(ledger: FakeLedger, rate: Decimal | None, quote: str = "EUR") -> tuple[str | None, bool]:
    """这个函数提议一笔 KO 买入，用 `quote` 付钱、带汇率 `rate`，返回错误码和是否通过。"""
    facts = dataclasses.replace(PAID_IN_EUROS, cost_rate=rate, quote=quote, fee_asset=quote)
    (check,) = ledger.propose_add((facts,), "invented").checks
    return check.code, check.outcome is CheckOutcome.PASSED


def test_paid_in_another_money_with_its_rate_is_taken() -> None:
    """KO 标价用美元，改用 EUR 付、带汇率 1.0859375：收下，没有错误码。"""
    assert _one(books.jia(), Decimal("1.0859375")) == (None, True)


def test_paid_in_another_money_with_no_rate_is_turned_down() -> None:
    """KO 标价用美元，改用 EUR 付、没带汇率：拒绝，错误码是 `CURRENCY_MISMATCH`。"""
    assert _one(books.jia(), None) == ("CURRENCY_MISMATCH", False)


def test_paid_in_its_own_money_with_a_rate_is_turned_down() -> None:
    """KO 标价用美元，用美元付却带了汇率 1：拒绝，错误码是 `CURRENCY_MISMATCH`。"""
    assert _one(books.jia(), Decimal("1"), quote="USD") == ("CURRENCY_MISMATCH", False)


def test_a_rate_of_zero_is_turned_down() -> None:
    """KO 用 EUR 付、汇率是 0：拒绝，错误码是 `VALUE_MUST_BE_POSITIVE`。"""
    assert _one(books.jia(), Decimal(0)) == ("VALUE_MUST_BE_POSITIVE", False)


def test_an_asset_whose_own_money_is_not_named_is_not_checked() -> None:
    """账本里没有资产标明自己用哪种钱时，不检查。
    用 EUR 付、没带汇率，收下；用美元付、却带汇率 1.0859375，也收下。
    """
    assert _one(books.ding(), None) == (None, True)
    assert _one(books.ding(), Decimal("1.0859375"), quote="USD") == (None, True)


def test_a_card_with_an_empty_cell_and_no_rate_is_taken_with_the_mismatch_said() -> None:
    """KO 用 EUR 付、没带汇率，而且手续费一格是空的：这张牌被收下，但还没填好。
    问题的错误码是 `CURRENCY_MISMATCH`。
    """
    card = dataclasses.replace(
        card_of(dataclasses.replace(PAID_IN_EUROS, cost_rate=None)), fee=None
    )

    (check,) = books.jia().propose_cards((card,), "invented").checks

    assert check.outcome is CheckOutcome.PASSED and check.ready is False
    assert check.problem is not None and check.problem.code == "CURRENCY_MISMATCH"


def test_a_trade_listed_comes_back_with_the_rate_it_was_sent_with() -> None:
    """账本里 AAPL 那笔用 EUR 付的买卖，列出来时还带着存时的汇率 1.0859。"""
    ledger = books.jia()

    (aapl,) = [
        trade for trade in ledger.list_trades(TradeFilter()).trades if trade.id == "t-aapl-eur"
    ]

    assert aapl.facts.cost_rate == Decimal("1.0859")
