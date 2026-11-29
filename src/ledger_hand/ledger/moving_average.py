"""这个文件管演示账本算成本和盈亏的办法：移动平均。

replay 把买卖按从旧到新过一遍。每个资产加上买它用的那种钱，留一个池子，
记着手里有多少、花了多少。
买入把数量和成交金额加进池子。
卖出按池子里的平均成本取走数量，盈亏就是卖收进的钱减去这份成本。
用买卖的资产付手续费，会改数量；用池子那种钱付，会改成本或卖收进的钱。
用第三种资产付手续费，换不成这种钱，池子之后的数字就算不出来，并写明原因。
卖出的比池子里有的多，也算不出来。

这是演示账本自己的办法，简单到能手算核对。
它不代表真账本怎么算，不要指望两边一致。
数字每算一步都四舍五入到 PLACES 位小数。

这个文件不读账本，只处理传进来的买卖。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from ledger_hand.core.arithmetic import round_half_up, working_context
from ledger_hand.core.ledger_records import Figure, MoneyAmount, NotWorkedOut, TradeFacts
from ledger_hand.core.trade import Side

# 取 8 位小数，这是一个比特币的最小单位，演示账本的数字够用了。
PLACES = 8


@dataclass
class Pool:
    """这个类是一个资产配一种钱的池子。
    记着手里有多少、花了多少，以及数字还能不能算（broken 说为什么不能）。
    """

    asset: str
    quote: str
    quantity: Decimal = Decimal(0)
    cost: Decimal = Decimal(0)
    broken: str | None = None


@dataclass
class Replay:
    """这个类装着过一遍买卖的结果：各个池子，以及每笔卖出的盈亏（按买卖的 key 找）。"""

    pools: dict[tuple[str, str], Pool] = field(default_factory=dict)
    realized: dict[str, Figure] = field(default_factory=dict)
    oversold: list[str] = field(default_factory=list)


def replay(trades: Iterable[tuple[str, TradeFacts]]) -> Replay:
    """这个函数把 trades 从旧到新过一遍，并留下各个池子。

    举例：先买 2 个 BTC 花 100 USDT，再买 2 个花 140，池子是 4 个、成本 240。
    再卖 1 个收进 70：取走成本 240 × 1 ÷ 4 = 60，盈亏答 10。

    什么时候出错：不抛错。卖得比持有的多，或用第三种资产付手续费，
    这笔卖出的结果是 NotWorkedOut，并写明原因。
    """
    found = Replay()
    for key, facts in sorted(trades, key=lambda pair: pair[1].occurred):
        pool = found.pools.setdefault(
            (facts.asset, facts.quote), Pool(asset=facts.asset, quote=facts.quote)
        )
        if facts.fee_asset not in (facts.asset, facts.quote) and pool.broken is None:
            pool.broken = (
                f"a fee was taken in {facts.fee_asset}, whose worth in {facts.quote} is not known"
            )
        if facts.side is Side.BUY:
            _buy(pool, facts)
        else:
            found.realized[key] = _sell(pool, facts, key, found.oversold)
    return found


def _buy(pool: Pool, facts: TradeFacts) -> None:
    context = working_context()
    received = facts.quantity
    if facts.fee_asset == facts.asset:
        received = context.subtract(received, facts.fee)
    paid = facts.total
    if facts.fee_asset == facts.quote:
        paid = context.add(paid, facts.fee)
    pool.quantity = context.add(pool.quantity, received)
    pool.cost = round_half_up(context.add(pool.cost, paid), PLACES)


def _sell(pool: Pool, facts: TradeFacts, key: str, oversold: list[str]) -> Figure:
    context = working_context()
    leaving = facts.quantity
    if facts.fee_asset == facts.asset:
        leaving = context.add(leaving, facts.fee)
    if leaving > pool.quantity or pool.quantity == 0:
        oversold.append(key)
        pool.broken = pool.broken or f"more {facts.asset} was sold than was held"
        pool.quantity = max(Decimal(0), context.subtract(pool.quantity, leaving))
        return NotWorkedOut(reason=pool.broken)
    share = context.divide(leaving, pool.quantity)
    cost_out = round_half_up(context.multiply(pool.cost, share), PLACES)
    pool.quantity = context.subtract(pool.quantity, leaving)
    pool.cost = context.subtract(pool.cost, cost_out)
    if pool.broken is not None:
        return NotWorkedOut(reason=pool.broken)
    brought_in = facts.total
    if facts.fee_asset == facts.quote:
        brought_in = context.subtract(brought_in, facts.fee)
    profit = round_half_up(context.subtract(brought_in, cost_out), PLACES)
    return MoneyAmount(currency=facts.quote, amount=profit)
