"""这个文件管一件事：读账本的工具查到了什么，原样存着，并摆成表头加表。

摆表的是程序，不是模型。这里不加、不舍入、不换算任何数字，
两种钱也永远不相加。买卖超过 MOST_TRADES_SHOWN 笔，只显示最近的。

这个文件不管模型在表旁边说什么，那是 explanation.py 的事。
一个决定：只知道日子的买卖只显示日子，不写成午夜（when_text）。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import (
    MOST_TRADES_LISTED,
    Asset,
    Figure,
    LedgerTrade,
    MoneyAmount,
    PeriodSummary,
    Position,
    TradeFacts,
)
from ledger_hand.core.time_range import Period
from ledger_hand.core.trade import Side

# 聊天里的清单要一眼读完，20 笔大约一屏，也让交给模型的东西短。
# 这是猜的，要核。要看真人怎么读这个清单。
MOST_TRADES_SHOWN = 20


@dataclass(frozen=True, kw_only=True)
class Conditions:
    """这个类是一次查询实际用了哪些限制；不起限制作用的部分是 None。

    not_narrowed 里，模型要了但程序没用的每件事，写一句，说明为什么。
    """

    period: Period | None = None
    asset: str | None = None
    side: Side | None = None
    not_narrowed: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Lookup:
    """这个类是一个读工具查到的东西。

    trades 是显示出来的买卖，最多 MOST_TRADES_SHOWN 笔。
    trade_count 是账本列出或汇总的总笔数。
    cut 为真，说明账本只列了最近 MOST_TRADES_LISTED 笔，更早的也符合条件。
    """

    tool: ToolName
    conditions: Conditions | None = None
    trades: tuple[LedgerTrade, ...] = ()
    trade_count: int | None = None
    cut: bool = False
    summary: PeriodSummary | None = None
    positions: tuple[Position, ...] = ()
    assets: tuple[Asset, ...] = ()


def latest_trades(trades: Sequence[LedgerTrade]) -> tuple[LedgerTrade, ...]:
    """这个函数取 trades 里最近的 MOST_TRADES_SHOWN 笔；trades 已按时间排好。

    举例：按时间排好的 25 笔买卖 → 答第 6 到第 25 笔，一共 20 笔。
    """
    return tuple(trades[-MOST_TRADES_SHOWN:])


def _n(value: Decimal) -> str:
    return format(value, "f")


def _money(figure: Figure) -> str:
    if isinstance(figure, MoneyAmount):
        return f"{_n(figure.amount)} {figure.currency}"
    return f"not worked out: {figure.reason}"


def _period_words(period: Period | None) -> str:
    if period is None:
        return "all time"
    if period.first_day == period.last_day:
        return period.first_day.isoformat()
    return f"{period.first_day.isoformat()} to {period.last_day.isoformat()}"


def _header(lookup: Lookup) -> list[str]:
    conditions = lookup.conditions
    if conditions is None:
        return []
    lines = [
        f"Time: {_period_words(conditions.period)}",
        f"Asset: {conditions.asset or 'all assets'}",
    ]
    if lookup.tool is ToolName.LIST_TRADES:
        side = f"{conditions.side.value}s" if conditions.side else "buys and sells"
        lines.append(f"Side: {side}")
    lines.extend(conditions.not_narrowed)
    if lookup.tool is ToolName.GET_PERIOD_SUMMARY:
        lines.append(f"Trades in this time: {lookup.trade_count}")
    if lookup.tool is ToolName.LIST_TRADES:
        shown = len(lookup.trades)
        lines.append(
            f"Trades: {lookup.trade_count}"
            + (f"; shown: the latest {shown}" if shown != lookup.trade_count else "")
        )
        if lookup.cut:
            lines.append(CUT_WORDS)
    return lines


def when_text(facts: TradeFacts) -> str:
    """这个函数写出一笔买卖是什么时候发生的：日子加时间，只知道日子就只写日子。

    举例：2026 年 10 月 6 日 14 点 30 分 → 答 "2026-10-06 14:30"。
    """
    if facts.date_only:
        return facts.day.isoformat()
    return facts.occurred.strftime("%Y-%m-%d %H:%M")


def _trade_row(trade: LedgerTrade) -> str:
    facts = trade.facts
    row = (
        f"{when_text(facts)} | {facts.side.value} | {facts.asset} | "
        f"{_n(facts.quantity)} | price {_n(facts.price)} {facts.quote} | "
        f"total {_n(facts.total)} {facts.quote} | fee {_n(facts.fee)} {facts.fee_asset} | "
        f"{facts.platform or '-'}"
    )
    if trade.realized is not None:
        row += f" | realized {_money(trade.realized)}"
        if trade.realized_unreliable is not None:
            row += f" (not reliable: {trade.realized_unreliable})"
    if trade.dated_after_today:
        row += " | dated after today, in no sum"
    return row


def _sum_text(figure: Figure) -> str:
    if isinstance(figure, MoneyAmount):
        return _n(figure.amount)
    return f"not worked out: {figure.reason}"


def _summary_rows(summary: PeriodSummary) -> list[str]:
    rows = []
    for totals in summary.by_currency:
        rows.append(
            f"{totals.currency} | spent on buys {_sum_text(totals.spent)} | "
            f"received from sells {_sum_text(totals.received)} | "
            f"realized {_money(totals.realized)}"
        )
        transfers = totals.realized_from_transfers
        if not (isinstance(transfers, MoneyAmount) and transfers.amount == 0):
            rows.append(
                f"{totals.currency} | of the realized: from sells "
                f"{_money(totals.realized_from_sells)}; cost taken out by transfers "
                f"{_money(transfers)} (not a losing sale)"
            )
        rows.extend(
            f"{totals.currency} | {row.asset} realized {_money(row.realized)}, "
            f"not reliable: {row.unreliable}"
            for row in totals.by_asset
            if row.unreliable is not None
        )
    rows.extend(f"fees taken in {fee.currency}: {_n(fee.amount)}" for fee in summary.fees)
    return rows


def _position_row(position: Position) -> str:
    row = (
        f"{position.asset} | {_n(position.quantity)} | cost {_money(position.cost)} | "
        f"unrealized {_money(position.unrealized)}"
    )
    if position.cost_unreliable is not None:
        row += f" | cost not reliable: {position.cost_unreliable}"
    return row


def _asset_row(asset: Asset) -> str:
    pricing = "can price trades" if asset.pricing.value == "can_price" else "cannot price trades"
    return f"{asset.code} | {asset.name} | {asset.kind.value} | {pricing}"


def _rows(lookup: Lookup) -> list[str]:
    if lookup.tool is ToolName.LIST_TRADES:
        return [_trade_row(trade) for trade in lookup.trades]
    if lookup.tool is ToolName.GET_PERIOD_SUMMARY and lookup.summary is not None:
        return _summary_rows(lookup.summary)
    if lookup.tool is ToolName.GET_POSITIONS:
        return [_position_row(position) for position in lookup.positions]
    return [_asset_row(asset) for asset in lookup.assets]


_NOTHING = "Nothing in the ledger matches."

# 账本只列了最近几笔时说的话（68B2 第 9 部分）。
CUT_WORDS = (
    f"Only the latest {MOST_TRADES_LISTED} trades were taken; older ones are not counted here."
)


def lookup_lines(lookup: Lookup) -> tuple[str, ...]:
    """这个函数先给表头，再一行一行摆行；没有行就给固定的一句话。"""
    rows = _rows(lookup)
    return (*_header(lookup), *(rows or [_NOTHING]))


def header_lines(lookup: Lookup) -> tuple[str, ...]:
    """这个函数只给表头：日子、资产、买卖方向、笔数。和 lookup_lines 开头一样。"""
    return tuple(_header(lookup))


def trade_row(trade: LedgerTrade) -> str:
    """这个函数把一笔买卖写成一行，和买卖清单里的写法一样。"""
    return _trade_row(trade)


def conditions_lines(conditions: Conditions) -> tuple[str, ...]:
    """这个函数给出找买卖用的日子、资产和方向，写法和清单的表头一样。"""
    side = f"{conditions.side.value}s" if conditions.side else "buys and sells"
    return (
        f"Time: {_period_words(conditions.period)}",
        f"Asset: {conditions.asset or 'all assets'}",
        f"Side: {side}",
        *conditions.not_narrowed,
    )
