"""Tests of "how this was done" for a question about cash: what the ledger said, as it was.

A question about cash goes the program's own way; the first line says only
that, and the line on the ledger's cash says what came of asking it: read
and laid out, read but not laid out for a deposit or a withdrawal asked,
read and none there, no tool, or not asked. Asked beside a table of
holdings or of sums, or for the model's words held back, it says only that
the ledger has the tool, empty or not. The try-out script says the same
words. The replies themselves do not change. A scripted model stands in;
every figure is invented.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.flows.cash_answers import BALANCES_WORDS, NO_CASH_ROWS, NO_DETAIL_WORDS
from ledger_hand.flows.cash_question import CASH_WORDS
from ledger_hand.flows.conversation import Route, Said
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS
from ledger_hand.ports import LedgerError, LedgerErrorKind
from ledger_hand.ui.assistant_how import how_lines
from scripts import try_assistant
from tests.flows.test_cash_balances_examples import calls, k1, said_once, words

WAY = "Way: answered by the program itself: a question about cash"
TOOL = "Cash balances in the ledger: the ledger has a tool for them"
COINS_ONLY = tuple(asset for asset in INVENTED_ASSETS if asset.kind is not AssetKind.CASH)


def no_cash() -> FakeLedger:
    """A ledger with the tool for cash balances and no cash money at all."""
    return FakeLedger(assets=COINS_ONLY, trades=(), cash={})


def cash_line(said: Said) -> str:
    (line,) = [one for one in how_lines(said, 6) if one.startswith("Cash balances in")]
    return line


def test_6a_balances_read_and_laid_out() -> None:
    said = said_once("我还有多少USDT", k1())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger, counted up to 2026-11-24"
    )
    assert said.reply.splitlines()[0] == BALANCES_WORDS.format(day="2026-11-24")


@pytest.mark.parametrize("text", ["我一共入了多少金", "我一共出了多少金"])
def test_6b_a_deposit_or_withdrawal_asked_is_read_and_not_laid_out(text: str) -> None:
    said = said_once(text, k1())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger, not laid out: it gives each "
        "money's balance, not the deposits or withdrawals one by one"
    )
    assert said.reply == NO_DETAIL_WORDS


@pytest.mark.parametrize("text", ["现金余额是多少", "我还有多少USDT"])
def test_6c_no_cash_money_at_all_is_said_to_be_none(text: str) -> None:
    said = said_once(text, no_cash())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == (
        "Cash balances in the ledger: read from the ledger, counted up to 2026-11-24: "
        "it holds no cash money"
    )
    assert said.reply.splitlines()[0] == NO_CASH_ROWS


def test_6d_a_ledger_with_no_tool() -> None:
    said = said_once("我还有多少USDT", FakeLedger())

    assert how_lines(said, 6)[0] == WAY
    assert cash_line(said) == "Cash balances in the ledger: the ledger has no tool for them"
    assert said.reply == CASH_WORDS


def test_6e_a_ledger_that_cannot_be_asked() -> None:
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "LINK_GONE", "The ledger page is gone.")
    said = said_once("我还有多少USDT", FakeLedger(failure=failure, cash={"USDT": Decimal("1")}))

    assert how_lines(said, 6)[0] == WAY
    assert (
        cash_line(said) == "Cash balances in the ledger: the ledger could not be asked (LINK_GONE)"
    )


@pytest.mark.parametrize("ledger", [k1, no_cash], ids=["with cash", "no cash at all"])
def test_f2_holdings_asked_say_only_that_the_ledger_has_the_tool(ledger: object) -> None:
    said = said_once(
        "Which coins and shares am I holding at the moment?",
        ledger(),  # type: ignore[operator]
        tools=[calls("get_positions"), words("Here they are.")],
    )

    assert said.route is Route.MODEL and said.cash is None
    assert how_lines(said, 6)[0] == "Way: the model chose the tools"
    assert cash_line(said) == TOOL


def test_f2b_the_models_cash_figure_held_back_says_only_that_the_ledger_has_the_tool() -> None:
    said = said_once("帮我看看账户", k1(), tools=[words("你账上还有 50 USDT。")])

    assert said.route is Route.MODEL and said.cash is None
    assert cash_line(said) == TOOL


def test_the_script_says_the_pages_words_and_a_money_named_by_its_code_once() -> None:
    euro = Asset(
        id="asset-eur", code="EUR", name="EUR", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE
    )
    ledger = FakeLedger(
        assets=(*INVENTED_ASSETS, euro), cash={"USDT": Decimal("1200.5"), "EUR": Decimal("250")}
    )

    said = said_once("我还有多少EUR", ledger)

    assert try_assistant.cash_lines(said) == [
        "cash balances: read from the ledger, counted up to 2026-11-24",
        "  USDT (Tether): 1200.5 USDT",
        "  USD (US dollar): 0 USD",
        "  EUR: 250 EUR",
    ]


def test_the_script_says_no_cash_money_as_the_page_does() -> None:
    said = said_once("现金余额是多少", no_cash())

    assert try_assistant.cash_lines(said) == [
        "cash balances: read from the ledger, counted up to 2026-11-24: it holds no cash money"
    ]
