"""这个文件管助手页上的表：把流程交回来的东西，一格一格摆成表。

每个函数把 ``conversation.Said`` 的一部分变成一行行文字格子，给 ``st.dataframe`` 用。
不加东西，不换算。每个数都完整写出来（``assistant_numbers.shown``）。
只有账本除出来的钱例外，比如持仓成本、没卖出的盈亏。
这些按账本自己页面显示钱的方式舍入（``assistant_numbers.money_shown``，2026-11-28 定）。
花出去、收进来的合计，是把说出口的总额加起来的，完整显示。
成交价、成交金额和合计后面，总写着它用的钱，照结果给的，不猜。

- ``proposed_rows``：作为一个提议发出去的买卖，一笔一行。
- ``lookup_rows``：读工具查到的买卖、一段时间的合计、持仓或资产。
- ``change_rows``：改一笔，改前改后并排；或删一笔，只列这笔。
- ``listed_rows``：改或删时找到的买卖，从 1 编号。
- ``cash_rows``：账本的现金余额，一种钱一行，从不合计。
持仓表和合计表下面，``NO_CASH`` 说这张表没有现金余额；账本有查现金的工具时，改说另一句。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal

from ledger_hand.assistant.lookups import Lookup, when_text
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import (
    Asset,
    CashBalances,
    CurrencyTotals,
    Figure,
    LedgerTrade,
    MoneyAmount,
    PeriodSummary,
    Position,
    TradeFacts,
)
from ledger_hand.core.proposals import CheckOutcome, TradeCheck
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.cell_words import EMPTY_CELL, cell_names, with_money
from ledger_hand.flows.record_words import MISMATCH_CODE
from ledger_hand.ui.assistant_numbers import money_shown, shown

type Row = dict[str, str]

CHANGED_MARK = "changed"
IN_THE_LEDGER = "In the ledger"


def _when(facts: TradeFacts) -> str:
    return when_text(facts)


def _figure(
    figure: Figure | None,
    *,
    with_money: bool = True,
    write: Callable[[Decimal], str] = money_shown,
) -> str:
    """这个函数把账本给的一个数写成文字：数额加它的钱，或者说为什么没算出来。

    数额是账本算出来的钱，默认按账本页面的方式舍入（``money_shown``）。
    ``write`` 可以换写法。
    举例：351.42325119992 USD → 答 "351.42 USD"。
    举例：``with_money`` 关掉、按原样写 → 答 "43,337.11"（这一行已经写了它的钱）。
    没算出来 → 答 "not worked out: ..."；没有这个数 → 答 "-"。
    """
    if figure is None:
        return "-"
    if isinstance(figure, MoneyAmount):
        amount = write(figure.amount)
        return f"{amount} {figure.currency}" if with_money else amount
    return f"not worked out: {figure.reason}"


def _trade_cells(facts: TradeFacts) -> Row:
    return {
        "Time": _when(facts),
        "Side": facts.side.value,
        "Asset": facts.asset,
        "Quantity": shown(facts.quantity),
        "Price": f"{shown(facts.price)} {facts.quote}",
        "Total": f"{shown(facts.total)} {facts.quote}",
        "Fee": f"{shown(facts.fee)} {facts.fee_asset}",
        "Platform": facts.platform or "-",
    }


def _proposed_cells(trade: TradeFacts | TradeCard) -> Row:
    """这个函数给出一笔买卖的格子，写法同 ``_trade_cells``。

    留空的格子写成 ``EMPTY_CELL``。数和它的钱由 ``with_money`` 一起写。
    """
    if isinstance(trade, TradeFacts):
        return _trade_cells(trade)
    whole = trade.facts
    if whole is not None:
        return _trade_cells(whole)
    return {
        "Time": _card_when(trade),
        "Side": trade.side.value,
        "Asset": trade.asset,
        "Quantity": _maybe_shown(trade.quantity) or EMPTY_CELL,
        "Price": with_money(_maybe_shown(trade.price), trade.quote),
        "Total": with_money(_maybe_shown(trade.total), trade.quote),
        "Fee": with_money(_maybe_shown(trade.fee), trade.fee_asset),
        "Platform": trade.platform or "-",
    }


def _maybe_shown(value: Decimal | None) -> str | None:
    return shown(value) if value is not None else None


def _card_when(card: TradeCard) -> str:
    if card.occurred is None:
        return EMPTY_CELL
    if card.date_only:
        return card.occurred.date().isoformat()
    return card.occurred.strftime("%Y-%m-%d %H:%M")


def proposed_rows(
    numbers: Sequence[int],
    trades: Sequence[TradeFacts | TradeCard],
    checks: Sequence[TradeCheck] = (),
) -> list[Row]:
    """这个函数给每笔发出去的买卖一行，带它在原话里的编号和备注。

    账本拒了几笔（``checks``，一笔一个），或有留空的牌时，每行多一格。
    这一格说它在账本里等着，还是没被收下，和为什么。
    出处 68B3 附加第 1 条。
    账本全收下时，行和以前一样。
    """
    rows = [
        {"#": str(number), **_proposed_cells(facts), "Note": facts.note or "-"}
        for number, facts in zip(numbers, trades, strict=True)
    ]
    if len(checks) != len(rows) or all(
        c.outcome is CheckOutcome.PASSED and c.ready is not False for c in checks
    ):
        return rows
    # 放在编号旁边，这样不用把宽表横着拉就能看到。
    return [
        {"#": row["#"], IN_THE_LEDGER: _in_the_ledger(check), **row}
        for row, check in zip(rows, checks, strict=True)
    ]


def _in_the_ledger(check: TradeCheck) -> str:
    if check.outcome is CheckOutcome.PASSED and check.ready is False and check.missing:
        return (
            f"waiting ({check.proposal_id}); fill in {cell_names(check.missing)} "
            "on the ledger's page before you save it"
        )
    if check.outcome is CheckOutcome.PASSED and check.ready is False:
        # 没有留空、却还没准备好：只凭账本给的代码来选说哪句。
        problem = check.problem
        if problem is not None and problem.code == MISMATCH_CODE:
            return (
                f"waiting ({check.proposal_id}); quantity × price does not match the total: "
                "fix the figures on the ledger's page before you save it"
            )
        return (
            f"waiting ({check.proposal_id}); the ledger cannot save it as it is: "
            "see the ledger's page before you save it"
        )
    if check.outcome is CheckOutcome.PASSED:
        return f"waiting for you to confirm ({check.proposal_id})"
    return f"not taken: {check.message or check.code or 'no reason given'}"


def _realized(trade: LedgerTrade) -> str:
    shown_figure = _figure(trade.realized)
    if trade.realized_unreliable is not None:
        shown_figure += f" (not reliable: {trade.realized_unreliable})"
    if trade.dated_after_today:
        shown_figure += " (dated after today, in no sum)"
    return shown_figure


def _ledger_trade(trade: LedgerTrade) -> Row:
    return {**_trade_cells(trade.facts), "Realized": _realized(trade)}


def _group_realized(totals: CurrencyTotals) -> str:
    said = _figure(totals.realized)
    transfers = totals.realized_from_transfers
    if not (isinstance(transfers, MoneyAmount) and transfers.amount == 0):
        said += (
            f" (from sells {_figure(totals.realized_from_sells)}; cost taken out by "
            f"transfers {_figure(transfers)}, not a loss from selling)"
        )
    return said


# 每张合计表下面都说这句：用这一组自己的钱付的手续费，已经算在它的两个合计里。
# 依据是账本的 assistant-link/README.md 第 7 条。
FEES_INSIDE = "Fees paid in a group's own money are already inside its spent and received."

# 每张持仓表和合计表下面都说这句（2026-11-25 产品负责人定）。
NO_CASH = "This table holds no cash balance: the assistant cannot look up cash yet."
# 账本有查现金余额的工具时，这样的表下面改说这句。
NO_CASH_ASKABLE = (
    "This table holds no cash balance; ask how much of a money you still have, such as "
    '"how much cash do I have", to see the cash balances.'
)


def cash_rows(balances: CashBalances) -> list[Row]:
    """这个函数给出账本的现金余额，一种钱一行，照它给的写，不加总。"""
    return [
        {"Money": row.code, "Name": row.name, "Balance": f"{shown(row.balance)} {row.code}"}
        for row in balances.balances
    ]


def _summary(summary: PeriodSummary) -> list[Row]:
    rows: list[Row] = []
    for totals in summary.by_currency:
        rows.append(
            {
                "Money": totals.currency,
                "Buys": str(totals.buy_count),
                "Sells": str(totals.sell_count),
                # 这是说出口的总额加起来的，小数位本来就少，照原样显示（2026-11-28）。
                "Spent on buys": _figure(totals.spent, with_money=False, write=shown),
                "Received from sells": _figure(totals.received, with_money=False, write=shown),
                "Realized": _group_realized(totals),
                "Fees": ", ".join(f"{shown(fee.amount)} {fee.currency}" for fee in totals.fees)
                or "-",
            }
        )
        rows += [
            {
                "Money": totals.currency,
                "Buys": "-",
                "Sells": "-",
                "Spent on buys": "-",
                "Received from sells": "-",
                "Realized": f"{row.asset}: {_figure(row.realized)}, not reliable: {row.unreliable}",
                "Fees": "-",
            }
            for row in totals.by_asset
            if row.unreliable is not None
        ]
    return rows


def _position(position: Position) -> Row:
    cost = _figure(position.cost)
    if position.cost_unreliable is not None:
        cost += f" (not reliable: {position.cost_unreliable})"
    return {
        "Asset": position.asset,
        "In": position.currency,
        "Quantity": shown(position.quantity),
        "Cost": cost,
        "Unrealized": _figure(position.unrealized),
    }


def _asset(asset: Asset) -> Row:
    return {
        "Code": asset.code,
        "Name": asset.name,
        "Kind": asset.kind.value,
        "Prices trades": asset.pricing.value,
    }


def lookup_rows(lookup: Lookup) -> list[Row]:
    """这个函数给读工具查到的每笔买卖、合计、持仓或资产各一行。"""
    if lookup.tool is ToolName.LIST_TRADES:
        return [_ledger_trade(trade) for trade in lookup.trades]
    if lookup.tool is ToolName.GET_PERIOD_SUMMARY:
        return _summary(lookup.summary) if lookup.summary is not None else []
    if lookup.tool is ToolName.GET_POSITIONS:
        return [_position(position) for position in lookup.positions]
    return [_asset(asset) for asset in lookup.assets]


def _parts(facts: TradeFacts) -> Row:
    return {**_trade_cells(facts), "Note": facts.note or "-"}


def change_rows(before: LedgerTrade, after: TradeFacts | None) -> list[Row]:
    """这个函数给出改一笔的表：一个部分一行，改前改后并排，变了的标出来。

    删一笔时只列这笔。
    """
    was = _parts(before.facts)
    if after is None:
        return [{"Part": part, "In the ledger": value} for part, value in was.items()]
    will = _parts(after)
    return [
        {
            "Part": part,
            "Before": value,
            "After": will[part],
            "Changes": CHANGED_MARK if will[part] != value else "",
        }
        for part, value in was.items()
    ]


def listed_rows(trades: Sequence[LedgerTrade]) -> list[Row]:
    """这个函数给出找到的买卖，按程序列出的先后从 1 编号。"""
    return [
        {"#": str(number), **_ledger_trade(trade)} for number, trade in enumerate(trades, start=1)
    ]
