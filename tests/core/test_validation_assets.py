"""这个文件测检查草稿时，用测试专用的资产表（不是程序自带的那张）会怎样。
那张表有两种能计价的钱、一种不能，还有一只股票，没见过的资产一律拒绝。
用它时，检查要说清一笔买卖用哪种钱计价，没说清就问，表里没有的就拒绝。
用程序自带的表时，只有别的表才有的那几种问题，不论怎么说都不出现。
它存在是为了防以后换资产表时，钱或资产被认错。所有买卖都是编的。
"""

from __future__ import annotations

import dataclasses
import itertools
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.coins import USDT_WORDS
from ledger_hand.core.followup import AskCell, Cell, next_follow_up
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import DraftProblems, Missing, Violation, check_draft
from tests.core.two_moneys import TWO_MONEYS

BUDAPEST = "Europe/Budapest"
NOW = datetime(2026, 10, 4, 12, 0, tzinfo=ZoneInfo(BUDAPEST))
MORNING = OccurredTime(
    datetime(2026, 10, 4, 9, 40, tzinfo=ZoneInfo(BUDAPEST)), TimePrecision.MINUTE, BUDAPEST
)
# 只有程序自带以外的资产表才会出现的几种问题。
NEW_PROBLEMS: frozenset[Missing | Violation] = frozenset(
    {
        Missing.QUOTE,
        Violation.COIN_IS_PRICING_MONEY,
        Violation.QUOTE_CANNOT_PRICE,
        Violation.ASSET_NOT_IN_LEDGER,
        Violation.FEE_ASSET_NOT_IN_LEDGER,
    }
)


def share(**changes: object) -> TradeDraft:
    """这个函数造一份草稿：买 2 股微软，成交价 400 USD，手续费 1 USD，用测试表检查没毛病。
    `changes` 里的项再覆盖。"""
    draft = TradeDraft(
        side=Side.BUY,
        coin="微软",
        quantity=Decimal("2"),
        price=Decimal("400"),
        quote="USD",
        fee=Decimal("1"),
        fee_coin="$",
        occurred=MORNING,
        raw_text="买了 2 股微软，400 美元一股，手续费 1 美元",
    )
    return dataclasses.replace(draft, **changes)  # type: ignore[arg-type]


def record_of(outcome: TradeRecord | DraftProblems) -> TradeRecord:
    """这个函数要求检查结果是一笔记录，并把它返回。"""
    assert isinstance(outcome, TradeRecord), outcome
    return outcome


def problems_of(outcome: TradeRecord | DraftProblems) -> DraftProblems:
    """这个函数要求检查结果是问题清单，并把它返回。"""
    assert isinstance(outcome, DraftProblems), outcome
    return outcome


def check(draft: TradeDraft) -> TradeRecord | DraftProblems:
    """这个函数用测试专用的资产表检查草稿。"""
    return check_draft(draft, TWO_MONEYS, NOW)


# --- 用哪种钱计价 -----------------------------------------------------------


def test_a_share_priced_in_usd_is_recorded_priced_in_usd() -> None:
    """用 USD 计价买 2 股微软，成交价 400，记成币种 MSFT、计价的钱 USD、手续费币种 USD，
    成交金额 800。"""
    built = record_of(check(share()))

    assert (built.coin, built.quote, built.fee_coin) == ("MSFT", "USD", "USD")
    assert built.total == Decimal("800")


def test_a_fee_of_zero_is_recorded_in_the_money_the_trade_is_priced_in() -> None:
    """手续费是 0、又没说币种时，记成这笔买卖计价的那种钱：用 USD 计价记 USD，说「U」
    计价记 USDT。"""
    assert record_of(check(share(fee=Decimal("0"), fee_coin=None))).fee_coin == "USD"
    assert record_of(check(share(quote="U", fee=Decimal("0")))).fee_coin == "USDT"


@pytest.mark.parametrize("quote", [None, "", "  ", "刀"])
def test_no_money_said_or_one_both_moneys_go_by_asks_which(quote: str | None) -> None:
    """没说用哪种钱计价（`None`、空字符串、只有空格），或者说的「刀」两种钱都叫。
    就只缺「计价的钱」，没有违规，接着问是哪种钱。
    """
    problems = problems_of(check(share(quote=quote)))

    assert problems.missing == (Missing.QUOTE,)
    assert problems.violations == ()
    assert next_follow_up(share(quote=quote), problems) == AskCell(Cell.QUOTE, Missing.QUOTE)


@pytest.mark.parametrize("quote", ["欧元", "EUR", "BTC", "日元"])
def test_a_trade_priced_in_money_the_table_does_not_price_in_cannot_be_recorded(
    quote: str,
) -> None:
    """用表里不能计价的钱（欧元、EUR）、币（BTC）或表里没有的钱（日元）计价，记不了。
    只有「不能用它计价」这一个违规。
    """
    assert problems_of(check(share(quote=quote))).violations == (Violation.QUOTE_CANNOT_PRICE,)


# --- 买卖的东西 -------------------------------------------------------------


@pytest.mark.parametrize("coin", ["USD", "美元", "U", "刀"])
def test_a_money_trades_are_priced_in_cannot_be_the_asset_traded(coin: str) -> None:
    """买卖的东西本身是计价用的钱（USD、美元、U、刀），不行，只有这一个违规，不缺别的。"""
    problems = problems_of(check(share(coin=coin, fee_coin="USD")))

    assert problems.violations == (Violation.COIN_IS_PRICING_MONEY,)
    assert problems.missing == ()


def test_an_asset_the_table_does_not_hold_cannot_be_recorded_and_is_not_offered() -> None:
    """买卖的东西是表里没有的资产（SOL），记不了，只有「不在账本里」这一个违规。
    也不再问用户要不要确认这个币。
    """
    problems = problems_of(check(share(coin="SOL")))

    assert problems.violations == (Violation.ASSET_NOT_IN_LEDGER,)
    assert Missing.COIN_CONFIRMATION not in problems.missing


def test_a_word_that_cannot_be_a_symbol_is_still_asked_again() -> None:
    """写不成账本代码的词（「某某币」），照旧让用户重新说，违规是「写不成代码」。"""
    assert problems_of(check(share(coin="某某币"))).violations == (Violation.COIN_NOT_A_SYMBOL,)


# --- 手续费的币种 -----------------------------------------------------------


def test_a_fee_paid_in_a_word_both_moneys_go_by_asks_for_the_fee_s_coin() -> None:
    """手续费用「刀」付，两种钱都叫刀，只缺「手续费的币种」，接着问是哪种。"""
    problems = problems_of(check(share(fee_coin="刀")))

    assert problems.missing == (Missing.FEE_COIN,)
    assert next_follow_up(share(fee_coin="刀"), problems) == AskCell(
        Cell.FEE_COIN, Missing.FEE_COIN
    )


def test_a_fee_paid_in_the_other_money_or_an_asset_of_the_table_passes() -> None:
    """手续费用另一种钱（泰达币，记成 USDT），或表里有的资产（BTC，数额 0.00001）付，都通过。"""
    assert record_of(check(share(fee_coin="泰达币"))).fee_coin == "USDT"
    assert record_of(check(share(fee_coin="BTC", fee=Decimal("0.00001")))).fee_coin == "BTC"


def test_a_fee_paid_in_an_asset_the_table_does_not_hold_cannot_be_recorded() -> None:
    """手续费用表里没有的资产（BNB）付，记不了，只有「手续费的资产不在账本里」这一个违规。
    也不再问用户要不要确认这个手续费币种。
    """
    problems = problems_of(check(share(fee_coin="BNB")))

    assert problems.violations == (Violation.FEE_ASSET_NOT_IN_LEDGER,)
    assert Missing.FEE_COIN_CONFIRMATION not in problems.missing


# --- 程序自带的表不会出现这些问题 -------------------------------------------

_QUOTES = [None, "", *sorted(USDT_WORDS), "u", "刀", "BTC", "欧元", "EUR", "日元", "PIKA"]
_COINS = [None, "BTC", "比特币", "PIKA", "某某币", "USDT", "美元", "刀", "U", "USD"]
_FEE_COINS = [None, "USDT", "U", "刀", "美元", "BTC", "BNB", "PIKA", "某某币"]
_FEES = [None, Decimal("0"), Decimal("0.5")]


@pytest.mark.parametrize("quote", _QUOTES)
def test_the_built_in_table_never_asks_the_money_or_gives_the_new_reasons(
    quote: str | None,
) -> None:
    """用程序自带的资产表检查。计价的钱、买卖的币、手续费币种、手续费数额的各种说法互相搭配。
    通过的，计价的钱一律是 USDT。
    没通过的，没有只有别的表才有的那五种问题，也不会问用哪种钱计价。
    """
    for coin, fee_coin, fee in itertools.product(_COINS, _FEE_COINS, _FEES):
        draft = share(quote=quote, coin=coin, fee_coin=fee_coin, fee=fee)
        outcome = check_draft(draft, BUILT_IN_ASSETS, NOW)
        if isinstance(outcome, TradeRecord):
            assert outcome.quote == "USDT"
            continue
        found = set(outcome.missing) | set(outcome.violations)
        assert not found & NEW_PROBLEMS, (draft, found)
        assert next_follow_up(draft, outcome) != AskCell(Cell.QUOTE, Missing.QUOTE)
