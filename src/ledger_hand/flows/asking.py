"""这个文件管一件事：助手用四个只读工具问账本，只按人说的范围缩小。

助手的模型选一个只读工具，照抄人的原话。这个文件把它变成账本答得了的查询。
list_assets 和 get_positions 不带条件，原样去问。
list_trades 和 get_period_summary 可以按时段、资产、买卖方向缩小。
时段由程序读成天数（core.time_range）。读不懂、指好几段时间、全在将来的话，
不去猜，也不问账本。这时由程序告诉人是哪几个字、为什么（ProgramWords）。
没说时段就是全部时间。资产和方向要和人的原话对一遍（assistant.narrowing）。
人没要的就不用，并在表头说明。人说的资产账本里没有，也由程序说。
两个资产共用一个代号（一个币一只股票），就把两个都点名，不替人选。

这个文件不管模型怎么选工具，那是 assistant 的事。
账本给的每个数字都原样保留。时钟、时区和设置都从外面传进来。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ledger_hand.assistant.judging import Accepted, Misstep, judge
from ledger_hand.assistant.lookups import Conditions, Lookup, latest_trades
from ledger_hand.assistant.narrowing import (
    AssetDropped,
    AssetUsed,
    NoSuchAsset,
    SideDropped,
    check_asset,
    check_side,
)
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import PeriodRequest, TradeFilter
from ledger_hand.core.ledger_table import same_code_words, same_codes
from ledger_hand.core.time_range import Period, PeriodRefusal, PeriodRefused, read_period
from ledger_hand.core.trade import Side
from ledger_hand.ports import LedgerPort, ToolCall

READ_TOOLS = frozenset(
    {
        ToolName.LIST_ASSETS,
        ToolName.LIST_TRADES,
        ToolName.GET_PERIOD_SUMMARY,
        ToolName.GET_POSITIONS,
    }
)
NARROWED_TOOLS = frozenset({ToolName.LIST_TRADES.value, ToolName.GET_PERIOD_SUMMARY.value})

_PERIOD_WORDS = {
    PeriodRefusal.UNKNOWN_WORDING: (
        "I could not read {word!r} as a stretch of time, so I looked nothing up. "
        "Please say it another way, such as '10月', 'last week' or '最近7天'."
    ),
    PeriodRefusal.AMBIGUOUS: (
        "{word!r} can mean more than one stretch of time, so I looked nothing up. "
        "Please say which one, with the year, such as '2025年12月'."
    ),
    PeriodRefusal.IN_THE_FUTURE: (
        "{word!r} lies in the future, so there is nothing in the ledger to look up yet."
    ),
}
_NO_SUCH_ASSET = "The ledger has no asset called {word!r}, so I looked nothing up."


@dataclass(frozen=True)
class ProgramWords:
    """程序自己回答人，不去问账本。"""

    words: str


def judge_read(call: ToolCall, user_said: Sequence[str]) -> tuple[Accepted | Misstep, str | None]:
    """这个函数先把资产从工具调用里拿出来单独返回，再按普通调用去判断。

    资产不是文字就留在里面，判断时仍算错一步。空白的资产算没给。
    """
    arguments = dict(call.arguments)
    asset = arguments.get("asset")
    if not isinstance(asset, str):
        return judge(call, user_said), None
    del arguments["asset"]
    verdict = judge(ToolCall(name=call.name, arguments=arguments), user_said)
    return verdict, (asset if asset.strip() else None)


@dataclass(frozen=True)
class _Said:
    """人刚说的话、上一次说的话，加上当前时刻和时区。"""

    now_words: str
    before: str | None
    now: datetime
    zone: str


def look_up(
    accepted: Accepted,
    asset: str | None,
    ledger: LedgerPort,
    user_said: Sequence[str],
    *,
    now: datetime,
    zone: str,
) -> Lookup | ProgramWords:
    """这个函数按 accepted 里的只读工具去问账本，asset 是模型给的原样。

    什么时候出错：时段读不懂、资产不存在等情况，不问账本，返回 ProgramWords。
    """
    if accepted.tool is ToolName.GET_POSITIONS:
        return Lookup(tool=accepted.tool, positions=ledger.positions())
    if accepted.tool is ToolName.LIST_ASSETS:
        return Lookup(tool=accepted.tool, assets=ledger.list_assets())
    said = _Said(user_said[-1], user_said[-2] if len(user_said) > 1 else None, now, zone)
    conditions = _conditions(accepted, asset, ledger, said)
    if isinstance(conditions, ProgramWords):
        return conditions
    period = conditions.period
    first, last = (period.first_day, period.last_day) if period is not None else (None, None)
    if accepted.tool is ToolName.GET_PERIOD_SUMMARY:
        request = PeriodRequest(first_day=first, last_day=last, asset=conditions.asset)
        summary = ledger.period_summary(request)
        return Lookup(
            tool=accepted.tool,
            conditions=conditions,
            summary=summary,
            trade_count=summary.trade_count,
        )
    trade_filter = TradeFilter(
        first_day=first, last_day=last, asset=conditions.asset, side=conditions.side
    )
    listed = ledger.list_trades(trade_filter)
    return Lookup(
        tool=accepted.tool,
        conditions=conditions,
        trades=latest_trades(listed.trades),
        trade_count=len(listed.trades),
        cut=listed.cut,
    )


def _conditions(
    accepted: Accepted, asset: str | None, ledger: LedgerPort, said: _Said
) -> Conditions | ProgramWords:
    """这个函数返回查询用的时段、资产、方向，或者程序要说的话。"""
    side = accepted.arguments.get("side") if accepted.tool is ToolName.LIST_TRADES else None
    return _found_conditions(accepted.arguments.get("period"), asset, side, ledger, said)


def find_conditions(
    period: str | None,
    asset: str | None,
    side: str | None,
    ledger: LedgerPort,
    user_said: Sequence[str],
    *,
    now: datetime,
    zone: str,
) -> Conditions | ProgramWords:
    """这个函数把模型给的时段、资产、方向变成找买卖的条件，给改动或删除买卖的工具用。

    做法和只读工具一样：时段已判断过是人的原话，读成天数，读不懂就由程序说明。
    资产和方向要和人的原话对一遍，人没要的就丢掉并说一句为什么。None 表示没给。
    """
    said = _Said(user_said[-1], user_said[-2] if len(user_said) > 1 else None, now, zone)
    return _found_conditions(period, asset, side, ledger, said)


def _found_conditions(
    words: str | None, asset: str | None, given_side: str | None, ledger: LedgerPort, said: _Said
) -> Conditions | ProgramWords:
    not_narrowed: list[str] = []
    period: Period | None = None
    if words is not None:
        reading = read_period(words, said.now, said.zone)
        if isinstance(reading, PeriodRefused):
            return ProgramWords(_PERIOD_WORDS[reading.reason].format(word=words))
        period = reading
    code: str | None = None
    if asset is not None:
        listed = ledger.list_assets()
        checked = check_asset(asset, listed, said.now_words, said.before)
        if isinstance(checked, NoSuchAsset):
            return ProgramWords(_NO_SUCH_ASSET.format(word=checked.word))
        if isinstance(checked, AssetDropped):
            not_narrowed.append(checked.why)
        if isinstance(checked, AssetUsed):
            shared = next((same for same in same_codes(listed) if same.code == checked.code), None)
            if shared is not None:
                return ProgramWords(same_code_words(shared))
            code = checked.code
    side: Side | None = None
    if given_side is not None:
        side_checked = check_side(given_side, said.now_words, said.before)
        if isinstance(side_checked, SideDropped):
            not_narrowed.append(side_checked.why)
        else:
            side = side_checked.side
    return Conditions(period=period, asset=code, side=side, not_narrowed=tuple(not_narrowed))
