"""这个文件管演示账本的汇总和持仓：按买卖从旧到新过一遍的结果来算。

period_summary 汇总一段日子里的买卖（两头的日子都算）。
对每一种标价用的钱，它给出买了几笔、卖了几笔、买花了多少、卖收进多少。
卖出的盈亏由 moving_average 算好，既有总数，也有按资产分的。
手续费按付手续费的资产各算一份。不同种的钱从不加在一起。
用这种钱付的手续费，不并进买花的和卖收的。这是演示账本自己的算法，不是真账本的。

positions 给出每一个不为空的持仓，并按市场价算账面盈亏。
没有市场价、或者这个池子的数字已经坏了，就写明为什么算不出来。

这个文件不管盈亏怎么算，那是 moving_average.py 的事。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from ledger_hand.core.arithmetic import round_half_up, working_context
from ledger_hand.core.ledger_records import (
    AssetRealized,
    CurrencyTotals,
    Figure,
    MoneyAmount,
    NotWorkedOut,
    PeriodRequest,
    PeriodSummary,
    Position,
    TradeFacts,
    TradeFilter,
)
from ledger_hand.core.trade import Side
from ledger_hand.ledger.moving_average import PLACES, Pool, Replay


def period_summary(
    trades: Sequence[tuple[str, TradeFacts]], replayed: Replay, request: PeriodRequest
) -> PeriodSummary:
    """这个函数汇总 request 要的那段日子里的买卖，卖出的盈亏取自 replayed。

    举例：同一种钱 USDT 下，买了 2 笔共花 240、卖了 1 笔收进 70 且成本 60，
    答：买 2 笔、卖 1 笔、花 240、收 70、盈亏 10。
    """
    context = working_context()
    days = TradeFilter(first_day=request.first_day, last_day=request.last_day, asset=request.asset)
    chosen = [(key, facts) for key, facts in trades if days.holds(facts)]
    groups: dict[str, _Group] = {}
    for key, facts in chosen:
        group = groups.setdefault(facts.quote, _Group())
        if facts.side is Side.BUY:
            group.buys += 1
            group.spent = context.add(group.spent, facts.total)
        else:
            group.sells += 1
            group.received = context.add(group.received, facts.total)
            figure = replayed.realized[key]
            group.realized.append(figure)
            group.by_asset.setdefault(facts.asset, []).append(figure)
        group.fees[facts.fee_asset] = context.add(
            group.fees.get(facts.fee_asset, Decimal(0)), facts.fee
        )
    return PeriodSummary(
        request=request,
        by_currency=tuple(_totals(quote, groups[quote]) for quote in sorted(groups)),
    )


@dataclass
class _Group:
    """这个类攒着一种钱在逐笔过买卖时累计出的数。"""

    buys: int = 0
    sells: int = 0
    spent: Decimal = Decimal(0)
    received: Decimal = Decimal(0)
    realized: list[Figure] = field(default_factory=list)
    by_asset: dict[str, list[Figure]] = field(default_factory=dict)
    fees: dict[str, Decimal] = field(default_factory=dict)


def _totals(quote: str, group: _Group) -> CurrencyTotals:
    realized = _added(quote, group.realized)
    rows = []
    for asset in sorted(group.by_asset):
        figure = _added(quote, group.by_asset[asset])
        if isinstance(figure, MoneyAmount):
            rows.append(AssetRealized(asset=asset, realized=figure, unreliable=None))
    return CurrencyTotals(
        currency=quote,
        buy_count=group.buys,
        sell_count=group.sells,
        spent=MoneyAmount(currency=quote, amount=group.spent),
        received=MoneyAmount(currency=quote, amount=group.received),
        fees=tuple(
            MoneyAmount(currency=asset, amount=group.fees[asset]) for asset in sorted(group.fees)
        ),
        realized=realized,
        realized_from_sells=realized,
        # 演示账本不转出任何东西，所以没有成本随转账离开。
        realized_from_transfers=MoneyAmount(currency=quote, amount=Decimal(0)),
        by_asset=tuple(rows),
    )


def _added(quote: str, figures: list[Figure]) -> Figure:
    """这个函数把盈亏加起来；有一个算不出来，就返回第一个算不出来的原因。"""
    context = working_context()
    total = Decimal(0)
    for figure in figures:
        if isinstance(figure, NotWorkedOut):
            return figure
        total = context.add(total, figure.amount)
    return MoneyAmount(currency=quote, amount=total)


def positions(replayed: Replay, prices: Mapping[tuple[str, str], Decimal]) -> tuple[Position, ...]:
    """这个函数返回每一个不为空的持仓，按资产和钱的顺序排。"""
    return tuple(
        _position(pool, prices.get((pool.asset, pool.quote)))
        for _, pool in sorted(replayed.pools.items())
        if pool.quantity > 0
    )


def _position(pool: Pool, price: Decimal | None) -> Position:
    context = working_context()
    unrealized: Figure
    if pool.broken is not None:
        unrealized = NotWorkedOut(reason=pool.broken)
    elif price is None:
        unrealized = NotWorkedOut(
            reason=f"there is no market price for {pool.asset} in {pool.quote}"
        )
    else:
        worth = context.multiply(pool.quantity, price)
        amount = round_half_up(context.subtract(worth, pool.cost), PLACES)
        unrealized = MoneyAmount(currency=pool.quote, amount=amount)
    return Position(
        asset=pool.asset,
        currency=pool.quote,
        quantity=pool.quantity,
        cost=MoneyAmount(currency=pool.quote, amount=pool.cost),
        cost_unreliable=None,
        unrealized=unrealized,
    )
