"""Tests of the line that says a money was guessed for a vague word, recording a trade.

A money is guessed only for a cell that holds a vague word ("美金", "刀"),
so the line says the money said may mean USDT or the US dollar, never that
no money was said (2026-11-28). The money guessed, the marks and what is
sent stay as they were. The ledger and the sentences are those of the
examples of the asset's own currency (``test_own_money_examples``): INTC
last bought in USD, KO last bought in EUR and itself priced in USD. A
scripted model stands in for every call; every figure is invented.
"""

from __future__ import annotations

import pytest

from ledger_hand.core.marks import Field, MarkKind
from tests.flows.test_own_money_examples import assumed_from_own, mark_on, sent, talk

INTC = {"side": "buy", "coin": "INTC", "quantity": "3股", "time": "今天15:30"}
KO = {"side": "buy", "coin": "KO", "quantity": "3股", "time": "今天15:30"}
LAST = "the currency of the last INTC trade in the ledger"
OWN = "KO's own currency in the ledger (its last trade used EUR)"
GUESS = "This is a guess; check it before you confirm."


@pytest.mark.parametrize(
    ("price", "fee", "line"),
    [
        (
            "30美金",
            "0",
            "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in "
            f"USD, {LAST}. {GUESS}",
        ),
        (
            "30美金",
            "1美金",
            "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in "
            f"USD and its fee is taken in USD, {LAST}. {GUESS}",
        ),
        (
            "30",
            "1美金",
            "Trade 1: the money you said for the fee may mean USDT or the US dollar, so it is "
            f"taken in USD, {LAST}. {GUESS}",
        ),
    ],
)
def test_a_money_guessed_from_the_last_trade_says_the_word_may_be_either(
    price: str, fee: str, line: str
) -> None:
    said = talk(
        f"今天15:30买了3股INTC，一股{price}，手续费{fee}", INTC | {"price": price, "fee": fee}
    )

    card = sent(said)
    # A price said with no money leaves the money used empty; only the fee's is guessed.
    assert card.quote == ("USD" if price == "30美金" else None)
    assert card.fee_asset == "USD"
    assert line in said.reply.splitlines()
    assert "no currency was said" not in said.reply
    guessed = mark_on(said, Field.QUOTE_ASSET_ID if price == "30美金" else Field.FEE_ASSET_ID)
    assert guessed is not None and guessed.kind is MarkKind.INFERRED


@pytest.mark.parametrize(
    ("price", "fee", "line"),
    [
        (
            "70美金",
            "0",
            "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in "
            f"USD, {OWN}. {GUESS}",
        ),
        (
            "70美金",
            "1美金",
            "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in "
            f"USD and its fee is taken in USD, {OWN}. {GUESS}",
        ),
        (
            "70",
            "1美金",
            "Trade 1: the money you said for the fee may mean USDT or the US dollar, so it is "
            f"taken in USD, {OWN}. {GUESS}",
        ),
    ],
)
def test_a_money_guessed_from_the_asset_s_own_currency_says_the_word_may_be_either(
    price: str, fee: str, line: str
) -> None:
    said = talk(f"今天15:30买了3股KO，一股{price}，手续费{fee}", KO | {"price": price, "fee": fee})

    card = sent(said)
    assert card.quote == ("USD" if price == "70美金" else None)
    assert card.fee_asset == "USD"
    assert line in said.reply.splitlines()
    assert "no currency was said" not in said.reply
    if price == "70美金":
        assumed_from_own(said, Field.QUOTE_ASSET_ID, "USD", "KO", "EUR")
    if fee == "1美金":
        assumed_from_own(said, Field.FEE_ASSET_ID, "USD", "KO", "EUR")


def test_a_money_said_outright_has_no_line_of_a_guess() -> None:
    said = talk(
        "今天15:30买了3股KO，一股70美元，手续费1美元", KO | {"price": "70美元", "fee": "1美元"}
    )

    card = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assert "may mean USDT or the US dollar" not in said.reply
    assert "This is a guess" not in said.reply
