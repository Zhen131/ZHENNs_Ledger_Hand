"""这个文件管一件事：一笔买卖的成交价，离账本记的这个资产的市场价远不远。

``check_price`` 收成交价、它用的钱、账本里这个资产的市场价，再收「差几倍算远」。
市场价可能没有、有一个，或者每种钱各有一个。
它返回一个 ``PriceCheck``，里面的 ``verdict`` 是 ``PriceVerdict`` 的一种结果。

差几倍写成大数除以小数：10 倍起写整数，不到 10 倍留一位小数，刚好一半往上进。
10 这条线是合同作者划的，还没有理由（2026-11-25）。远不远只由比较决定。

全程用精确的十进制算，不读账本，不读时钟。
举例：950 USDT 对 BTC 的 64880 USDT，差 5 倍算远，约低 68 倍。
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ledger_hand.core.arithmetic import round_half_up, working_context
from ledger_hand.core.ledger_records import MarketPrice

# 差到 10 倍起，倍数写成整数。
_WHOLE_FROM = Decimal(10)


class PriceVerdict(enum.Enum):
    """成交价和账本市场价比过之后的结果，一共七种。

    - FAR 远：成交价是市场价的 gap 倍以上，或市场价是成交价的 gap 倍以上，刚好也算。
    - WITHIN 近：不算远。
    - NO_MARKET_PRICE：账本没有市场价，或者市场价是 0 或负数（当作没有）。
    - OTHER_MONEY：市场价用的钱和这笔买卖不同（USDT 对 USD），不比、不换算。
    - NO_MONEY：这笔买卖用哪种钱还不知道，不拿别的钱顶替。
    - NO_PRICE：牌上成交价空着，没有东西可比。
    - NOT_ASKED：账本问不到市场价，这一种由调用方用 ``not_asked`` 造。
    """

    FAR = "far from the market price"
    WITHIN = "within reach of the market price"
    NO_MARKET_PRICE = "the ledger has no market price of the asset"
    OTHER_MONEY = "the market price is in another money than the trade"
    NO_MONEY = "the money the trade used is not known yet"
    NO_PRICE = "the price is left empty, so there is nothing to compare"
    NOT_ASKED = "the ledger could not be asked for its market prices"

    @property
    def compared(self) -> bool:
        """这个方法回答：成交价有没有真的和市场价比过。远和近才算比过。"""
        return self in (PriceVerdict.FAR, PriceVerdict.WITHIN)


@dataclass(frozen=True, kw_only=True)
class PriceCheck:
    """这个类装一笔买卖的成交价和市场价比出的结果，以及说话要用的东西。

    ``market`` 是拿来比的市场价；钱不同时，是没拿来比的那个。
    ``times`` 是差几倍（按显示的样子），``higher`` 是成交价是不是更高，
    两项只在比过时才有。``failure`` 是账本问不到时，账本说的那句话。
    """

    verdict: PriceVerdict
    price: Decimal | None = None
    money: str | None = None
    market: MarketPrice | None = None
    times: Decimal | None = None
    higher: bool | None = None
    failure: str | None = None


def check_price(
    price: Decimal, money: str | None, markets: Sequence[MarketPrice], gap: Decimal
) -> PriceCheck:
    """这个函数把 ``price``（用 ``money``）和资产的市场价 ``markets`` 比，差 ``gap`` 倍算远。

    举例：成交价 950 USDT，BTC 市场价 64880 USDT，gap 5 → 答「远」，约低 68 倍。
    举例：成交价 60000 USDT，同一个市场价 → 答「近」，因为只差约 1.1 倍。

    什么时候出错：``price`` 不大于 0，或者 ``gap`` 不大于 1，抛 ValueError。
    """
    if price <= 0:
        raise ValueError(f"a price compared must be above 0, not {price}")
    if gap <= 1:
        raise ValueError(f"how many times apart counts as far must be above 1, not {gap}")
    if money is None:
        return PriceCheck(verdict=PriceVerdict.NO_MONEY, price=price)
    usable = [one for one in markets if one.price.amount > 0]
    if not usable:
        return PriceCheck(verdict=PriceVerdict.NO_MARKET_PRICE, price=price, money=money)
    same = next((one for one in usable if one.price.currency == money), None)
    if same is None:
        return PriceCheck(
            verdict=PriceVerdict.OTHER_MONEY, price=price, money=money, market=usable[0]
        )
    market = same.price.amount
    context = working_context()
    far = price >= context.multiply(market, gap) or context.multiply(price, gap) <= market
    return PriceCheck(
        verdict=PriceVerdict.FAR if far else PriceVerdict.WITHIN,
        price=price,
        money=money,
        market=same,
        times=_times_apart(price, market),
        higher=price > market,
    )


def not_asked(price: Decimal | None, money: str | None, failure: str) -> PriceCheck:
    """这个函数造「账本问不到市场价」的结果，``failure`` 是账本说的那句话。"""
    return PriceCheck(verdict=PriceVerdict.NOT_ASKED, price=price, money=money, failure=failure)


def no_price(money: str | None) -> PriceCheck:
    """这个函数造「牌上成交价空着」的结果：没有东西可比，也什么都不说。"""
    return PriceCheck(verdict=PriceVerdict.NO_PRICE, money=money)


def _times_apart(price: Decimal, market: Decimal) -> Decimal:
    """这个函数给出大数除以小数的倍数，按显示的样子舍入。

    举例：64880 和 950 → 答 68。
    """
    larger, smaller = (price, market) if price >= market else (market, price)
    ratio = working_context().divide(larger, smaller)
    return round_half_up(ratio, 0 if ratio >= _WHOLE_FROM else 1)
