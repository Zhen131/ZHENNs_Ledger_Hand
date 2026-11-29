"""这个文件管一件事：猜含糊的「钱」是哪种钱，办法是看这个资产最近一笔买卖用的钱。

用户只说「美金」「刀」「$」，这笔买卖又没写 USDT 或美元，程序就去看账本里这个资产的买卖
（2026-11-25 定）。``last_money_of`` 造出记账流程拿到的查询函数。
记账流程自己不碰账本，没有这个函数就什么都不猜。

举例：ETH 在 2026-08-03 用 USDT 买，之后没有更新的买卖 → 答 USDT，来源是那一笔。
举例：BTC 8-01 用美元买、8-02 用 USDT 买 → 答 USDT。
举例：SOL 同一天既用 USDT 又用美元买 → 不猜（``LastMoneyMiss.TWO_MONEYS``）。

账本列出的这个资产的买卖也跟着答案一起带回（``listed``）。
这样别的钱付的一笔，可以和这个资产上一笔同样的买卖比成交价，不用再问账本（2026-11-26 定）。
找到的钱能不能用，由记账流程自己判断。
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from ledger_hand.core.ledger_records import LedgerTrade, TradeFilter
from ledger_hand.core.trade import InferredFrom
from ledger_hand.ports import LedgerError, LedgerPort


class LastMoneyMiss(enum.Enum):
    """这个枚举说的是：为什么没找到这个资产的钱。"""

    NO_TRADE = "the ledger has no trade of this asset up to now"
    TWO_MONEYS = "the latest day of its trades used more than one money"
    LEDGER_FAILED = "the ledger could not be asked about its trades"


@dataclass(frozen=True)
class LastMoney:
    """这个类是账本里一个资产的买卖给出的答案：钱取自哪一笔，或者为什么没有。

    ``found`` 和 ``miss`` 恰好有一个。``listed`` 是账本列出的这个资产的买卖，
    账本问不了时是空的。它不算答案的一部分，只有它不同的两个答案算同一个。
    """

    found: InferredFrom | None = None
    miss: LastMoneyMiss | None = None
    listed: tuple[LedgerTrade, ...] = field(default=(), compare=False)

    def __post_init__(self) -> None:
        if (self.found is None) == (self.miss is None):
            raise ValueError("a last money is either found or missed, not both or neither")


type LastMoneyLookup = Callable[[str], LastMoney]
"""Given an asset's code, the money of its last trade in the ledger."""


def last_money_of(ledger: LedgerPort, now: datetime) -> LastMoneyLookup:
    """这个函数造出一个查询函数：向 ``ledger`` 要资产在 ``now`` 之前的买卖，再找出用的钱。

    每次查询问账本一次（``list_trades``）。记账流程在同一段话里留着每次的答案，
    所以一个资产最多只问一次。

    什么时候出错：``now`` 没带时区偏移，抛 ValueError。
    """
    if now.utcoffset() is None:
        raise ValueError("the current moment must carry a time zone offset")

    def lookup(code: str) -> LastMoney:
        try:
            listed = ledger.list_trades(TradeFilter(asset=code))
        except LedgerError:
            return LastMoney(miss=LastMoneyMiss.LEDGER_FAILED)
        return _last_money(code, listed.trades, now)

    return lookup


def _last_money(code: str, trades: tuple[LedgerTrade, ...], now: datetime) -> LastMoney:
    """这个函数返回 ``code`` 在 ``now`` 之前最晚一天的买卖用的钱；那天只用一种钱才有答案。

    - 只算发生时间不晚于现在的买卖，买和卖都算。
    - 按每笔自己的时区比日子，不比时刻。账本有时只知道到哪一天。
    - 那天用了不止一种钱，不管谁先谁后都不猜（``TWO_MONEYS``）。
    - 钱来自那天最晚的一笔。
    - 没有买卖就答 ``NO_TRADE``。
    """
    own = tuple(trade for trade in trades if trade.facts.asset == code)
    past = [trade for trade in own if trade.facts.occurred <= now]
    if not past:
        return LastMoney(miss=LastMoneyMiss.NO_TRADE, listed=own)
    latest_day = max(trade.facts.day for trade in past)
    that_day = [trade for trade in past if trade.facts.day == latest_day]
    if len({trade.facts.quote for trade in that_day}) > 1:
        return LastMoney(miss=LastMoneyMiss.TWO_MONEYS, listed=own)
    last = max(that_day, key=lambda trade: trade.facts.occurred)
    return LastMoney(
        found=InferredFrom(
            trade_id=last.id,
            occurred=last.facts.occurred,
            money=last.facts.quote,
            asset=code,
        ),
        listed=own,
    )
