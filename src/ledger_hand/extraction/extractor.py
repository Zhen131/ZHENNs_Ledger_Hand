"""这个文件管一件事：把一段话交给模型抽取，得到买卖草稿和问题清单。

分五步走。一，送出去之前先查这段话能不能送（passage_check）。
二，问模型一次，带上它要填的表。三，按表读回答，形状不对才带着说明再问。
四，每一行变成草稿（row_draft）：核对片段是原话的一部分，再变成值。
五，原话里写了、却没有哪一行用上的数，合成一条问题，提醒可能漏了一笔买卖。
每份草稿的原话都是整段话，一个字不改。

这个文件不管片段怎么变成值，那是 row_draft.py 的事。
一条决定：模型接口出错就不再追问，因为插头在能重试的地方已经重试过了。

什么时候出错：当前时刻不带偏移、时区名不对、追问次数超范围，
抛 ValueError 或 TypeError。这是调用的代码写错了。
原话和回答里写什么都不会抛错。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.trade import MoneysSaid, TradeDraft
from ledger_hand.core.zones import is_zone_name
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.numbers_left import numbers_left_over
from ledger_hand.extraction.passage import Passage
from ledger_hand.extraction.passage_check import PassageProblem, passage_problem
from ledger_hand.extraction.prompting import PromptVersion, build_messages
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.reply_parser import ReplyProblem, ReplyRow, ReplyRows, read_reply
from ledger_hand.extraction.row_draft import RowDraft, Surroundings, draft_from_row
from ledger_hand.ports import ModelError, ModelParameters, ModelPort, ReplyRecord

# 回答不合表时默认再问 1 次，给模型一次改错的机会。
# 这样一个总填不对的模型，也不会花很多次调用。（这是猜的，要核。）
DEFAULT_ASKS_AGAIN = 1
# 调用方最多能要求再问 5 次，这样一段话的调用次数总是少的。
MAX_ASKS_AGAIN = 5


@dataclass(frozen=True)
class Extracted:
    """这个类是抽取成功的结果：草稿、问题清单，和每次调用模型的记录。

    moneys_said 按草稿的先后，放每份草稿的金额是用哪个钱的说法写的，没有就是 None。
    所有草稿都没有时，它是空的。
    """

    drafts: tuple[TradeDraft, ...]
    issues: tuple[Issue, ...]
    calls: tuple[ReplyRecord, ...]
    moneys_said: tuple[MoneysSaid | None, ...] = ()


@dataclass(frozen=True)
class PassageRefused:
    """这个类表示这段话没有送给模型，problem 说明原因。"""

    problem: PassageProblem


@dataclass(frozen=True)
class ReplyUnreadable:
    """这个类表示每次回答都不合表的形状，每次回答记一个问题，按先后放。"""

    problems: tuple[ReplyProblem, ...]
    calls: tuple[ReplyRecord, ...]


@dataclass(frozen=True)
class ModelFailed:
    """这个类表示模型的接口出了错，error 就是原样抛出来的那个错。"""

    error: ModelError
    calls: tuple[ReplyRecord, ...]


Extraction = Extracted | PassageRefused | ReplyUnreadable | ModelFailed


def extract(
    passage: str,
    model: ModelPort,
    *,
    now: datetime,
    zone: str,
    assets: AssetTable = BUILT_IN_ASSETS,
    prompt: PromptVersion = FIRST_PROMPT,
    parameters: ModelParameters | None = None,
    asks_again: int = DEFAULT_ASKS_AGAIN,
) -> Extraction:
    """这个函数让模型从 passage 里抄出买卖，程序核对后变成草稿。

    now 是当前时刻，必须带偏移。zone 是记买卖用的时区名。
    asks_again 是回答不合表时再问几次，默认 1 次，最多 5 次。
    返回 Extracted、PassageRefused、ReplyUnreadable、ModelFailed 四种之一。
    一笔买卖也没有是正常结果：Extracted 里没有草稿。

    什么时候出错：参数不对时抛错，见 check_arguments。
    """
    check_arguments(passage, now, zone, asks_again)
    problem = passage_problem(passage)
    if problem is not None:
        return PassageRefused(problem)
    calls: list[ReplyRecord] = []
    problems: list[ReplyProblem] = []
    for _ in range(asks_again + 1):
        last = problems[-1] if problems else None
        try:
            reply = model.chat(
                build_messages(prompt, passage, last),
                reply_schema=prompt.reply_table,
                parameters=parameters,
            )
        except ModelError as error:
            return ModelFailed(error, tuple(calls))
        calls.append(reply.record)
        read = read_reply(reply)
        if isinstance(read, ReplyRows):
            surroundings = Surroundings(Passage(passage), assets, now, zone)
            return _extracted(read.rows, surroundings, tuple(calls))
        problems.append(read.problem)
    return ReplyUnreadable(tuple(problems), tuple(calls))


def check_arguments(passage: object, now: object, zone: object, asks_again: object) -> None:
    """这个函数检查原话、当前时刻、时区名和追问次数的样子对不对。

    原话不是字符串、追问次数不是整数，抛 TypeError。
    当前时刻不带偏移、时区名不对、追问次数不在 0 到 5，抛 ValueError。
    """
    if not isinstance(passage, str):
        raise TypeError(f"the passage is text, not {type(passage).__name__}")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    if not is_zone_name(zone):
        raise ValueError(f"not a time zone name: {zone!r}")
    if isinstance(asks_again, bool) or not isinstance(asks_again, int):
        raise TypeError(f"asks_again is a whole number, not {type(asks_again).__name__}")
    if not 0 <= asks_again <= MAX_ASKS_AGAIN:
        raise ValueError(f"asks_again must be from 0 to {MAX_ASKS_AGAIN}")


def _extracted(
    rows: Sequence[ReplyRow], around: Surroundings, calls: tuple[ReplyRecord, ...]
) -> Extracted:
    drafts: list[TradeDraft] = []
    moneys: list[MoneysSaid | None] = []
    issues: list[Issue] = []
    made_rows: list[RowDraft] = []
    first_of: dict[object, int] = {}
    for row in rows:
        if row.is_empty:
            issues.append(Issue(kind=IssueKind.EMPTY_ROW))
            continue
        position = len(drafts)
        key = (row.side, tuple(row.cells.items()))
        if key in first_of:
            issues.append(
                Issue(kind=IssueKind.SAME_AS_ANOTHER, draft=position, same_as=first_of[key])
            )
        first_of.setdefault(key, position)
        made = draft_from_row(row, position, around)
        drafts.append(made.draft)
        moneys.append(made.moneys)
        issues.extend(made.issues)
        made_rows.append(made)
    left_over = numbers_left_over(around.passage, made_rows)
    if left_over:
        issues.append(Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=left_over))
    said = tuple(moneys) if any(one is not None for one in moneys) else ()
    return Extracted(tuple(drafts), tuple(issues), calls, said)
