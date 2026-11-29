"""这个文件管一件事：助手在这台机器上的记录。说的每件事占一行 JSON，存在一个文件里。

助手每处理完用户说的一件事，就在数据文件夹里的文本文件末尾加一条。
文件是 ``settings.DataPlaces.assistant_record``。说的事可以是打的字、一个回答、或截图念出的字。
一条里有说了什么、怎么走的、模型要了哪些工具、送了哪些买卖。
还有没送的买卖和原因，以及用的模型和提示词版本。
金额都写成文字。截图的图片不写，接口、令牌、密钥也不写。

这个文件不管助手怎么处理那句话，只管记下来。它不是小账，也不在 Git 里。
文件里有用户说的原话和数字，设置页在清空按钮旁边写明了这一点。
一条决定：两个浏览器标签同时加一条，可能丢一条，这是接受的（``docs/known-gaps.md``）。
"""

from __future__ import annotations

import enum
import json
import os
import uuid
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ledger_hand.assistant.outcome import NotRunCall, RefusedCall, TakenCall
from ledger_hand.core.ledger_rate import LedgerRateNote, LedgerRateOutcome, gap_in_a_hundred
from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.marks import Field
from ledger_hand.core.price_check import PriceCheck
from ledger_hand.core.proposals import CheckOutcome, ProposalStatus
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.assisting import DEFAULT_PROMPT
from ledger_hand.flows.conversation import Route, Said
from ledger_hand.flows.record_words import spoken_reminders
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ports import LedgerError, ModelError

# 记录自己的版本号，每条记录都写它。它和账本的四个版本号、小账的版本号都无关。
# 每次加新名字就升一版，因为上一版的黄金样例已经提交，永不改（架构第 11 条）。
# 旧版的记录照原样还能读。

# 第 2 版（2026-11-25，68B2）：记账的调用每送出一笔买卖，在 "sent" 里留一行。
# 这一行有编号、它自己的提议，或账本拒绝的原因。
# 第 3 版（2026-11-25）：加 "read_as"。里面是整理后的话和每处改动。
# 没改过就是 null。
# 第 4 版（2026-11-25）：加 "asset_picks"。
# 里面是开始记账时交给模型、从账本清单里挑的每个资产名字，没有就是空列表。
# 第 5 版（2026-11-25，68B3）：加 "ledger"，说的是哪种账本，"demo" 或 "page"。

# 第 6 版（2026-11-25）：加 "marks"。每笔送出的买卖有编号和格子上的标记（格子、种类、原因）。
# 还有成交价和市场价的比较结果，以及留空送出的格子。
# 带空格子的牌后来也送了（2026-11-26，没有新版本）。
# 留空的格子在 "trades" 里是 null，它的名字在 "empty" 里。
# 第 7 版（2026-11-26）：加 "manual"，是说出来的、助手不记的钱的动向。
# 里面有哪几种，旁边有没有说买卖；没有就是 null。
# 同时加 "cash"，是这次问账本时它说的现金情况。
# 里面有它有没有这个工具、为什么问不了、点到的钱，和摆出来的余额（各自挨着它的钱）。
# 没问就是 null。

# 第 8 版（2026-11-26）：加 "rates"。每笔用了别的钱付的买卖有编号、送出的汇率和两种钱。
# 还有按资产自己的钱说的成交价，以及这个钱是从哪一笔猜的。
# 还有拿来比的汇率，和两者远不远。
# 另有一个没用上的、按付出的钱说的成交价。
# 第 9 版（2026-11-27）：给 "rates" 的每一项加 "ledger_rate"，是账本自己的汇率的结果。
# 里面有怎么收场、比较用的日子和它是不是买卖自己说的。
# 还有挑出的那一行和它列出的八个字段。
# 还有折成资产的钱后，对 1 单位付出的钱是多少，以及是不是反过来的。
# 还有比买卖早几天、差几个百分点、远不远，为什么没用、或为什么读不了。
# 没问账本就是 null。
# 这是 "rates" 里的新名字，所以升版，因为第 8 版的黄金样例已经提交，永不改。

# 第 10 版（2026-11-27）：给 "models"（问模型的地方）加 "plug"（local、cloud 或 deepseek）。
# 还加 "service"，是它的名字；本机的和你自己设的地址，是 null。
# 还加 "address"。永不写密钥。
# 这是 "models" 里的新名字，所以升版，因为第 9 版的黄金样例已经提交，永不改。
# 第 11 版（2026-11-28）：给改一笔、删一笔在 "trades" 里的那一行加 "before"。
# 它是账本原来那一笔，每个格子写成文字。改后的那一笔和 "before" 里都加 "note"。
# 在这之前，改前的和被删的那一笔（包括备注），只留在回复的话里。
# 而回复已不再列出它们。
# 这是 "trades" 里的新名字，所以升版，因为第 10 版的黄金样例已经提交，永不改。
RECORD_VERSION = 11

# 1000 条：一条几千字节，文件只有几兆，每次加一条都能一眨眼整个读完。
# 每天说 20 件事，大约留下最近 7 周的。
KEPT_AT_MOST = 1000

# 一个工具交回的东西可能是整张清单，留前面一段就够看出是什么了，其余账本里有。
RESULT_KEPT = 300

_LINE_END = b"\n"


class RecordProblem(enum.Enum):
    """这个枚举说的是：为什么没往记录里加，或为什么记录读不了。"""

    NEWER_VERSION = "the record file was written by a newer version of this program"
    LINE_NOT_READ = "a line of the record file cannot be read"
    CANNOT_READ = "the record file cannot be read"
    CANNOT_WRITE = "the record file cannot be written"
    NO_DATA_FOLDER = "these parts have no data folder"


@dataclass(frozen=True)
class NotKept:
    """这个类是没加成的结果：原因，加上系统或文件说了什么。"""

    problem: RecordProblem
    detail: str = ""


@dataclass(frozen=True)
class Kept:
    """这个类是加成了：``entries`` 是文件现在有几条。"""

    entries: int


@dataclass(frozen=True)
class RecordRead:
    """这个类是文件里的各条记录，最旧的在前；还没有文件就是空的。

    ``cut_line`` 为真，表示最后一行写到一半，被跳过了。
    """

    entries: tuple[Mapping[str, Any], ...]
    cut_line: bool = False


@dataclass(frozen=True)
class Unreadable:
    """这个类是文件读不了的原因：问题，加上是哪一行或系统说了什么。"""

    problem: RecordProblem
    detail: str


class Cleared(enum.Enum):
    """这个枚举说的是：清空记录的结果。"""

    DELETED = "the record file was deleted"
    NOTHING_THERE = "there was no record file"


# --- 一条记录 ----------------------------------------------------------------


def entry_for(
    said: Said,
    *,
    words: str,
    at: datetime,
    model: str,
    vision_model: str | None = None,
    ledger: LedgerKind = LedgerKind.DEMO,
    plug: str = "local",
    service: str | None = None,
    address: str | None = None,
) -> dict[str, Any]:
    """这个函数造出一条记录：``words`` 是在 ``at`` 说的，``said`` 是它们的结果。

    ``words`` 是用户说的话；截图时，是用截图的字和备注拼成的那段话。
    ``model`` 和 ``vision_model`` 是模型的名字，``vision_model`` 只在截图念字时才写。
    ``ledger`` 是说给哪种账本的。``plug``、``service``、``address`` 说明在哪里问的模型，
    比如 DeepSeek 是 "deepseek"、"DeepSeek" 和 "https://api.deepseek.com"。永远不传密钥。

    什么时候出错：``at`` 没带时区偏移，抛 ValueError。
    """
    if at.utcoffset() is None:
        raise ValueError("the moment of an entry must carry an offset")
    screenshot = said.route is Route.SCREENSHOT
    return {
        "format_version": RECORD_VERSION,
        "at": at.isoformat(),
        "ledger": ledger.name.lower(),
        "said": words,
        "read_as": _read_as(said),
        "from_screenshot": screenshot,
        "route": said.route.name.lower(),
        "words_by": said.words_by.name.lower(),
        "question_by": _question_by(said),
        "reply": said.reply,
        "endings": _endings(said),
        "steps": _steps(said),
        "failures": _failures(said),
        "trades": _trades(said),
        "left_out": _left_out(said),
        "asset_picks": _asset_picks(said),
        "reminders": _reminders(said),
        "sent": _sent(said),
        "marks": _marks(said),
        "manual": _manual(said),
        "cash": _cash(said),
        "rates": _rates(said),
        "models": {
            "tools": model,
            "vision": vision_model if screenshot else None,
            "plug": plug,
            "service": service,
            "address": address,
        },
        "prompts": _prompts(said),
    }


def _read_as(said: Said) -> dict[str, Any] | None:
    """这个函数返回整理后的话和每处改动；整理没改任何东西就返回 ``None``。"""
    tidied = said.read_as
    if tidied is None or not tidied.changed:
        return None
    changes = [
        {"kind": change.kind.name.lower(), "said": change.said, "written": change.written}
        for change in tidied.changes
    ]
    return {"text": tidied.text, "changes": changes}


def _question_by(said: Said) -> str | None:
    """这个函数说提出追问的那句话是谁写的（模型或程序）；没有追问就是 ``None``。"""
    question = said.recorded.question if said.recorded is not None else None
    return question.writer.name.lower() if question is not None else None


def _endings(said: Said) -> dict[str, str | None]:
    turn, recorded, edited = said.turn, said.recorded, said.edited
    return {
        "turn": turn.ending.name.lower() if turn is not None else None,
        "recorded": recorded.ending.value if recorded is not None else None,
        "edited": edited.ending.value if edited is not None else None,
    }


def _steps(said: Said) -> list[dict[str, Any]]:
    if said.turn is None:
        return []
    return [
        {"number": number, "calls": [_call(handled) for handled in step.calls]}
        for number, step in enumerate(said.turn.steps, start=1)
    ]


def _call(handled: TakenCall | RefusedCall | NotRunCall) -> dict[str, Any]:
    kept: dict[str, Any] = {
        "tool": handled.call.name,
        "arguments": _as_text(dict(handled.call.arguments)),
    }
    if isinstance(handled, TakenCall):
        kept["handled"] = "taken"
        kept["dropped"] = list(handled.dropped)
    elif isinstance(handled, RefusedCall):
        kept["handled"] = "wrong_step"
        kept["wrong_step"] = handled.misstep.kind.name.lower()
    else:
        kept["handled"] = "not_run"
    kept["result"] = _short(handled.result)
    return kept


def _as_text(value: Any) -> Any:
    """这个函数把 ``value`` 里的每个数都写成文字，照模型给的样子。"""
    if isinstance(value, Mapping):
        return {str(key): _as_text(inner) for key, inner in value.items()}
    if isinstance(value, list | tuple):
        return [_as_text(inner) for inner in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    return str(value)


def _short(text: str) -> str:
    one_line = " ".join(text.split())
    if len(one_line) <= RESULT_KEPT:
        return one_line
    return f"{one_line[:RESULT_KEPT]}... ({len(one_line)} characters in all)"


def _failures(said: Said) -> list[dict[str, str]]:
    found: list[ModelError | LedgerError] = []
    if said.turn is not None and said.turn.failure is not None:
        found.append(said.turn.failure)
    recorded = said.recorded
    if recorded is not None:
        if recorded.failure is not None:
            found.append(recorded.failure)
        failure = recorded.progress.failure
        if failure is not None and failure.error is not None:
            found.append(failure.error)
    if said.edited is not None and said.edited.failure is not None:
        found.append(said.edited.failure)
    if said.cash_seen is not None and said.cash_seen.failure is not None:
        found.append(said.cash_seen.failure)
    return [_failure(error) for error in found]


def _failure(error: ModelError | LedgerError) -> dict[str, str]:
    if isinstance(error, LedgerError):
        return {"from": "ledger", "kind": error.kind.name.lower(), "code": error.code}
    return {"from": "model", "kind": error.kind.name.lower()}


def _trades(said: Said) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    recorded = said.recorded
    if recorded is not None:
        for number, facts in zip(recorded.numbers, recorded.trades, strict=True):
            kept.append({"number": number, **_facts(facts)})
    edited = said.edited
    if edited is not None and edited.sent is not None:
        change: dict[str, Any] = {"kind": edited.sent.kind.value, "trade": edited.sent.trade}
        if edited.after is not None:
            change.update(_facts(edited.after, with_note=True))
        before = edited.before
        change["before"] = _facts(before.facts, with_note=True) if before is not None else None
        kept.append(change)
    return kept


def _facts(facts: TradeFacts | TradeCard, *, with_note: bool = False) -> dict[str, str | None]:
    """这个函数把一笔买卖的每个格子写成文字；牌里留空的格子是 ``None``（null）。

    ``with_note`` 加上备注，没有就是 ""。改一笔前后的那一笔、被删的那一笔要留备注，
    因为原来列出它的回复现在不列了（2026-11-28 定）。
    记下的买卖从来没有备注这一项，也沿用第 1 版起的名字，第 2 到 4 版的黄金样例里就有。
    """
    occurred = facts.occurred
    when: str | None = None
    if occurred is not None:
        # 只知道日子的买卖只留日子，绝不编出一个 00:00。
        when = occurred.date().isoformat() if facts.date_only else occurred.isoformat()
    return {
        "occurred": when,
        "side": facts.side.value,
        "asset": facts.asset,
        "quantity": _maybe(facts.quantity),
        "price": _maybe(facts.price),
        "total": _maybe(facts.total),
        "quote": facts.quote,
        "fee": _maybe(facts.fee),
        "fee_asset": facts.fee_asset,
        "platform": facts.platform,
        **({"note": facts.note} if with_note else {}),
    }


def _maybe(value: Decimal | None) -> str | None:
    return _amount(value) if value is not None else None


def _amount(value: Decimal) -> str:
    return format(value, "f")


def _left_out(said: Said) -> list[dict[str, Any]]:
    if said.recorded is None:
        return []
    return [
        {
            "number": trade.number,
            "why": trade.why.value,
            "asset": trade.code,
            "quantity": _amount(trade.quantity) if trade.quantity is not None else None,
            "unit": trade.unit,
        }
        for trade in said.recorded.left_out
    ]


def _asset_picks(said: Said) -> list[dict[str, Any]]:
    """这个函数返回交给模型挑资产的每个名字，只在这一次开始记账时有，否则为空。

    挑选是在开始记账时做的。接在追问后面的回答不留，所以每次挑选只留一次。
    """
    if said.recorded is None or said.route is Route.ANSWER:
        return []
    return [
        {
            "word": found.word,
            "said": found.said,
            "code": found.answered,
            "picked": found.picked,
            "miss": found.miss.name.lower() if found.miss is not None else None,
        }
        for found in said.recorded.progress.picks
    ]


def _reminders(said: Said) -> list[str]:
    if said.recorded is None:
        return []
    return [issue.kind.name.lower() for issue in spoken_reminders(said.recorded)]


def _sent(said: Said) -> list[dict[str, Any]]:
    # 这一次送出的提议，在账本里等确认：留下的是送出时的样子。
    # 账本拒绝的买卖留着它的代码。
    # 账本可能已经收下、却没及时回答的，留成 "maybe_sent"，没有提议。
    waiting = ProposalStatus.PENDING.value
    sent: list[dict[str, Any]] = []
    recorded = said.recorded
    if recorded is not None and recorded.ending is RecordEnding.MAYBE_SENT:
        sent.extend(
            {"number": number, "what": "record", "proposal": None, "status": "maybe_sent"}
            for number in recorded.numbers
        )
    elif recorded is not None and recorded.checks:
        for number, check in zip(recorded.numbers, recorded.checks, strict=True):
            line: dict[str, Any] = {"number": number, "what": "record"}
            if check.outcome is CheckOutcome.PASSED:
                line.update(proposal=check.proposal_id, status=waiting)
            else:
                line.update(proposal=None, status="refused", code=check.code)
            sent.append(line)
    edit_sent = said.edit_sent
    if edit_sent is not None:
        what = edit_sent.kind.value
        sent.append(
            {"number": None, "what": what, "proposal": edit_sent.proposal, "status": waiting}
        )
    return sent


def _marks(said: Said) -> list[dict[str, Any]]:
    """这个函数返回每笔送出的买卖：它的标记、成交价检查，和留空送出的格子。"""
    recorded = said.recorded
    if recorded is None or len(recorded.marked) != len(recorded.numbers):
        return []
    return [
        {
            "number": number,
            "marks": [
                {"field": mark.field.value, "kind": mark.kind.value, "reason": mark.reason}
                for mark in marked.marks.marks
            ],
            "price_check": _price_check(marked.price),
            "empty": [field.value for field in Field if field in marked.marks.empty],
        }
        for number, marked in zip(recorded.numbers, recorded.marked, strict=True)
    ]


def _manual(said: Said) -> dict[str, Any] | None:
    """这个函数返回说出来的、助手不记的钱的动向，没有就返回 ``None``。"""
    manual = said.manual
    if manual is None:
        return None
    return {"kinds": [kind.name.lower() for kind in manual.kinds], "with_trade": manual.with_trade}


def _cash(said: Said) -> dict[str, Any] | None:
    """这个函数返回这一次账本说的现金情况，没问就返回 ``None``。

    余额只在作为答案摆出来时才留，各自挨着它的钱，照账本给的样子。
    """
    seen = said.cash_seen
    if seen is None:
        return None
    shown = seen.balances if seen.shown else None
    return {
        "tool": seen.tool,
        "failure": seen.failure.code if seen.failure is not None else None,
        "named": seen.named,
        "day": shown.day.isoformat() if shown is not None else None,
        "balances": [
            {"code": row.code, "name": row.name, "balance": _amount(row.balance)}
            for row in (shown.balances if shown is not None else ())
        ],
    }


def _rates(said: Said) -> list[dict[str, Any]]:
    """这个函数返回每笔用了别的钱付的买卖：它的汇率，和汇率依据的东西。

    举例：编号 1，汇率 "1.0859375"，用 USD 换 1 EUR，依据是按每股 69.5 USD 说的成交价，
    没拿什么去比。
    """
    recorded = said.recorded
    if recorded is None or len(recorded.marked) != len(recorded.numbers):
        return []
    found: list[dict[str, Any]] = []
    for number, marked in zip(recorded.numbers, recorded.marked, strict=True):
        note = marked.rate
        if note is None:
            continue
        price = note.said
        source = price.guessed_from
        reference = note.reference
        found.append(
            {
                "number": number,
                "rate": _amount(note.rate),
                "money": price.money,
                "paid": price.paid,
                "said_price": _amount(price.amount),
                "guessed_from": {
                    "trade": source.trade_id,
                    "day": source.occurred.date().isoformat(),
                    "money": source.money,
                }
                if source is not None
                else None,
                "reference": {
                    "rate": _amount(reference.rate),
                    "trade": reference.trade_id,
                    "day": reference.day.isoformat(),
                    "asset": reference.asset,
                }
                if reference is not None
                else None,
                "reference_far": note.reference_far,
                "said_price_far": note.market_far,
                "dropped": _amount(price.dropped) if price.dropped is not None else None,
                "ledger_rate": _ledger_rate(note.ledger),
            }
        )
    return found


def _ledger_rate(ledger: LedgerRateNote | None) -> dict[str, Any] | None:
    """这个函数返回账本自己的汇率对一笔买卖的结果，没问就返回 ``None``。

    举例：2026-11-20 比过，用了 frankfurter 的「1 USD = 0.925 EUR」那一行，
    折成 "1.0810810811"，是反过来的，早 1 天，差 "0.1"，不算远。
    """
    if ledger is None:
        return None
    picked = ledger.picked
    used = ledger.outcome is LedgerRateOutcome.COMPARED
    return {
        "outcome": ledger.outcome.name.lower(),
        "day": ledger.day.isoformat(),
        "day_said": ledger.day_said,
        "row": picked.row.as_listed() if picked is not None else None,
        "converted": _amount(picked.converted) if picked is not None else None,
        "inverted": picked.inverted if picked is not None else None,
        "days_apart": ledger.days_apart,
        "gap_percent": _amount(gap_in_a_hundred(ledger.gap)) if ledger.gap is not None else None,
        "far": ledger.far,
        "not_used": ledger.outcome.value if picked is not None and not used else None,
        "not_read": {"code": ledger.code, "message": ledger.message, "why": ledger.why}
        if ledger.outcome in _NOT_READ
        else None,
        "passed_over": ledger.passed_over,
    }


# 查账本汇率读不出东西时的几种收场。
_NOT_READ = frozenset(
    {LedgerRateOutcome.NOT_READ, LedgerRateOutcome.REFUSED, LedgerRateOutcome.NO_TOOL}
)


def _price_check(check: PriceCheck) -> dict[str, Any]:
    market = check.market
    return {
        "verdict": check.verdict.name.lower(),
        "market": {
            "price": _amount(market.price.amount),
            "money": market.price.currency,
            "day": market.day.isoformat() if market.day is not None else None,
        }
        if market is not None
        else None,
    }


def _prompts(said: Said) -> dict[str, str]:
    prompts: dict[str, str] = {}
    if said.turn is not None:
        prompts["assistant"] = DEFAULT_PROMPT.name
    if said.recorded is not None:
        for step, name in said.recorded.progress.prompts:
            prompts[step.name.lower()] = name
    return prompts


# --- 文件 -----------------------------------------------------------------


@dataclass(frozen=True)
class _Lines:
    """这个类是文件里完整的几行，原样，以及后面有没有跟着写到一半的一行。"""

    whole: tuple[bytes, ...]
    cut: bool
    size_whole: int


def keep(place: Path | None, entry: Mapping[str, Any]) -> Kept | NotKept:
    """这个函数把 ``entry`` 加到 ``place`` 的记录里，返回现在有几条，或为什么没加。

    先把整个文件读一遍。有一行读不了，或是更新版本的，文件原样不动，什么也不加。
    只有最后一行写到一半、没有换行，才跳过它，加新条之前先截掉；别的内容永不改。
    超过 ``KEPT_AT_MOST``（1000 条），最旧的去掉。
    留下的写进旁边的新文件，再换成原来的名字（``os.replace``），所以文件从不就地重写。
    举例：已有 1000 条再加 1 条 → 去掉最旧的 1 条，仍是 1000 条。
    """
    if place is None:
        return NotKept(RecordProblem.NO_DATA_FOLDER)
    try:
        data = _read_bytes(place)
    except OSError as error:
        return NotKept(RecordProblem.CANNOT_READ, str(error))
    lines = _split(data)
    problem = _first_problem(lines.whole)
    if problem is not None:
        return NotKept(problem.problem, problem.detail)
    line = json.dumps(entry, ensure_ascii=False).encode("utf-8") + _LINE_END
    try:
        if len(lines.whole) + 1 > KEPT_AT_MOST:
            _replace_with(place, (*lines.whole[len(lines.whole) + 1 - KEPT_AT_MOST :], line))
            return Kept(KEPT_AT_MOST)
        _append(place, line, cut_at=lines.size_whole if lines.cut else None)
    except OSError as error:
        return NotKept(RecordProblem.CANNOT_WRITE, str(error))
    return Kept(len(lines.whole) + 1)


def read_record(place: Path) -> RecordRead | Unreadable:
    """这个函数返回 ``place`` 处记录的各条，或为什么读不了；它什么都不改。"""
    try:
        data = _read_bytes(place)
    except OSError as error:
        return Unreadable(RecordProblem.CANNOT_READ, str(error))
    lines = _split(data)
    problem = _first_problem(lines.whole)
    if problem is not None:
        return problem
    return RecordRead(tuple(json.loads(line) for line in lines.whole), cut_line=lines.cut)


def clear_record(place: Path) -> Cleared:
    """这个函数删掉 ``place`` 处的记录，里面有什么都删。

    什么时候出错：删不掉就抛 ``OSError``。
    """
    try:
        place.unlink()
    except FileNotFoundError:
        return Cleared.NOTHING_THERE
    return Cleared.DELETED


def _read_bytes(place: Path) -> bytes:
    try:
        return place.read_bytes()
    except FileNotFoundError:
        return b""


def _split(data: bytes) -> _Lines:
    """这个函数返回 ``data`` 里完整的几行；最后一个换行之后的是写到一半的一行。"""
    end = data.rfind(_LINE_END) + 1
    whole = tuple(line + _LINE_END for line in data[:end].split(_LINE_END)[:-1])
    return _Lines(whole=whole, cut=end < len(data), size_whole=end)


def _first_problem(lines: Sequence[bytes]) -> Unreadable | None:
    """这个函数说文件为什么读不了：第一行读不了的，或是更新版本的。"""
    for number, line in enumerate(lines, start=1):
        version = _version_of(line)
        if version is None:
            return Unreadable(RecordProblem.LINE_NOT_READ, f"line {number}")
        if version > RECORD_VERSION:
            return Unreadable(
                RecordProblem.NEWER_VERSION,
                f"line {number} is of version {version}; this program reads up to {RECORD_VERSION}",
            )
    return None


def _version_of(line: bytes) -> int | None:
    """这个函数返回 ``line`` 那一行的版本号；它不是一条记录就返回 ``None``。"""
    try:
        entry = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    version = entry.get("format_version") if isinstance(entry, dict) else None
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        return None
    return version


def _append(place: Path, line: bytes, *, cut_at: int | None) -> None:
    """这个函数把 ``line`` 加到末尾；有写到一半的一行，就先在 ``cut_at`` 处截掉。"""
    place.parent.mkdir(parents=True, exist_ok=True)
    if cut_at is not None:
        os.truncate(place, cut_at)
    with place.open("ab") as file:
        file.write(line)
        file.flush()
        os.fsync(file.fileno())


def _replace_with(place: Path, lines: Sequence[bytes]) -> None:
    """这个函数把 ``lines`` 写进 ``place`` 旁边的新文件，再换成 ``place`` 的名字。"""
    temporary = place.with_name(f".{place.name}.{uuid.uuid4().hex}.partial")
    try:
        with temporary.open("xb") as file:
            file.write(b"".join(lines))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, place)
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
