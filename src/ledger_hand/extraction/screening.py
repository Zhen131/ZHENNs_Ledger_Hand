"""这个文件管一件事：抽取之前，先让模型判断这段话说的是哪几类事。

模型只说这段话报告了哪几类事，程序再据此决定下一步（Decision）。
账本不记的有四类：合约或杠杆、币换币、还没成交的挂单、计划。
- 只报了账本不记的，没有已成交的现货买卖：STOP，不抽取。
- 一类都没报：NO_TRADE，不抽取。
- 报了已成交的现货买卖：EXTRACT，接着抽取，同时报的不记的类当作提醒带过去。
模型写的证据不是原话的一部分时，证据丢掉，只留类别。

这个文件不抽取买卖，那是 extractor.py 的事。
一条决定：只要有一类被模型说成账本不记，程序就不会放它过去。
提示词是 prompts/screen.py，不带例子（zero-shot）。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.extraction.extractor import DEFAULT_ASKS_AGAIN, MAX_ASKS_AGAIN, PassageRefused
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.passage_check import passage_problem
from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.extraction.screen_table import (
    NOT_TO_RECORD,
    SCREEN_TABLE,
    Kind,
    ScreenProblem,
    ScreenReplyUnreadable,
    ScreenReport,
    read_screen_reply,
)
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelParameters,
    ModelPort,
    ReplyRecord,
    Role,
)


class Decision(enum.Enum):
    """这个类列出程序根据这段话报告的事，决定的三种下一步。"""

    STOP = "only kinds the ledger does not record: nothing is extracted"
    NO_TRADE = "no trade of any kind: nothing is extracted"
    EXTRACT = "a filled spot trade: extraction goes on"


# 每一类账本不记的事，不记的原因，写成给用户看的话。
REASONS: dict[Kind, str] = {
    Kind.FUTURES_OR_LEVERAGE: (
        "this looks like futures or leveraged trading; only spot buys and sells are recorded"
    ),
    Kind.COIN_FOR_COIN: (
        "this looks like one coin swapped for another; only trades priced in USDT are recorded"
    ),
    Kind.OPEN_ORDER: (
        "this looks like an order that is not filled yet; only filled trades are recorded"
    ),
    Kind.PLAN: "this looks like a plan; only trades that have happened are recorded",
}


@dataclass(frozen=True)
class Report:
    """这个类是这段话报告的一类事，和它的证据：原话里的那几个字，没有就是 None。"""

    kind: Kind
    evidence: str | None


@dataclass(frozen=True)
class Screened:
    """这个类是判断的结果：这段话报告了什么（每条只留一次，按写的先后）和决定。"""

    decision: Decision
    reports: tuple[Report, ...]
    calls: tuple[ReplyRecord, ...]

    @property
    def set_aside(self) -> tuple[Report, ...]:
        """这个方法挑出报告里账本不记的那几类。"""
        return tuple(report for report in self.reports if report.kind in NOT_TO_RECORD)


@dataclass(frozen=True)
class ScreenUnreadable:
    """这个类表示每次回答都不合清单的形状，每次回答记一个问题，按先后放。"""

    problems: tuple[ScreenProblem, ...]
    calls: tuple[ReplyRecord, ...]


@dataclass(frozen=True)
class ScreenFailed:
    """这个类表示模型的接口出了错，error 就是原样抛出来的那个错。"""

    error: ModelError
    calls: tuple[ReplyRecord, ...]


Screening = Screened | PassageRefused | ScreenUnreadable | ScreenFailed


def screen(
    passage: str,
    model: ModelPort,
    *,
    prompt: PromptVersion = SCREEN_PROMPT,
    parameters: ModelParameters | None = None,
    asks_again: int = DEFAULT_ASKS_AGAIN,
) -> Screening:
    """这个函数让模型判断 passage 报告了哪几类事，再由程序定下一步。

    返回四种结果之一。Screened 是判断出来了，PassageRefused 是话没送出去。
    ScreenUnreadable 是回答都不合形状、追问用完了，ScreenFailed 是模型接口出错。
    模型接口出错时不再追问，错原样交回，也不下任何决定。
    parameters 为 None 就用插头的默认值，设置里把默认温度定为 0。

    什么时候出错：原话不是字符串、asks_again 不是整数或超出 0 到上限，
    这是调用的代码写错了，抛 TypeError 或 ValueError。回答里写什么都不会抛错。
    """
    _check_arguments(passage, asks_again)
    problem = passage_problem(passage)
    if problem is not None:
        return PassageRefused(problem)
    calls: list[ReplyRecord] = []
    problems: list[ScreenProblem] = []
    for _ in range(asks_again + 1):
        last = problems[-1] if problems else None
        try:
            reply = model.chat(
                _messages(prompt, passage, last), reply_schema=SCREEN_TABLE, parameters=parameters
            )
        except ModelError as error:
            return ScreenFailed(error, tuple(calls))
        calls.append(reply.record)
        read = read_screen_reply(reply)
        if not isinstance(read, ScreenReplyUnreadable):
            return _screened(read, Passage(passage), tuple(calls))
        problems.append(read.problem)
    return ScreenUnreadable(tuple(problems), tuple(calls))


def _check_arguments(passage: object, asks_again: object) -> None:
    if not isinstance(passage, str):
        raise TypeError(f"the passage is text, not {type(passage).__name__}")
    if isinstance(asks_again, bool) or not isinstance(asks_again, int):
        raise TypeError(f"asks_again is a whole number, not {type(asks_again).__name__}")
    if not 0 <= asks_again <= MAX_ASKS_AGAIN:
        raise ValueError(f"asks_again must be from 0 to {MAX_ASKS_AGAIN}")


def _messages(
    prompt: PromptVersion, passage: str, problem: ScreenProblem | None
) -> tuple[Message, ...]:
    messages = [Message(Role.SYSTEM, prompt.instructions), Message(Role.USER, passage)]
    if problem is not None:
        messages.append(Message(Role.USER, prompt.ask_again.replace(PROBLEM_MARK, problem.value)))
    return tuple(messages)


def _screened(
    written: tuple[ScreenReport, ...], passage: Passage, calls: tuple[ReplyRecord, ...]
) -> Screened:
    reports: list[Report] = []
    for item in written:
        report = Report(item.kind, _evidence(item.evidence, passage))
        if report not in reports:
            reports.append(report)
    return Screened(_decision(reports), tuple(reports), calls)


def _evidence(written: str, passage: Passage) -> str | None:
    """这个函数返回 written 在原话里对应的原文；不是原话的一部分就返回 None。"""
    found = passage.find(written)
    return found.text if isinstance(found, Piece) else None


def _decision(reports: list[Report]) -> Decision:
    kinds = {report.kind for report in reports}
    if Kind.SPOT_TRADE in kinds:
        return Decision.EXTRACT
    if kinds & NOT_TO_RECORD:
        return Decision.STOP
    return Decision.NO_TRADE
