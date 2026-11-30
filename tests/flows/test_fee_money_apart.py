"""这个文件测一种标记：手续费用一种钱，买卖却记成用另一种钱付的。
例如花了 128 欧元买 2 股 KO，换汇费 0.19 欧元，模型把合 139 美元抄成了成交金额。
这时买卖按 USD 记，手续费却是 EUR。程序不改也不追问，只把手续费的钱标为可疑，回复里说明。
手续费用所买的资产、手续费的钱是空的、欧元买欧元付手续费，这几种都不标。
2026-11-26 定。用的是假模型，句子和数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.marks import (
    Field,
    FieldMark,
    MarkKind,
    TradeMarks,
    fee_money_mark,
    with_mark,
)
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.conversation import Said
from tests.flows import paid_apart_books as books
from tests.flows.test_paid_apart_examples import E1, E1_ROW, KO, one, sent

FEE_MARK = (
    "the fee's money is marked suspicious: the fee is in EUR, but this trade is recorded as paid "
    "in USD"
)
DOLLARS_COPIED = KO | {"price": "69.5美元", "total": "139美元", "fee": "0.19欧元"}


def _fee_mark(card: TradeCard) -> tuple[str, str]:
    """这个函数取出卡片上手续费币种那一格的标记，返回种类和理由。"""
    (mark,) = [mark for mark in card.marks if mark.field == "feeAssetId"]
    return mark.kind, mark.reason or ""


def _only_marked(said: Said) -> TradeCard:
    """这个函数检查回应只发出一张卡：USD 买，手续费 0.19 EUR，成交价 69.5，成交金额 139。
    再检查手续费币种的可疑标记，理由和回复里的说明都对，最后返回这张卡。
    """
    (card,) = sent(said)
    assert (card.quote, card.fee_asset, card.fee) == ("USD", "EUR", Decimal("0.19"))
    assert (card.price, card.total, card.cost_rate) == (Decimal("69.5"), Decimal(139), None)
    kind, reason = _fee_mark(card)
    assert kind == MarkKind.SUSPICIOUS.value
    assert reason == (
        "the fee is in EUR, but this trade is recorded as paid in USD; "
        "check which money you paid in"
    )
    assert FEE_MARK in said.reply
    return card


@pytest.mark.parametrize(
    ("said", "cells"),
    [
        ("今天15:30花了128欧元买了2股KO，合139美元，一股69.5美元，换汇费0.19欧元", DOLLARS_COPIED),
        (
            "今天15:30买了2股KO，一股69.5美元，一共139美元，实际付了128欧元，换汇费0.19欧元",
            DOLLARS_COPIED,
        ),
        (
            "今天15:30花了128欧元（约139美元）买了2股KO，一股69.5美元，换汇费0.19欧元",
            KO | {"price": "69.5美元", "fee": "0.19欧元"},
        ),
    ],
    ids=["dollars-after-euros", "euros-said-last", "dollars-in-brackets"],
)
def test_the_three_ways_of_saying_both_totals_mark_the_fees_money_and_change_nothing(
    said: str, cells: dict[str, str]
) -> None:
    """128 欧元和 139 美元有三种说法：欧元在前，美元在前，欧元后括号写美元。
    三种都应该按 USD 发出，成交价 69.5、成交金额 139，手续费 0.19 EUR 标为可疑。
    除了手续费币种，至多还有成交金额一格有标记。
    """
    card = _only_marked(one(said, cells, books.jia()))

    others = {mark.field for mark in card.marks} - {"feeAssetId"}
    # 没抄美元的那种说法里，成交金额是程序算出来的，所以允许多一个它的标记。
    assert others <= {"totalValue"}


def test_a_fee_in_usdt_on_a_trade_paid_in_dollars_is_marked() -> None:
    """买 2 股 KO，每股 69.5 美元，手续费 0.5 USDT。
    应该按 USD 发出，手续费币种 USDT 标为可疑，回复里说明这一点。
    """
    said = one(
        "今天15:30买了2股KO，一股69.5美元，手续费0.5 USDT",
        KO | {"price": "69.5美元", "fee": "0.5 USDT"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USDT")
    assert _fee_mark(card)[0] == MarkKind.SUSPICIOUS.value
    assert "the fee is in USDT, but this trade is recorded as paid in USD" in said.reply


def test_a_fee_taken_in_the_coin_bought_is_not_marked() -> None:
    """买 0.01 BTC，成交价 98000 USDT，手续费 0.00001 BTC。
    手续费用的是所买的币，应该发出，手续费币种 BTC，不标可疑。
    """
    said = one(
        "今天上午10点买了0.01个BTC，价格98000 USDT，手续费0.00001 BTC",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.01个BTC",
            "price": "98000 USDT",
            "fee": "0.00001 BTC",
            "time": "今天上午10点",
        },
        books.jia(),
    )

    (card,) = sent(said)
    assert card.fee_asset == "BTC"
    assert all(mark.field != "feeAssetId" for mark in card.marks)


def test_a_fee_whose_money_is_empty_is_not_marked() -> None:
    """买 2 股 KO，每股 69.5 美元，没说手续费。
    应该发出，手续费币种为空，手续费币种那一格没有标记。
    """
    said = one(
        "今天15:30买了2股KO，一股69.5美元",
        KO | {"price": "69.5美元"},
        books.jia(),
    )

    (card,) = sent(said)
    assert card.fee_asset is None
    assert all(mark.field != "feeAssetId" for mark in card.marks)


def test_a_trade_paid_in_euros_with_its_fx_fee_in_euros_is_not_marked_more() -> None:
    """128 欧元买 2 股 KO，换汇费 0.19 欧元。
    买卖和手续费都是 EUR，应该发出，手续费币种不标可疑，回复里也没有这句说明。
    """
    said = one(E1, E1_ROW, books.jia())

    (card,) = sent(said)
    assert (card.quote, card.fee_asset) == ("EUR", "EUR")
    assert all(mark.field != "feeAssetId" for mark in card.marks)
    assert "the fee's money is marked suspicious" not in said.reply


def test_an_assumed_fee_money_marked_too_keeps_one_suspicious_mark_with_both_reasons() -> None:
    """手续费币种已有一个「按上一笔推断」的标记，又要加上手续费 EUR、买卖 USD 的可疑标记。
    应该合成一个可疑标记，理由里两句都有。
    """
    assumed = FieldMark(Field.FEE_ASSET_ID, MarkKind.INFERRED, "assumed from the last KO trade")

    marks = with_mark(TradeMarks(marks=(assumed,)), fee_money_mark("EUR", "USD"))

    (mark,) = marks.marks
    assert mark.kind is MarkKind.SUSPICIOUS
    assert mark.reason == (
        "assumed from the last KO trade; the fee is in EUR, but this trade is recorded as paid "
        "in USD; check which money you paid in"
    )
