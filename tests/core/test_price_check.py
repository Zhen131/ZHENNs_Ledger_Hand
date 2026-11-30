"""这个文件测一笔买卖的成交价，和账本里这个资产的市场价比一比，差得远不远。
它存在是为了防「差几倍算远」那条线算偏，也防拿不同的钱硬比。
线两边都测到：BTC 市场价 64880 USDT，成交价不高于 12976、不低于 324400 算远。
市场价是 0 或负数当作没有，钱不同不比，不知道用哪种钱时也不拿别的钱顶替。
所有数字都是编的。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import MarketPrice, MoneyAmount
from ledger_hand.core.price_check import PriceVerdict, check_price, not_asked

FIVE = Decimal(5)


def market(amount: str, money: str = "USDT", asset: str = "BTC") -> MarketPrice:
    """这个函数造一条账本里的市场价：某个资产在某一天值多少钱（日期固定是 2026-11-24）。"""
    return MarketPrice(
        asset=asset,
        price=MoneyAmount(currency=money, amount=Decimal(amount)),
        day=date(2026, 11, 24),
    )


BTC = market("64880")


@pytest.mark.parametrize(
    ("price", "verdict"),
    [
        ("12976", PriceVerdict.FAR),
        ("12977", PriceVerdict.WITHIN),
        ("324400", PriceVerdict.FAR),
        ("324399", PriceVerdict.WITHIN),
        ("950", PriceVerdict.FAR),
        ("64880", PriceVerdict.WITHIN),
    ],
)
def test_the_line_of_five_times_counts_exactly_five(price: str, verdict: PriceVerdict) -> None:
    """BTC 市场价 64880 USDT、差 5 倍算远时，刚好 5 倍算远，差一点点就算近。
    成交价 12976 和 324400 是远，12977 和 324399 是近，950 是远，64880 是近。
    """
    assert check_price(Decimal(price), "USDT", [BTC], FIVE).verdict is verdict


def test_times_apart_are_shown_whole_from_ten_and_to_one_place_below() -> None:
    """差 10 倍以上写成整数，不到 10 倍留一位小数。
    成交价 950 对市场价 64880，差 68 倍，成交价更低。
    成交价 20000、差 3 倍算远时，结果是远，倍数是 3.2。
    """
    lower = check_price(Decimal("950"), "USDT", [BTC], FIVE)
    near = check_price(Decimal("20000"), "USDT", [BTC], Decimal(3))

    assert (lower.times, lower.higher) == (Decimal("68"), False)
    assert (near.verdict, near.times) == (PriceVerdict.FAR, Decimal("3.2"))


def test_a_higher_price_says_so() -> None:
    """成交价 324400 比市场价 64880 高时，说明是更高，倍数是 5.0。"""
    check = check_price(Decimal("324400"), "USDT", [BTC], FIVE)

    assert (check.times, check.higher) == (Decimal("5.0"), True)


@pytest.mark.parametrize("amount", ["0", "-3"])
def test_a_market_price_of_zero_or_below_is_no_market_price(amount: str) -> None:
    """市场价是 0 或 -3 时，当作账本没有市场价，不算倍数。"""
    check = check_price(Decimal("950"), "USDT", [market(amount)], FIVE)

    assert check.verdict is PriceVerdict.NO_MARKET_PRICE
    assert check.times is None


def test_no_market_price_is_not_compared() -> None:
    """账本一条市场价也没有时，结果是没有市场价，不比。"""
    assert check_price(Decimal("5"), "USDT", [], FIVE).verdict is PriceVerdict.NO_MARKET_PRICE


def test_a_market_price_in_another_money_is_never_compared() -> None:
    """成交价用 USDT、市场价用 USD 时，不比也不换算，结果是钱不同。
    没拿来比的那条 USD 市场价还留在结果里，倍数是空的。
    """
    check = check_price(Decimal("2600"), "USDT", [market("2700", "USD", "ETH")], FIVE)

    assert check.verdict is PriceVerdict.OTHER_MONEY
    assert check.market is not None and check.market.price.currency == "USD"
    assert check.times is None


def test_of_two_market_prices_the_one_in_the_trades_money_is_compared() -> None:
    """有 USD 和 USDT 两条市场价时，只拿和成交价同一种钱（USDT）的那条比。
    成交价 950 对 64880，算远，用的是 USDT 那条 64880，不是 USD 那条 9999999。
    """
    both = [market("9999999", "USD"), BTC]

    check = check_price(Decimal("950"), "USDT", both, FIVE)

    assert check.verdict is PriceVerdict.FAR
    assert check.market == BTC


def test_with_the_money_not_known_nothing_stands_in_for_it() -> None:
    """不知道成交价用哪种钱时，即使账本有 USDT 和 USD 的市场价，也不拿来顶替。
    结果是不知道用哪种钱，结果里也不带任何一条市场价。
    """
    check = check_price(Decimal("950"), None, [BTC, market("64000", "USD")], FIVE)

    assert check.verdict is PriceVerdict.NO_MONEY
    assert check.market is None


def test_a_ledger_not_asked_carries_its_sentence() -> None:
    """账本问不到市场价时，结果带着账本说的那句话，并且算没比过。"""
    check = not_asked(Decimal("950"), "USDT", "The ledger did not answer.")

    assert check.verdict is PriceVerdict.NOT_ASKED
    assert check.failure == "The ledger did not answer."
    assert not check.verdict.compared


@pytest.mark.parametrize(("price", "gap"), [("0", "5"), ("950", "1"), ("950", "0.5")])
def test_a_price_not_above_zero_or_a_gap_not_above_one_is_refused(price: str, gap: str) -> None:
    """成交价 0、或差几倍算远的那个数是 1 和 0.5 时，都抛错。
    前一种是成交价不大于 0，后两种是倍数不大于 1。
    """
    with pytest.raises(ValueError):
        check_price(Decimal(price), "USDT", [BTC], Decimal(gap))
