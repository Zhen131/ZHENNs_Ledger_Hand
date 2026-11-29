"""这个文件管一件事：先切分再抽取：把一段话按买卖切成几段，每段单独抽取。

这是读多笔买卖的另一条路。产品现在用的是只调 extract：整段话一次调用，回一张表。
split_then_extract 收的东西和 extract 一样，再加切分用的提示词（prompts/split.py）。
它交回 SplitExtraction：extraction 是抽取的结果（形状和 extract 一样，调用记录含切分那次）。
route 是整段读还是分段读，以及为什么。trades_listed 是切分列了几笔，读不出或模型出错就是 None。
segments 是切出的各段。steps 是每次调用是干什么的。draft_calls 是草稿所来自的那几次调用。

大意是：先切，切出不到两笔、切坏了，或切出的片段对不上，就整段话照 extract 抽一次。
切出两段以上，每段各抽一次，再把所有段写的行拿回整段话上读一遍（用 _MergedTable 冒充模型）。
这样草稿和问题就和整段抽取的一样。片段都对着整段话查，每份草稿的原话都是整段话。
合起来的行装不进一次回答时，也回到整段读（Route.MERGED_TOO_LONG）。

这个文件不重新实现抽取，只调 extract。原话和回答里写什么都不会抛错，参数不对才抛，和 extract 一样。
"""

from __future__ import annotations

import dataclasses
import enum
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ledger_hand.core.assets import BUILT_IN_ASSETS, AssetTable
from ledger_hand.core.trade import Side
from ledger_hand.extraction.extractor import (
    DEFAULT_ASKS_AGAIN,
    Extracted,
    Extraction,
    PassageRefused,
    check_arguments,
    extract,
)
from ledger_hand.extraction.passage import Passage, PieceMiss
from ledger_hand.extraction.passage_check import passage_problem
from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.split import SPLIT_PROMPT
from ledger_hand.extraction.reply_parser import ReplyRow, ReplyRows, read_reply
from ledger_hand.extraction.reply_table import SIDE_WORDS, TRADES_KEY, Field
from ledger_hand.extraction.segments import PieceMissed, segments_of
from ledger_hand.extraction.split_table import (
    SPLIT_TABLE,
    SplitProblem,
    SplitPromptVersion,
    SplitUnreadable,
    example_split_reply,
    read_split_reply,
)
from ledger_hand.ports import (
    FinishReason,
    JsonSchema,
    Message,
    ModelError,
    ModelParameters,
    ModelPort,
    ModelReply,
    ReplyRecord,
    Role,
)


class Route(enum.Enum):
    """这个类列出这段话是怎么读的，值就是用话说出来的那句。"""

    SEGMENTS = "split into segments, each extracted on its own"
    WHOLE = "fewer than two trades or segments: the whole passage extracted once"
    SPLIT_UNREADABLE = "the reply to the split could not be read: the whole passage extracted once"
    SPLIT_FAILED = "the model failed on the split: the whole passage extracted once"
    PIECE_NOT_IN_PASSAGE = "a piece is not a piece of the passage: the whole passage extracted once"
    PIECE_CUTS_A_NUMBER = (
        "a piece is in the passage only as part of a longer number: "
        "the whole passage extracted once"
    )
    MERGED_TOO_LONG = (
        "the rows of all segments are more than one reply may hold: "
        "the whole passage extracted once"
    )
    REFUSED = "the passage was not sent"

    @property
    def fell_back(self) -> bool:
        """这个属性说切分是不是出了岔子，所以改成整段话一起抽取。"""
        return self not in (Route.SEGMENTS, Route.WHOLE, Route.REFUSED)


class Purpose(enum.Enum):
    """这个类列出一次调用是干什么的。"""

    SPLIT = "split"
    EXTRACT = "extract"


@dataclass(frozen=True)
class CallStep:
    """这个类说明一次调用是干什么的：切分，或抽取某一段，或抽取整段话。

    segment 从 0 数起；切分和整段话抽取时是 None。
    """

    purpose: Purpose
    segment: int | None


@dataclass(frozen=True)
class SplitExtraction:
    """这个类是切分再抽取的结果：抽取结果、读法、和每次调用是干什么的。"""

    extraction: Extraction
    route: Route
    trades_listed: int | None
    segments: tuple[str, ...]
    steps: tuple[CallStep, ...]
    draft_calls: tuple[int, ...]


@dataclass(frozen=True)
class _Reading:
    """这个类是一段话的每次抽取都要用的条件。"""

    model: ModelPort
    now: datetime
    zone: str
    assets: AssetTable
    prompt: PromptVersion
    parameters: ModelParameters | None
    asks_again: int

    def extract(self, text: str, model: ModelPort | None = None) -> Extraction:
        return extract(
            text,
            self.model if model is None else model,
            now=self.now,
            zone=self.zone,
            assets=self.assets,
            prompt=self.prompt,
            parameters=self.parameters,
            asks_again=self.asks_again,
        )


@dataclass
class _Made:
    """这个类记着一段话到现在为止的调用、每次是干什么的，和切分列的笔数。"""

    listed: int | None
    calls: list[ReplyRecord] = dataclasses.field(default_factory=list)
    steps: list[CallStep] = dataclasses.field(default_factory=list)

    def add(self, records: Sequence[ReplyRecord], step: CallStep) -> None:
        self.calls.extend(records)
        self.steps.extend(step for _ in records)


def split_then_extract(
    passage: str,
    model: ModelPort,
    *,
    now: datetime,
    zone: str,
    assets: AssetTable = BUILT_IN_ASSETS,
    prompt: PromptVersion = FIRST_PROMPT,
    split_prompt: SplitPromptVersion = SPLIT_PROMPT,
    parameters: ModelParameters | None = None,
    asks_again: int = DEFAULT_ASKS_AGAIN,
) -> SplitExtraction:
    """这个函数从 passage 里抽出草稿，切分出好几笔时一笔一段地读。

    参数和 extract 的一样，另外 split_prompt 是切分用的那一版提示词。
    asks_again 对切分和对抽取一样有效。

    什么时候出错：参数不对时抛错，和 extract 一样。原话和回答里写什么都不会抛错。
    """
    check_arguments(passage, now, zone, asks_again)
    problem = passage_problem(passage)
    if problem is not None:
        return SplitExtraction(PassageRefused(problem), Route.REFUSED, None, (), (), ())
    reading = _Reading(model, now, zone, assets, prompt, parameters, asks_again)
    made = _Made(listed=None)
    split = _split(passage, reading, split_prompt, made)
    if isinstance(split, Route):
        return _whole(passage, reading, split, (), made)
    made.listed = len(split)
    if len(split) < 2:
        return _whole(passage, reading, Route.WHOLE, (), made)
    segments = segments_of(Passage(passage), split)
    if isinstance(segments, PieceMissed):
        return _whole(passage, reading, _MISSED[segments.miss], (), made)
    if len(segments) < 2:
        return _whole(passage, reading, Route.WHOLE, segments, made)
    return _by_segments(passage, reading, segments, made)


_MISSED = {
    PieceMiss.NOT_IN_PASSAGE: Route.PIECE_NOT_IN_PASSAGE,
    PieceMiss.CUTS_A_NUMBER: Route.PIECE_CUTS_A_NUMBER,
}


def _split(
    passage: str, reading: _Reading, prompt: SplitPromptVersion, made: _Made
) -> tuple[tuple[str, ...], ...] | Route:
    """这个函数取模型为每笔买卖抄的片段；取不到就说明为什么要整段话一起抽取。"""
    problems: list[SplitProblem] = []
    for _ in range(reading.asks_again + 1):
        last = problems[-1] if problems else None
        try:
            reply = reading.model.chat(
                _messages(prompt, passage, last),
                reply_schema=SPLIT_TABLE,
                parameters=reading.parameters,
            )
        except ModelError:
            return Route.SPLIT_FAILED
        made.add((reply.record,), CallStep(Purpose.SPLIT, None))
        read = read_split_reply(reply)
        if not isinstance(read, SplitUnreadable):
            return read
        problems.append(read.problem)
    return Route.SPLIT_UNREADABLE


def _messages(
    prompt: SplitPromptVersion, passage: str, problem: SplitProblem | None
) -> tuple[Message, ...]:
    messages = [Message(Role.SYSTEM, prompt.instructions)]
    for example in prompt.examples:
        messages.append(Message(Role.USER, example.passage))
        messages.append(Message(Role.ASSISTANT, example_split_reply(example)))
    messages.append(Message(Role.USER, passage))
    if problem is not None:
        messages.append(Message(Role.USER, prompt.ask_again.replace(PROBLEM_MARK, problem.value)))
    return tuple(messages)


def _whole(
    passage: str, reading: _Reading, route: Route, segments: tuple[str, ...], made: _Made
) -> SplitExtraction:
    """这个函数把整段话抽取一次，和没切分时一样，调用记录接在已有的后面。"""
    result = reading.extract(passage)
    records = () if isinstance(result, PassageRefused) else result.calls
    made.add(records, CallStep(Purpose.EXTRACT, None))
    drafts_from = (len(made.calls) - 1,) if isinstance(result, Extracted) else ()
    extraction = _with_calls(result, made.calls)
    return SplitExtraction(extraction, route, made.listed, segments, tuple(made.steps), drafts_from)


def _by_segments(
    passage: str, reading: _Reading, segments: tuple[str, ...], made: _Made
) -> SplitExtraction:
    """这个函数每段单独抽取，再把所有段的行拿回整段话上读一遍。"""
    rows: list[ReplyRow] = []
    drafts_from: list[int] = []
    for number, segment in enumerate(segments):
        keeping = _Keeping(reading.model)
        result = reading.extract(segment, keeping)
        records = () if isinstance(result, PassageRefused) else result.calls
        made.add(records, CallStep(Purpose.EXTRACT, number))
        if not isinstance(result, Extracted):
            failed = _with_calls(result, made.calls)
            steps = tuple(made.steps)
            return SplitExtraction(failed, Route.SEGMENTS, made.listed, segments, steps, ())
        drafts_from.append(len(made.calls) - 1)
        rows.extend(_rows_of(keeping.replies[-1]))
    merged = reading.extract(passage, _MergedTable(rows))
    if not isinstance(merged, Extracted):
        return _whole(passage, reading, Route.MERGED_TOO_LONG, segments, made)
    extracted = Extracted(merged.drafts, merged.issues, tuple(made.calls), merged.moneys_said)
    steps = tuple(made.steps)
    return SplitExtraction(
        extracted, Route.SEGMENTS, made.listed, segments, steps, tuple(drafts_from)
    )


def _rows_of(reply: ModelReply) -> tuple[ReplyRow, ...]:
    """这个函数取出抽取做草稿时用的那次回答里的各行，它读成了表。"""
    read = read_reply(reply)
    if not isinstance(read, ReplyRows):
        raise AssertionError("extraction gave drafts from a reply that is not the table")
    return read.rows


def _with_calls(result: Extraction, calls: Sequence[ReplyRecord]) -> Extraction:
    """这个函数把 result 里的调用记录换成这段话的全部调用，而不只是它自己的。"""
    if isinstance(result, PassageRefused):
        return result
    return dataclasses.replace(result, calls=tuple(calls))


class _Keeping:
    """这个类是一个模型接口，把每次调用原样转给里面那个，并留下回答。"""

    def __init__(self, inner: ModelPort) -> None:
        self._inner = inner
        self.replies: list[ModelReply] = []

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        reply = self._inner.chat(messages, reply_schema=reply_schema, parameters=parameters)
        self.replies.append(reply)
        return reply


_SIDE_WORD: dict[Side | None, str] = {side: word for word, side in SIDE_WORDS.items()}


class _MergedTable:
    """这个类是一个冒充的模型，每次都回同一张表：所有段的行。

    它只交给 extract 用，让抽取把这些行拿回整段话上读。
    它不会被问别的，那次调用的记录也不留。
    """

    def __init__(self, rows: Sequence[ReplyRow]) -> None:
        written = [
            {Field.SIDE.value: _SIDE_WORD[row.side], **{f.value: t for f, t in row.cells.items()}}
            for row in rows
        ]
        self._text = json.dumps({TRADES_KEY: written}, ensure_ascii=False)

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        record = ReplyRecord(
            model="",
            elapsed_seconds=0.0,
            prompt_tokens=None,
            reply_tokens=None,
            finish=FinishReason.STOPPED,
        )
        return ModelReply(text=self._text, record=record)
