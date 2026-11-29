"""这个文件管一件事：判模型改或删一笔买卖的调用，程序从里面拿什么，或错在哪。

模型用 period、asset、side 指出是哪一笔；改的话还给 field（选的）和 new_value（抄的）。
judge_edit 照 judging.py 的办法判，但先拿出两个参数。
- trade：不读就丢，不算错步。程序从不采用模型指的是哪一笔。
- asset：单独留着，之后拿用户的话核对（narrowing.py）。
所以模型自己写的日期，或不是用户原话的新值，都是错步。

一个决定：模型只是给用户说的日期加上今年的年份，就放行（this_year_read）。
回话里会说这个日期按今年读。别的年份，或年份之外也改了的日期，仍是错步。
2026-11-27 定（派活会话定的）。

这个文件不管怎么找到那笔买卖、怎么发提议，那在 flows/editing.py。
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ledger_hand.assistant.judging import Accepted, Misstep, MisstepKind, judge, judge_argument
from ledger_hand.assistant.period_cuts import cut_misstep, is_cut
from ledger_hand.assistant.tools import FIELD_CHOICES, ToolName
from ledger_hand.core.time_range import Period, read_period
from ledger_hand.core.zones import zone_named
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.ports import ToolCall

EDIT_TOOLS = frozenset({ToolName.PROPOSE_TRADE_UPDATE.value, ToolName.PROPOSE_TRADE_DELETE.value})


@dataclass(frozen=True, kw_only=True)
class EditCall:
    """这个类是一次被收下的改或删调用：程序接着办的那些东西。

    period 和 new_value 是用户的原话；asset 是模型的词，还没核对。
    side 是选的；field 是 FIELD_CHOICES 之一，删除时是 None。
    this_year 是模型加在用户日期上、被当作今年放行的那一年；
    日期是照抄的就是 None。
    """

    tool: ToolName
    period: str | None = None
    asset: str | None = None
    side: str | None = None
    field: str | None = None
    new_value: str | None = None
    this_year: int | None = None


@dataclass(frozen=True, kw_only=True)
class WrongParts:
    """这个类说明一次错步的调用里，时间和新值是不是各自单独错了。

    field_taken 说明调用给的 field 在清单里；给了才去判新值。
    """

    period_wrong: bool
    field_taken: bool
    new_value_wrong: bool


@dataclass(frozen=True, kw_only=True)
class ThisYear:
    """这个类是模型在用户日期上加了今年年份后写出的日期。

    yours 是用户自己说的日期，去掉了年份；year 是加上的那一年。
    举例："8月3号" 和 2026。
    """

    yours: str
    year: int


# 一句话里任何地方说了年份的各种写法。
# 只要说了，模型加在日期上的年份就绝不放行。多一种写法，就多加一个分支。
YEAR_SAID = re.compile(
    r"今年|去年|前年|明年|后年|上一年|大前年|大后年"
    r"|[0-9０-９零〇一二两三四五六七八九十]+\s*年"
    r"|(?i:\b(?:this|last|next)\s+year\b)"
    r"|(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])"
)

_CHINESE_DIGITS = "〇一二三四五六七八九"


def _year_forms(year: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """这个函数列出年份写在日期前面、后面的各种写法。举例：2026 年 → "2026年"、", 2026"。"""
    words = "".join(_CHINESE_DIGITS[int(digit)] for digit in str(year))
    before = (
        f"{year}年",
        f"{year} 年",
        f"{year}-",
        f"{year}/",
        f"{year}.",
        f"{year % 100:02d}年",
        f"{words}年",
        f"{words.replace('〇', '零')}年",
    )
    return before, (f", {year}", f" {year}")


def this_year_read(
    period: str, user_said: Sequence[str], *, now: datetime, zone: str
) -> ThisYear | None:
    """这个函数问 period 是不是用户的日期加了今年年份；是就给用户的日期，否则 None。

    今年是 now 在 zone 里的年份。拿掉一种年份写法后，剩下的要在用户的话里找到。
    找到它的句子里不许说年份（YEAR_SAID），读出的日子还要和 period 一样。

    举例，在 2026-11-27 这天：
    用户说「把8月3号那笔BTC删掉」，period 是 "2026年8月3号" → 答 "8月3号"。
    period 是 "2026年12月5号" → 答 None，因为用户的 "12月5号" 还读不成一天。
    用户说「把去年8月3号那笔……」，period 是 "2026年8月3号" → 答 None。
    """
    year = now.astimezone(zone_named(zone)).year
    written = period.strip()
    before, after = _year_forms(year)
    rests = [written.removeprefix(form) for form in before if written.startswith(form)]
    rests += [written.removesuffix(form) for form in after if written.endswith(form)]
    theirs = read_period(written, now, zone)
    if not rests or not isinstance(theirs, Period):
        return None
    for rest in (one.strip() for one in rests):
        if not rest:
            continue
        found = [said for said in user_said if isinstance(Passage(said).find(rest), Piece)]
        if not found or any(YEAR_SAID.search(said) for said in found):
            continue
        mine = read_period(rest, now, zone)
        same = isinstance(mine, Period) and (mine.first_day, mine.last_day) == (
            theirs.first_day,
            theirs.last_day,
        )
        if same:
            return ThisYear(yours=rest, year=year)
    return None


def _period_not_copied(call: ToolCall, user_said: Sequence[str]) -> str | None:
    """这个函数给出 call 的 period，条件是它是文字、而且不是用户的原话；否则 None。"""
    period = call.arguments.get("period")
    if call.name not in EDIT_TOOLS or not isinstance(period, str) or not period.strip():
        return None
    problem = judge_argument(ToolName(call.name), "period", call.arguments, user_said)
    if problem is None or problem.kind is not MisstepKind.NOT_COPIED:
        return None
    return period


def _let_through(
    call: ToolCall, user_said: Sequence[str], now: datetime, zone: str
) -> tuple[ToolCall, int] | None:
    """这个函数在模型只给用户日期加了今年年份时，给出换成用户日期的调用和那一年。

    不是这种情况就返回 None。
    """
    period = _period_not_copied(call, user_said)
    if period is None:
        return None
    read = this_year_read(period, user_said, now=now, zone=zone)
    if read is None:
        return None
    arguments = {**call.arguments, "period": read.yours}
    return ToolCall(name=call.name, arguments=arguments), read.year


def date_not_copied(
    call: ToolCall, user_said: Sequence[str], *, now: datetime, zone: str
) -> str | None:
    """这个函数给出 call 写的、不是用户原话又没被放行的那个日期。

    没有这样的日期就返回 None。
    就是说日期是照抄的、是从更长的时间里切出来的（另有说法），或者已按今年放行。
    """
    period = _period_not_copied(call, user_said)
    if period is None or _let_through(call, user_said, now, zone) is not None:
        return None
    return period


def judge_edit(
    call: ToolCall,
    user_said: Sequence[str],
    *,
    now: datetime | None = None,
    zone: str | None = None,
) -> EditCall | Misstep:
    """这个函数判一次 propose_trade_update 或 propose_trade_delete 的调用。

    给了 now 和 zone，模型只加了今年年份的日期会放行。
    放行时，调用换上用户的日期再判一遍。

    什么时候出错：调用的工具不是这两个，抛 ValueError。别的错返回 Misstep。
    """
    verdict = _judged(call, user_said)
    if now is None or zone is None or not isinstance(verdict, Misstep):
        return verdict
    through = _let_through(call, user_said, now, zone)
    if through is None:
        return verdict
    again = _judged(through[0], user_said)
    if isinstance(again, EditCall):
        return dataclasses.replace(again, this_year=through[1])
    return again


def _judged(call: ToolCall, user_said: Sequence[str]) -> EditCall | Misstep:
    if call.name not in EDIT_TOOLS:
        raise ValueError(f"{call.name!r} neither changes nor deletes a trade")
    arguments = {name: value for name, value in call.arguments.items() if name != "trade"}
    asset = arguments.get("asset")
    if isinstance(asset, str):
        del arguments["asset"]
    verdict = judge(ToolCall(name=call.name, arguments=arguments), user_said)
    if isinstance(verdict, Misstep):
        return verdict
    return _taken(verdict, asset if isinstance(asset, str) and asset.strip() else None)


def judge_edit_at(
    call: ToolCall, user_said: Sequence[str], *, now: datetime, zone: str
) -> EditCall | Misstep:
    """这个函数和 judge_edit 一样判，另外把从更长的时间里切出来的时间也算错步。程序实际用它。"""
    verdict = judge_edit(call, user_said, now=now, zone=zone)
    period = verdict.period if isinstance(verdict, EditCall) else None
    if period is not None and is_cut(period, user_said, now, zone):
        return cut_misstep(period)
    return verdict


def _taken(accepted: Accepted, asset: str | None) -> EditCall:
    given = accepted.arguments
    return EditCall(
        tool=accepted.tool,
        period=given.get("period"),
        asset=asset,
        side=given.get("side"),
        field=given.get("field"),
        new_value=given.get("new_value"),
    )


def wrong_parts(
    call: ToolCall, user_said: Sequence[str], *, now: datetime, zone: str
) -> WrongParts:
    """这个函数问 call 的时间和新值是不是各自单独错了。

    时间或新值没给、或给的是空白，不算错：它没给。
    从更长的时间里切出来的时间算错。
    模型只加了今年年份的不算错（this_year_read），除非用户那个日期本身是切出来的。
    一次错步之后，程序用它告诉用户哪一样没法用（flows/editing.py）。
    """
    tool = ToolName(call.name)
    given = call.arguments
    period = given.get("period")
    through = _let_through(call, user_said, now, zone)
    if through is not None:
        period = through[0].arguments.get("period")
    return WrongParts(
        period_wrong=_given(period)
        and (
            (through is None and judge_argument(tool, "period", given, user_said) is not None)
            or (isinstance(period, str) and is_cut(period, user_said, now, zone))
        ),
        field_taken=given.get("field") in FIELD_CHOICES,
        new_value_wrong=tool is ToolName.PROPOSE_TRADE_UPDATE
        and _given(given.get("new_value"))
        and judge_argument(tool, "new_value", given, user_said) is not None,
    )


def _given(value: object) -> bool:
    return not (value is None or (isinstance(value, str) and not value.strip()))
