"""这个文件管一件事：程序改或删一笔买卖时自己说的话，和带的表。

这些话没有一句是模型写的，里面每个数不是账本的、用户的，就是程序算的。
每个函数写出一种结局的整段回话：一句固定的英文，下面一行一行的表。
各种结局是哪个函数，看函数自己的说明。

一个决定：改后、改前或要删的那笔，不在回话里再说一遍。
页面在回话下面用表摆出来，和记账的数字一样。2026-11-28 定。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from ledger_hand.assistant.lookups import Conditions, conditions_lines, trade_row, when_text
from ledger_hand.assistant.new_values import FIELD_WORDS, Fixes, TakenAs
from ledger_hand.core.chinese import CHINESE_CHARACTER
from ledger_hand.core.ledger_records import LedgerTrade, TradeFacts
from ledger_hand.core.time_range import Period, read_period
from ledger_hand.core.trade import Amount
from ledger_hand.core.zones import zone_named
from ledger_hand.extraction.passage import Passage, Piece

NO_CONDITIONS = (
    "Please say which trade you mean: the day it was on, and the asset, such as "
    "'10月6号那笔BTC'. Nothing was proposed."
)
CANCELLED = "Cancelled: nothing was proposed."
NOTHING_TO_CHANGE = "The trade already has that value, so there is nothing to change."
GONE = (
    "That trade is no longer in the ledger as it was listed, so nothing was proposed. "
    "Please say again which trade you mean."
)
# 账本自己的第 4 条规矩（assistant-link/README.md）：
# 一个没及时答复的提议，可能已经到了账本，所以永不重发。
MAYBE_SENT = (
    "The ledger did not answer in time, so this may already be waiting there. Nothing "
    "was sent again. Please look at the ledger's pending list first."
)
PERIOD_AGAIN = (
    "I could not tell which day's trade you mean, so nothing was proposed. "
    "Please say it again with the date, such as '9月25号那笔ADA'."
)
# 模型给用户的日期加了今年的年份，日期被当作今年读时，加在回话里（2026-11-27）。
# 要找的是 "read as this year" 这几个字。
THIS_YEAR_WORDS = "The date was read as this year ({year})."
# 模型写的日期不是用户原话、又没放行时说的话（2026-11-27）。
# 要找的是 "Dates are taken only as you said them" 这几个字。
DATE_NOT_AS_SAID = (
    'I could not use the date: the assistant wrote "{written}", but you said "{yours}". '
    "Dates are taken only as you said them. Please say it again with the date as you "
    'mean it, such as "{example}".'
)
# 日期开头或结尾的年份，哪一年都行。拿掉之后剩下的，去用户的话里找。
_ANY_YEAR = re.compile(
    r"^\s*(?:[0-9]{4}\s*年|[0-9]{2}年|[〇零一二三四五六七八九]{4}年|[0-9]{4}[-/.])"
    r"|,?\s*[0-9]{4}\s*$"
)
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
# 找例子日期最多往回找几年：够跨过一个 2 月 29 日。
_YEARS_BACK = 8
# 新数字带了含糊的钱词，被当成这一栏现在用的钱，修改照常办时，
# 加在回话里（2026-11-28）。要找的是 "may mean USDT or the US dollar" 这几个字。
VAGUE_TAKEN_WORDS = (
    '"{unit}" may mean USDT or the US dollar; it was taken as {code}, what the {field} is in now.'
)
VALUE_AGAIN = (
    "I could not tell what you want it changed to, so nothing was proposed. "
    "Please say again what the new value is, as you would write it."
)
_PICK_QUESTION = (
    "Which one do you mean? Answer with its number, such as '2' or '第二笔', or say 'cancel'."
)


def _n(value: Decimal) -> str:
    return format(value, "f")


def _found_by(conditions: Conditions) -> list[str]:
    return ["Found by:", *(f"  {line}" for line in conditions_lines(conditions))]


def _numbered(trades: Sequence[LedgerTrade]) -> list[str]:
    return [f"  {number}. {trade_row(trade)}" for number, trade in enumerate(trades, start=1)]


def picking_words(conditions: Conditions, trades: Sequence[LedgerTrade], why: str = "") -> str:
    """这个函数写多笔买卖符合时的回话：编号清单，和问选哪一笔。"""
    lines = [*([why] if why else []), f"{len(trades)} trades match:"]
    lines += _found_by(conditions)
    lines += _numbered(trades)
    lines.append(_PICK_QUESTION)
    return "\n".join(lines)


def too_many_words(conditions: Conditions, count: int, latest: Sequence[LedgerTrade]) -> str:
    """这个函数写符合的买卖比能列的多时的回话：列出最近的，请用户说得更具体。

    这时没有提议在等。
    """
    lines = [f"{count} trades match; these are the latest {len(latest)}:"]
    lines += _found_by(conditions)
    lines += [f"  {trade_row(trade)}" for trade in latest]
    lines.append(
        "That is too many to choose from. Please say more about which trade you mean: "
        "the day, the asset, or buy or sell. Nothing was proposed."
    )
    return "\n".join(lines)


_AMOUNT_WORDS = {Amount.QUANTITY: "quantity", Amount.PRICE: "price", Amount.TOTAL: "total"}


def choosing_words(trade: LedgerTrade, fixes: Fixes, why: str = "") -> str:
    """这个函数写数量乘成交价对不上成交金额时的回话：几种改回去的办法，问选哪种。"""
    facts = trade.facts
    changed = _AMOUNT_WORDS[fixes.changed]
    lines = [*([why] if why else [])]
    lines.append(
        f"With only the {changed} changed, quantity times price no longer matches the total. "
        "Which should change with it?"
    )
    lines.append(f"  The trade: {trade_row(trade)}")
    for number, fix in enumerate(fixes.fixes, start=1):
        follows = _AMOUNT_WORDS[fix.follows]
        new = {Amount.QUANTITY: fix.quantity, Amount.PRICE: fix.price, Amount.TOTAL: fix.total}
        unit = facts.asset if fix.follows is Amount.QUANTITY else facts.quote
        lines.append(
            f"  {number}. the {follows} becomes {_n(new[fix.follows])} {unit} "
            f"(quantity {_n(fix.quantity)} {facts.asset}, price {_n(fix.price)} {facts.quote}, "
            f"total {_n(fix.total)} {facts.quote})"
        )
    names = " or ".join(f"'{_AMOUNT_WORDS[fix.follows]}'" for fix in fixes.fixes)
    numbers = " or ".join(str(number) for number in range(1, len(fixes.fixes) + 1))
    lines.append(f"Answer {numbers}, or {names}, or say 'cancel'.")
    return "\n".join(lines)


def _parts(facts: TradeFacts) -> list[tuple[str, str]]:
    return [
        ("time", when_text(facts)),
        ("side", facts.side.value),
        ("asset", facts.asset),
        ("quantity", _n(facts.quantity)),
        ("price", f"{_n(facts.price)} {facts.quote}"),
        ("total", f"{_n(facts.total)} {facts.quote}"),
        ("fee", f"{_n(facts.fee)} {facts.fee_asset}"),
        ("platform", facts.platform or "-"),
        ("note", facts.note or "-"),
    ]


def change_lines(before: LedgerTrade, after: TradeFacts | None) -> list[str]:
    """这个函数把一次修改前后并排写出，或把要删的那笔写成一行。

    修改：一个表头，每个部分一行，有变的部分打上记号：
    "  platform | OKX | Binance  <- changed"。
    删除：那笔买卖一行："  2026-09-25 20:37 | buy | ADA | 640 | ..."。
    """
    if after is None:
        return [f"  {trade_row(before)}"]
    lines = ["  part | before | after"]
    for (name, was), (_, now) in zip(_parts(before.facts), _parts(after), strict=True):
        mark = "  <- changed" if was != now else ""
        lines.append(f"  {name} | {was} | {now}{mark}")
    return lines


def sent_words(proposal: str, conditions: Conditions, after: TradeFacts | None) -> str:
    """这个函数写提议已进账本、在那里等确认时的回话，和这笔买卖是怎么找到的。

    举例：删除时，先说 "I asked the ledger to delete this trade. ..."，
    再接 "Found by:" 和各行。
    after 是改的那笔提议的新样子，删除时是 None。买卖本身在页面的表里。

    为什么：以前回话把前后逐行说一遍，下面的表又说一遍。
    记账的回话从不说数字，数字在表里。2026-11-28 定。
    """
    if after is None:
        first = (
            f"I asked the ledger to delete this trade. It waits there as {proposal} until "
            "you confirm it; nothing is deleted before that."
        )
    else:
        first = (
            f"I asked the ledger to change this trade. It waits there as {proposal} until "
            "you confirm it; nothing changes before that."
        )
    return "\n".join([first, *_found_by(conditions)])


def not_found_words(conditions: Conditions) -> str:
    """这个函数写没有买卖符合时的回话，和找的是什么。不会放宽范围再找。"""
    return "\n".join(["No trade matches, so nothing was proposed.", *_found_by(conditions)])


def refused_words(message: str) -> str:
    """这个函数写账本的检查拒了这个提议时的回话：原因，和没有东西在等确认。"""
    return f"The ledger turned this down, so nothing waits to be confirmed: {message}"


def failed_words(message: str) -> str:
    """这个函数写问不了账本时的回话。"""
    return f"The ledger could not be asked, so nothing was proposed: {message}"


def date_not_as_said_words(
    written: str, user_said: Sequence[str], said: str, *, now: datetime, zone: str
) -> str:
    """这个函数说明模型写的日期为什么没被用：它写了什么、用户说了什么、改说什么。

    said 是用户最后一句话原样。日期去掉年份后在用户的话里找不到时，拿它当用户的话。
    例子是用户的日期加上它已经过去的最近一年，永不是还没到的日子；没有就用今天。

    举例，在 2026-11-27 这天：
    模型写 "2025年8月3号"，用户说 "8月3号" → 例子是 "2026年8月3号"。
    用户说 "12月5号" → 例子是 "2025年12月5号"。
    """
    rest = _ANY_YEAR.sub("", written, count=1).strip()
    found = bool(rest) and any(isinstance(Passage(one).find(rest), Piece) for one in user_said)
    yours = rest if found else said
    return DATE_NOT_AS_SAID.format(
        written=written, yours=yours, example=_example(rest if found else "", now, zone)
    )


def _example(yours: str, now: datetime, zone: str) -> str:
    """这个函数给出用户的日期加上它已经过去的最近一年；没有就给今天的日期。"""
    today = now.astimezone(zone_named(zone)).date()
    chinese = CHINESE_CHARACTER.search(yours) is not None
    for year in range(today.year, today.year - _YEARS_BACK, -1):
        if not yours:
            break
        written = f"{year}年{yours}" if chinese else f"{yours}, {year}"
        read = read_period(written, now, zone)
        if isinstance(read, Period) and read.last_day <= today:
            return written
    if chinese or not yours or not yours.isascii():
        return f"{today.year}年{today.month}月{today.day}号"
    return f"{_MONTHS[today.month - 1]} {today.day}, {today.year}"


def this_year_line(year: int) -> str:
    """这个函数写用户的日期被当作今年读之后，加在回话里的那一行。"""
    return THIS_YEAR_WORDS.format(year=year)


def vague_money_line(taken: TakenAs, field: str) -> str:
    """这个函数写含糊的钱词被当成 field 这一栏用的钱时，加在回话里的那一行。

    举例：手续费原来是 1 USD，改成「2美金」→ 答
    '"美金" may mean USDT or the US dollar; it was taken as USD,
    what the fee is in now.'（实际是一行）。
    """
    return VAGUE_TAKEN_WORDS.format(unit=taken.unit, code=taken.code, field=FIELD_WORDS[field])


def not_done_words(left: Sequence[tuple[str, str | None, str | None]]) -> str:
    """这个函数写同一步里还要求了、但没做的事：程序一次只改或删一笔。

    left 里每一项是一个没做的改或删：工具名、栏、新值。
    """
    parts = []
    for tool, field, value in left:
        if tool == "propose_trade_delete":
            parts.append("deleting a trade")
        else:
            what = FIELD_WORDS.get(field or "", "a part")
            parts.append(f"changing the {what}" + (f" to {value!r}" if value else ""))
    return (
        f"I do one change or deletion at a time, so this was not done: {'; '.join(parts)}. "
        "Please say it again once this one is settled."
    )
