"""这个文件测记买卖时，说「假定了一种钱」的那一行，用在含糊的钱词上。
只有格子里是含糊的词（「美金」「刀」）时才假定钱。
所以那一行说：你说的钱可能是 USDT，也可能是美元；不会说成「没说是哪种钱」（2026-11-28）。
假定出来的钱、标记和送出的内容都和以前一样。
手续费的词、而成交价没说是哪种钱时，不再假定；那部分在 `test_fee_money_follows_the_trade` 里测。
账本和句子用的是资产自己的币种那组示例（`test_own_money_examples`）。
INTC 上次用 USD 买，KO 上次用 EUR 买、自己用 USD 定价。
假模型代替真模型，数都是编的。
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
    ],
)
def test_a_money_guessed_from_the_last_trade_says_the_word_may_be_either(
    price: str, fee: str, line: str
) -> None:
    """买 3 股 INTC，一股「30美金」，手续费写 0 或「1美金」两种：成交价的钱假定成 USD。
    依据是 INTC 上一笔买卖；两种情况记下的手续费的钱都是 USD，写「1美金」时那一行还提手续费。
    回话里写明这个词可能指 USDT 或美元。
    """
    said = talk(
        f"今天15:30买了3股INTC，一股{price}，手续费{fee}", INTC | {"price": price, "fee": fee}
    )

    card = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assert line in said.reply.splitlines()
    assert "no currency was said" not in said.reply
    guessed = mark_on(said, Field.QUOTE_ASSET_ID)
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
    ],
)
def test_a_money_guessed_from_the_asset_s_own_currency_says_the_word_may_be_either(
    price: str, fee: str, line: str
) -> None:
    """买 3 股 KO，一股「70美金」，手续费写 0 或「1美金」两种。
    钱假定成 USD，依据是 KO 自己用的币种。
    回话里写明这个词可能指 USDT 或美元；手续费是「1美金」时，手续费的钱也标假定。
    """
    said = talk(f"今天15:30买了3股KO，一股{price}，手续费{fee}", KO | {"price": price, "fee": fee})

    card = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assert line in said.reply.splitlines()
    assert "no currency was said" not in said.reply
    assumed_from_own(said, Field.QUOTE_ASSET_ID, "USD", "KO", "EUR")
    if fee == "1美金":
        assumed_from_own(said, Field.FEE_ASSET_ID, "USD", "KO", "EUR")


def test_a_money_said_outright_has_no_line_of_a_guess() -> None:
    """成交价「70美元」、手续费「1美元」，钱说得明白：记成 USD，回话里没有假定钱的那一行。"""
    said = talk(
        "今天15:30买了3股KO，一股70美元，手续费1美元", KO | {"price": "70美元", "fee": "1美元"}
    )

    card = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assert "may mean USDT or the US dollar" not in said.reply
    assert "This is a guess" not in said.reply
