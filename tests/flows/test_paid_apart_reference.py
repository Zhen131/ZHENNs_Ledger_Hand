"""这个文件测用另一种钱付的买卖，它的汇率拿账本里哪一笔来比，差多少算远。
先看这个资产自己用同一种钱付过的买卖；没有，再看别的资产用同一种钱付、也用同一种钱定价的买卖。
两种都没有，就不比，回话里说没比。默认差得超过 10% 算远，设置能改，正好 10% 不算远。
它存在是为了防比错对象，或者差多少才算远记错。句子和数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.core.marks import MarkKind
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.settings import DEFAULT_RATE_GAP_PERCENT
from tests.fakes.routed_model import RoutedModel
from tests.flows import paid_apart_books as books
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_paid_apart_examples import E1, E1_ROW, KO, NO_REFERENCE, RECORD

# 用 100 欧元买 2 股，一股 55 美元：汇率正好是 1.1。
ONE_POINT_ONE = "今天15:30花了100欧元买了2股KO，一股55美元，手续费0"
ONE_POINT_ONE_ROW = KO | {"price": "55美元", "total": "100欧元", "fee": "0"}


def said_with(
    words: str, cells: dict[str, str], ledger: FakeLedger, gap: Decimal = DEFAULT_RATE_GAP_PERCENT
) -> Said:
    """这个函数对账本说一句 `words`，假模型照 `cells` 抄成一笔，汇率差距的界限用 `gap`。
    返回这一句的结果。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words[:6]))],
        extraction=[table(row(**cells))],
    )
    return say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
        rate_gap=gap,
    )


def ko_paid_in_euros(rate: str) -> FakeLedger:
    """这个函数造 `jia` 账本，再加一笔 11 月 1 日用欧元买 KO 的买卖，汇率是 `rate`。"""
    own = ("t-ko-eur", books.bought("KO", "EUR", (2026, 11, 1, 16, 0), "60", rate=rate))
    return books.jia((*books.JIA_TRADES, own))


def _rate_mark(said: Said) -> tuple[str, str]:
    """这个函数取送出的那一张卡上汇率这一格的标记种类和理由。"""
    assert said.recorded is not None
    (card,) = said.recorded.trades
    (mark,) = [mark for mark in card.marks if mark.field == "costRate"]
    return mark.kind, mark.reason or ""


def test_the_assets_own_trade_paid_in_euros_is_the_reference_and_nothing_more_is_asked() -> None:
    """KO 自己有一笔用欧元付的买卖时，汇率就拿它来比，来源是它的买卖编号 `t-ko-eur`。
    账本的买卖清单只查了 1 次。
    """
    ledger = ko_paid_in_euros("1.0859")

    said = said_with(E1, E1_ROW, ledger)

    assert said.recorded is not None
    (marked,) = said.recorded.marked
    assert marked.rate is not None and marked.rate.reference is not None
    assert (marked.rate.reference.trade_id, marked.rate.reference.asset) == ("t-ko-eur", "KO")
    assert ledger.calls.count("list_trades") == 1


def test_another_asset_priced_in_dollars_is_the_reference_after_one_more_call() -> None:
    """KO 自己没有用欧元付的买卖时，拿 AAPL 那笔欧元买卖（`t-aapl-eur`）来比。
    买卖清单查了 2 次，回话里没有「没比」那句话。
    """
    ledger = books.jia()

    said = said_with(E1, E1_ROW, ledger)

    assert said.recorded is not None
    (marked,) = said.recorded.marked
    assert marked.rate is not None and marked.rate.reference is not None
    assert (marked.rate.reference.trade_id, marked.rate.reference.asset) == ("t-aapl-eur", "AAPL")
    assert ledger.calls.count("list_trades") == 2
    assert NO_REFERENCE not in said.reply


def test_with_no_such_trade_nothing_is_compared_and_the_reply_says_so() -> None:
    """账本里没有任何一笔用欧元付的买卖时，汇率不和谁比，回话里说没比。
    汇率那一格的标记还是「算出来的」，不是可疑。
    """
    trades = tuple(pair for pair in books.JIA_TRADES if pair[0] != books.AAPL_EUR[0])

    said = said_with(E1, E1_ROW, books.jia(trades))

    assert NO_REFERENCE in said.reply
    assert _rate_mark(said)[0] == MarkKind.COMPUTED.value


def test_by_default_a_rate_nine_and_a_half_in_a_hundred_away_is_not_far() -> None:
    """这笔汇率是 1.0859375，参照汇率是 1.2，低了约 9.5%，默认界限 10% 下不算远。
    汇率那一格标「算出来的」，回话里没有「离参照远」那句话。
    """
    said = said_with(E1, E1_ROW, ko_paid_in_euros("1.2"))

    assert _rate_mark(said)[0] == MarkKind.COMPUTED.value
    assert "is far from" not in said.reply


def test_with_the_setting_at_five_the_same_rate_is_far() -> None:
    """界限设成 5% 时，同样的汇率 1.0859375 对参照 1.2 就算远。
    汇率标可疑，理由写着离 2026-11-01 那笔欧元买卖的 1.2 远，回话里也说离 1.2 远。
    """
    said = said_with(E1, E1_ROW, ko_paid_in_euros("1.2"), gap=Decimal(5))

    kind, reason = _rate_mark(said)
    assert kind == MarkKind.SUSPICIOUS.value
    assert "1.0859375 is far from 1.2 of the EUR trade on 2026-11-01" in reason
    assert "is far from 1.2" in said.reply


def test_exactly_ten_in_a_hundred_is_not_far() -> None:
    """汇率 1.1、参照汇率 1，正好差 10%，不算远，汇率标「算出来的」。"""
    said = said_with(ONE_POINT_ONE, ONE_POINT_ONE_ROW, ko_paid_in_euros("1"))

    assert said.recorded is not None
    (card,) = said.recorded.trades
    assert card.cost_rate == Decimal("1.1")
    assert _rate_mark(said)[0] == MarkKind.COMPUTED.value


def test_a_little_more_than_ten_in_a_hundred_is_far() -> None:
    """汇率 1.1、参照汇率 0.999，差得略多于 10%，算远，汇率标可疑。"""
    said = said_with(ONE_POINT_ONE, ONE_POINT_ONE_ROW, ko_paid_in_euros("0.999"))

    assert _rate_mark(said)[0] == MarkKind.SUSPICIOUS.value
