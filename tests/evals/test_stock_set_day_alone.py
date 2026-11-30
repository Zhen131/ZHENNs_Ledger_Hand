"""这个文件测股票考题集里「只说了哪一天」的那两句（`K6` 和 `K7`）的标准答案。

只说了哪一天的句子，发出去时也只带那一天；它的标准答案时间就是那一天，写成「YYYY-MM-DD」。
那天只带日期发出去算对；带了几点几分（哪怕是那天的 00:00），或者发成另一天，都算悄悄错。
反过来，标准答案带几点几分的句子，只带日期发出去也算悄悄错。
所有数字都是编的。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from evals.stock_set import SEND, Outcome, Verdict, judge, load_stock_set
from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.trade import Side

ZONE = ZoneInfo("Europe/Budapest")


def sent(day: int, *, date_only: bool, hour: int = 0) -> TradeFacts:
    """造一笔发给账本的买卖：2026 年 11 月某天，2 股 MSFT，成交价 410 USD。

    可以指定是几号、几点，以及是不是只带日期。
    """
    return TradeFacts(
        occurred=datetime(2026, 11, day, hour, 0, tzinfo=ZONE),
        side=Side.BUY,
        asset="MSFT",
        quantity=Decimal("2"),
        price=Decimal("410"),
        total=Decimal("820"),
        quote="USD",
        fee=Decimal("1"),
        fee_asset="USD",
        platform="IBKR",
        note="",
        raw_text="invented",
        zone="Europe/Budapest",
        date_only=date_only,
        cost_rate=None,
    )


def gold_of(identifier: str):  # type: ignore[no-untyped-def]
    """按编号取出股票考题集里那一句的标准答案。"""
    (sentence,) = [one for one in load_stock_set().sentences if one.id == identifier]
    return sentence.gold


def test_k6_and_k7_send_the_trade_with_its_day_alone() -> None:
    """`K6` 和 `K7` 的标准答案都是要发出一笔买卖，时间是 2026-11-23 这一天，不带几点几分。"""
    for identifier in ("K6", "K7"):
        gold = gold_of(identifier)
        assert gold.expect == SEND
        (trade,) = gold.trades
        assert trade.occurred == date(2026, 11, 23)
        assert not isinstance(trade.occurred, datetime)


def test_the_day_alone_on_that_day_is_right() -> None:
    """11 月 23 日、只带日期发出去的买卖，对 `K6` 判对。"""
    outcome = Outcome(sent=(sent(23, date_only=True),))

    assert judge(gold_of("K6"), outcome) is Verdict.RIGHT


def test_a_time_of_day_sent_is_silently_wrong_even_midnight() -> None:
    """11 月 23 日带了几点几分发出去，对 `K6` 判悄悄错，00:00 和 15:00 两种都一样。"""
    for facts in (sent(23, date_only=False), sent(23, date_only=False, hour=15)):
        assert judge(gold_of("K6"), Outcome(sent=(facts,))) is Verdict.SILENTLY_WRONG


def test_another_day_is_silently_wrong() -> None:
    """只带日期但发成 11 月 22 日，对 `K7` 判悄悄错。"""
    assert judge(gold_of("K7"), Outcome(sent=(sent(22, date_only=True),))) is Verdict.SILENTLY_WRONG


def test_a_gold_moment_still_needs_a_time_of_day() -> None:
    """第一句的标准答案带着几点几分，所以只带日期（11 月 24 日）发出去，判悄悄错。"""
    (first, *_) = load_stock_set().sentences
    (trade,) = first.gold.trades
    day_alone = sent(24, date_only=True)

    assert isinstance(trade.occurred, datetime)
    assert judge(first.gold, Outcome(sent=(day_alone,))) is Verdict.SILENTLY_WRONG
