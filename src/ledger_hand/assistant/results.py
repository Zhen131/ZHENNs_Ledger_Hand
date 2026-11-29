"""这个文件管一件事：程序把一次工具调用的结果，写成 JSON 文字交还给模型。

结果有三类：账本的资产、持仓、买卖或汇总；一条提议到哪了；程序自己的回答。
程序自己的回答带一个 status 词，让模型照着办：
- not_connected：这个工具的活还没做；no_proposal：这场聊天里没有提议可问。
- wrong_step：调用没被收下，problem 说为什么；ledger_error：账本拒了，带它的码和话。
- not_run：调用没执行；answered_by_program：程序已经自己告诉了用户。
- 记账、改或删的结局，只给一个词，不带数字，剩下的由程序告诉用户。

数一律写成精确的十进制文字，不写成 JSON 数，所以模型读到的就是账本的位数。
钱永远写在数旁边；没算出来的数，写成原因。
这个文件不管给用户看的表和话，那是 lookups.py 的事。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal

from ledger_hand.assistant.judging import Misstep
from ledger_hand.assistant.lookups import Conditions, Lookup
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import (
    MOST_TRADES_LISTED,
    Asset,
    CurrencyTotals,
    Figure,
    LedgerTrade,
    MoneyAmount,
    PeriodSummary,
    Position,
)
from ledger_hand.core.proposals import ProposalState
from ledger_hand.ports import LedgerError, LedgerErrorKind


def _text(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _number(value: Decimal) -> str:
    return format(value, "f")


def _figure(figure: Figure) -> dict[str, str]:
    if isinstance(figure, MoneyAmount):
        return {"amount": _number(figure.amount), "currency": figure.currency}
    return {"not_worked_out": figure.reason}


def assets_text(assets: Sequence[Asset]) -> str:
    """这个函数写账本里的资产。"""
    return _text(
        {
            "assets": [
                {
                    "id": asset.id,
                    "code": asset.code,
                    "name": asset.name,
                    "kind": asset.kind.value,
                    "prices_trades": asset.pricing.value,
                }
                for asset in assets
            ]
        }
    )


def _position_entry(position: Position) -> dict[str, object]:
    # "bought_with" 这个名字为模型保留（68B2 第 11 部分）：
    # 现在里面放的是资产自己的钱，持仓的每个数都用它计。
    entry: dict[str, object] = {
        "asset": position.asset,
        "bought_with": position.currency,
        "quantity": _number(position.quantity),
        "cost": _figure(position.cost),
        "unrealized_profit": _figure(position.unrealized),
    }
    if position.cost_unreliable is not None:
        entry["cost_not_reliable"] = position.cost_unreliable
    return entry


def positions_text(positions: Sequence[Position]) -> str:
    """这个函数写手里持有的东西：每个资产一条，每个数都用资产自己的钱计。"""
    return _text({"positions": [_position_entry(position) for position in positions]})


def _trade_entry(trade: LedgerTrade) -> dict[str, object]:
    facts = trade.facts
    entry: dict[str, object] = {
        "id": trade.id,
        "time": facts.day.isoformat() if facts.date_only else facts.occurred.isoformat(),
        "side": facts.side.value,
        "asset": facts.asset,
        "quantity": _number(facts.quantity),
        "price": _number(facts.price),
        "total": _number(facts.total),
        "priced_in": facts.quote,
        "fee": _number(facts.fee),
        "fee_in": facts.fee_asset,
        "platform": facts.platform,
        "note": facts.note,
    }
    if facts.date_only:
        entry["date_only"] = True
    if trade.realized is not None:
        entry["realized_profit"] = _figure(trade.realized)
    if trade.realized_unreliable is not None:
        entry["realized_profit_not_reliable"] = trade.realized_unreliable
    if trade.dated_after_today:
        entry["dated_after_today"] = True
    return entry


def _sum(figure: Figure) -> object:
    """这个函数写一组的和：只有数字，或者没算出来的原因。"""
    if isinstance(figure, MoneyAmount):
        return _number(figure.amount)
    return {"not_worked_out": figure.reason}


def _group_entry(totals: CurrencyTotals, *, several: bool) -> dict[str, object]:
    entry: dict[str, object] = {
        "currency": totals.currency,
        "spent_on_buys": _sum(totals.spent),
        "received_from_sells": _sum(totals.received),
        "realized_profit": _figure(totals.realized),
    }
    # 只有一组钱时，汇总自己的笔数和手续费就够了。
    # 有两组以上时，每组各说各的（68B2 第 7 部分）。
    if several:
        entry["buy_count"] = totals.buy_count
        entry["sell_count"] = totals.sell_count
        entry["fees"] = [_figure(fee) for fee in totals.fees]
    transfers = totals.realized_from_transfers
    if not (isinstance(transfers, MoneyAmount) and transfers.amount == 0):
        entry["realized_from_sells"] = _figure(totals.realized_from_sells)
        entry["cost_taken_out_by_transfers"] = _figure(transfers)
    unreliable = [row for row in totals.by_asset if row.unreliable is not None]
    if unreliable:
        entry["realized_not_reliable"] = [
            {"asset": row.asset, "realized_profit": _figure(row.realized), "why": row.unreliable}
            for row in unreliable
        ]
    return entry


def _summary_data(summary: PeriodSummary) -> dict[str, object]:
    several = len(summary.by_currency) > 1
    return {
        "trade_count": summary.trade_count,
        "by_currency": [_group_entry(totals, several=several) for totals in summary.by_currency],
        "fees": [_figure(fee) for fee in summary.fees],
    }


def _conditions_data(conditions: Conditions) -> dict[str, object]:
    period = conditions.period
    data: dict[str, object] = {
        "from": period.first_day.isoformat() if period else "all time",
        "to": period.last_day.isoformat() if period else "all time",
        "asset": conditions.asset or "all assets",
        "side": conditions.side.value if conditions.side else "buys and sells",
    }
    if conditions.not_narrowed:
        data["not_narrowed"] = list(conditions.not_narrowed)
    return data


def lookup_text(lookup: Lookup) -> str:
    """这个函数写读工具查到的东西，交给模型的样子：只含显示出来的买卖，不多。

    买卖清单或汇总，带着查询用的条件；买卖清单还带总笔数和显示的笔数。
    持仓和资产，照 positions_text 和 assets_text 的写法。
    """
    if lookup.tool is ToolName.GET_POSITIONS:
        return positions_text(lookup.positions)
    if lookup.tool is ToolName.LIST_ASSETS:
        return assets_text(lookup.assets)
    data: dict[str, object] = {}
    if lookup.conditions is not None:
        data["conditions"] = _conditions_data(lookup.conditions)
    if lookup.summary is not None:
        data.update(_summary_data(lookup.summary))
    else:
        data["trade_count"] = lookup.trade_count
        data["shown"] = len(lookup.trades)
        if lookup.cut:
            data["only_the_latest_taken"] = MOST_TRADES_LISTED
        data["trades"] = [_trade_entry(trade) for trade in lookup.trades]
    return _text(data)


def _state_entry(state: ProposalState) -> dict[str, object]:
    entry: dict[str, object] = {"proposal": state.proposal_id, "status": state.status.value}
    if state.reason is not None:
        entry["void_reason"] = state.reason
    if state.message is not None:
        entry["message"] = state.message
    return entry


def status_text(states: Sequence[ProposalState]) -> str:
    """这个函数写最近发出的那些提议到哪了：一条就写一条，几条就逐条写。

    几条提议（一次记了不止一笔买卖）在 proposals 下逐条说。
    status 在大家一致时就是那个状态，不一致时是 mixed；proposal 是第一条。

    什么时候出错：一条提议也没有，抛 ValueError。
    """
    if not states:
        raise ValueError("there is at least one proposal to say")
    data = _state_entry(states[0])
    if len(states) > 1:
        statuses = {state.status for state in states}
        data["status"] = states[0].status.value if len(statuses) == 1 else "mixed"
        data.pop("void_reason", None)
        data.pop("message", None)
        data["proposals"] = [_state_entry(state) for state in states]
    return _text(data)


def not_connected_text() -> str:
    """这个函数写对「活还没做」的工具的回答。"""
    return _text({"status": "not_connected", "message": "This feature is not connected yet."})


def no_proposal_text() -> str:
    """这个函数写这场聊天没提过议、却被问到提议时的回答。"""
    return _text({"status": "no_proposal", "message": "No proposal has been made in this chat."})


def misstep_text(misstep: Misstep) -> str:
    """这个函数写对没被收下的调用的回答：它错在哪。"""
    return _text({"status": "wrong_step", "kind": misstep.kind.value, "problem": misstep.detail})


def period_misstep_text(misstep: Misstep, said: str) -> str:
    """这个函数写对「不是用户原话」的时间的回答：错在哪，和用户的原话。

    said 是用户刚说的话，原样；程序算出来的东西（日期、区间）一概不加。
    """
    return _text(
        {
            "status": "wrong_step",
            "kind": misstep.kind.value,
            "problem": misstep.detail,
            "user_said": said,
            "how": (
                "Copy the time from user_said exactly as it is written there, in the "
                "language the user wrote it in: English words stay English, Chinese words "
                "stay Chinese. Do not translate it and do not turn it into a date."
            ),
        }
    )


# 两种失败的含义，光看码说不清（账本的 assistant-link/README.md 第 4、5 条）。
_MEANINGS = {
    LedgerErrorKind.TIMED_OUT: (
        "The ledger did not answer in time. A proposal may still have reached it: do not "
        "send it again; ask the user to look at the ledger's pending list first."
    ),
    LedgerErrorKind.RESULT_UNKNOWN: (
        "The ledger page may have been reloaded, so the result of this proposal can no "
        "longer be looked up. This does not mean it was not saved; ask the user to look "
        "at the ledger."
    ),
}


def ledger_error_text(error: LedgerError) -> str:
    """这个函数写对账本拒绝的调用的回答。"""
    data = {"status": "ledger_error", "code": error.code, "message": error.message}
    meaning = _MEANINGS.get(error.kind)
    if meaning is not None:
        data["what_it_means"] = meaning
    return _text(data)


def not_run_text() -> str:
    """这个函数写对没执行的调用的回答：同一步里另一个调用转去记账了。"""
    return _text({"status": "not_run", "message": "Not run: this step went to recording."})


def answered_by_program_text(words: str) -> str:
    """这个函数写对一个调用的回答：之后程序自己告诉了用户一些话。"""
    return _text({"status": "answered_by_program", "message": words})


def skipped_text() -> str:
    """这个函数写对没执行的调用的回答：程序在这一步里已经答了用户。"""
    return _text({"status": "not_run", "message": "Not run: the program answered the user."})


def recording_text(ending: str) -> str:
    """这个函数写对记账调用的回答：程序接手的记账是怎么结束的。"""
    return _text(
        {
            "status": ending,
            "message": "The program took this over and has told the user where it stands.",
        }
    )


def editing_text(ending: str) -> str:
    """这个函数写对改或删调用的回答：程序接手的修改是怎么结束的。"""
    return _text(
        {
            "status": ending,
            "message": "The program took this over and has told the user where it stands.",
        }
    )


def not_done_text() -> str:
    """这个函数写对没执行的调用的回答：同一步里另一个调用要改或删，一次只办一个。"""
    return _text(
        {
            "status": "not_run",
            "message": "Not run: one change or deletion at a time; the program told the user.",
        }
    )
