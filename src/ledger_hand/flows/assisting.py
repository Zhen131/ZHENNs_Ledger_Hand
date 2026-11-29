"""这个文件管一件事：助手的一轮。用户说了一句话，模型从八个工具里挑工具去办。

模型用话回答，这一轮就结束。模型要工具，程序先判这次调用（``assistant.judging``），
判过了才去账本执行，结果交给模型。判错的调用不执行，只告诉模型错在哪。
读账本的结果由程序摆给用户，模型只在旁边写一两句。
模型最后的话要先过检查（``assistant.explanation``）才给用户，不合格就换成程序自己的话。

记一笔买卖、改一笔、删一笔，都是程序的事，不归模型。
这样的调用一出现，这一步就立刻结束，后面由调用方接着办。
办完再交回 ``close_recording`` 或 ``close_editing``，让聊天里每个调用都有结果。

这个文件不读时钟、不读机器的时区、不读设置，都是传进来的。
一条决定：时间不是用户原话时，交给模型的话里带上用户原话，并要它照抄。
因为模型爱把 this year 写成「今年」，再写一遍还是「今年」（2026-11-24 定）。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ledger_hand.assistant.edit_calls import EDIT_TOOLS, EditCall, judge_edit, judge_edit_at
from ledger_hand.assistant.explanation import (
    AFTER_A_TABLE,
    NO_TABLE,
    Withheld,
    check_explanation,
    check_plain_answer,
)
from ledger_hand.assistant.judging import Accepted, Misstep, MisstepKind, judge
from ledger_hand.assistant.lookups import lookup_lines
from ledger_hand.assistant.outcome import (
    STEP_LIMIT_REPLY,
    TWO_MISSTEPS_REPLY,
    Chat,
    Ending,
    NotRunCall,
    RefusedCall,
    Step,
    TakenCall,
    TurnResult,
)
from ledger_hand.assistant.period_cuts import cut_misstep, is_cut
from ledger_hand.assistant.prompting import AssistantPrompt, system_message
from ledger_hand.assistant.prompts.assistant_fifth import ASSISTANT_FIFTH
from ledger_hand.assistant.results import (
    answered_by_program_text,
    editing_text,
    ledger_error_text,
    lookup_text,
    misstep_text,
    no_proposal_text,
    not_connected_text,
    not_done_text,
    not_run_text,
    period_misstep_text,
    recording_text,
    skipped_text,
    status_text,
)
from ledger_hand.assistant.tools import ToolName, tool_named, tool_specs
from ledger_hand.flows.asking import (
    NARROWED_TOOLS,
    READ_TOOLS,
    ProgramWords,
    judge_read,
    look_up,
)
from ledger_hand.ports import (
    ChatItem,
    LedgerError,
    LedgerErrorKind,
    LedgerPort,
    Message,
    ModelError,
    ModelPort,
    Role,
    ToolCall,
    ToolCallTurn,
    ToolResult,
)

# 一轮用的系统提示词，没传别的就用最新一版。
DEFAULT_PROMPT = ASSISTANT_FIFTH

# 模型能告诉用户的账本失败；别的失败一出现，这一轮就结束。
_TOLD_TO_THE_MODEL = frozenset(
    {
        LedgerErrorKind.UNKNOWN_ASSET,
        LedgerErrorKind.NOT_FOUND,
        LedgerErrorKind.ASSET_IS_CURRENCY,
        LedgerErrorKind.RESULT_UNKNOWN,
    }
)


class _LedgerFailedError(Exception):
    """这个类是把账本的失败从出事的那一步一路带出去，让这一轮结束。"""

    def __init__(self, error: LedgerError, step: Step) -> None:
        super().__init__(error)
        self.error = error
        self.step = step


class _AnsweredByProgramError(Exception):
    """这个类是把程序自己的话，连同它结束的那一步，一路带出去。"""

    def __init__(self, words: str, step: Step) -> None:
        super().__init__(words)
        self.words = words
        self.step = step


@dataclass(frozen=True)
class _Around:
    """这个类是一轮里每个调用都拿到的东西：账本、用户说过的话、此刻、时区。"""

    ledger: LedgerPort
    user_said: tuple[str, ...]
    now: datetime
    zone: str


@dataclass
class _Turn:
    """这个类是一轮到现在攒下的东西：聊天记录、条目和各步。"""

    chat: Chat
    items: list[ChatItem]
    steps: list[Step] = field(default_factory=list)

    def ended(
        self,
        ending: Ending,
        reply: str,
        failure: ModelError | LedgerError | None = None,
        withheld: Withheld | None = None,
    ) -> TurnResult:
        if reply:
            self.items.append(Message(Role.ASSISTANT, reply))
        chat = Chat(items=tuple(self.items), proposals=self.chat.proposals)
        return TurnResult(
            reply=reply,
            ending=ending,
            steps=tuple(self.steps),
            chat=chat,
            failure=failure,
            withheld=withheld,
        )


def take_turn(
    chat: Chat,
    said: str,
    *,
    model: ModelPort,
    ledger: LedgerPort,
    now: datetime,
    zone: str,
    max_steps: int,
    prompt: AssistantPrompt = DEFAULT_PROMPT,
) -> TurnResult:
    """这个函数跑一轮：用户在 ``chat`` 之后说了 ``said``，一直跑到模型回答或被叫停。

    每一步问模型一次，不管这一步有几个调用。程序对模型有三条限制：

    - 一轮最多问 ``max_steps`` 次（设置里定，默认 6）。第 7 次不问，以 ``STEP_LIMIT`` 结束。
    - 一步里有一个调用错，这一步就算错。错有三种：不认识的工具、参数不合格式、
      照抄的参数不是用户原话。没有参数的工具收到参数，丢掉，不算错，只记下参数名。
    - 连着两步错，这一轮就停；中间隔了没错的一步，重新数。

    模型失败（插头已经重试过），或账本连不上、出了它自己的错，这一轮立刻停。
    账本答「没有这个资产」「没有这笔买卖」不算失败，代码和那句话交给模型去告诉用户。

    什么时候出错：``max_steps`` 不是 1 以上的整数，抛 ValueError。
    """
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1:
        raise ValueError("max_steps is a whole number, 1 or more")
    turn = _Turn(chat=chat, items=[*chat.items, Message(Role.USER, said)])
    system = system_message(prompt, now, zone)
    tools = tool_specs()
    around = _Around(ledger, (*chat.user_said, said), now, zone)
    wrong_in_a_row = 0
    for _ in range(max_steps):
        try:
            reply = model.chat_with_tools([system, *turn.items], tools)
        except ModelError as error:
            return turn.ended(Ending.MODEL_FAILED, "", error)
        if not reply.calls:
            turn.steps.append(Step(text=reply.text, calls=()))
            words, withheld = _checked_words(reply.text, turn.steps, said)
            return turn.ended(Ending.ANSWERED, words, withheld=withheld)
        turn.items.append(ToolCallTurn(text=reply.text, calls=_as_kept(reply.calls)))
        if any(call.name == ToolName.PROPOSE_TRADE_ADD.value for call in reply.calls):
            turn.steps.append(_to_recording(reply.text, reply.calls, around.user_said))
            return turn.ended(Ending.RECORDING, "")
        edit = first_edit(reply.calls)
        if edit is not None and _edit_taken(edit, around):
            turn.steps.append(_to_editing(reply.text, reply.calls, edit))
            return turn.ended(Ending.EDITING, "")
        try:
            step = _step(reply.text, reply.calls, turn, around)
        except _LedgerFailedError as stopped:
            turn.steps.append(stopped.step)
            return turn.ended(Ending.LEDGER_FAILED, "", stopped.error)
        except _AnsweredByProgramError as answered:
            turn.steps.append(answered.step)
            return turn.ended(Ending.ANSWERED_BY_PROGRAM, answered.words)
        turn.steps.append(step)
        wrong_in_a_row = wrong_in_a_row + 1 if step.wrong else 0
        if wrong_in_a_row == 2:
            return turn.ended(Ending.TWO_MISSTEPS, TWO_MISSTEPS_REPLY)
    return turn.ended(Ending.STEP_LIMIT, STEP_LIMIT_REPLY)


def close_recording(
    result: TurnResult, ending: str, reply: str, proposals: tuple[str, ...]
) -> TurnResult:
    """这个函数给结束在记账的 ``result`` 补上最后一步的结果，和程序自己的话。

    ``ending`` 用一个词说记账怎么收场。``proposals`` 是留在账本里等的提议的标识，
    账本收下几笔买卖就有几个；一笔都没收下就是空的。

    什么时候出错：这一轮的结局不是 ``RECORDING``，抛 ValueError。
    """
    if result.ending is not Ending.RECORDING:
        raise ValueError(f"the turn did not go to recording: {result.ending.value}")
    *earlier, last = result.steps
    handed = recording_text(ending)
    calls = tuple(
        dataclasses.replace(call, result=handed) if isinstance(call, TakenCall) else call
        for call in last.calls
    )
    items = (
        *result.chat.items,
        *(ToolResult(name=call.call.name, content=call.result) for call in calls),
        Message(Role.ASSISTANT, reply),
    )
    kept = result.chat.proposals + ((proposals,) if proposals else ())
    return dataclasses.replace(
        result,
        reply=reply,
        steps=(*earlier, dataclasses.replace(last, calls=calls)),
        chat=Chat(items=items, proposals=kept),
    )


def close_editing(
    result: TurnResult, ending: str, reply: str, proposals: tuple[str, ...]
) -> TurnResult:
    """这个函数给结束在改一笔或删一笔的 ``result`` 补上最后一步的结果，和程序自己的话。

    ``ending`` 用一个词说这次改动怎么收场。``proposals`` 里放它提出的那份提议的标识，没提就是空的。

    什么时候出错：这一轮的结局不是 ``EDITING``，抛 ValueError。
    """
    if result.ending is not Ending.EDITING:
        raise ValueError(f"the turn did not go to a change: {result.ending.value}")
    *earlier, last = result.steps
    handed = editing_text(ending)
    calls = tuple(
        dataclasses.replace(call, result=handed) if isinstance(call, TakenCall) else call
        for call in last.calls
    )
    items = (
        *result.chat.items,
        *(ToolResult(name=call.call.name, content=call.result) for call in calls),
        Message(Role.ASSISTANT, reply),
    )
    kept = result.chat.proposals + ((proposals,) if proposals else ())
    return dataclasses.replace(
        result,
        reply=reply,
        steps=(*earlier, dataclasses.replace(last, calls=calls)),
        chat=Chat(items=items, proposals=kept),
    )


def _edit_taken(call: ToolCall, around: _Around) -> bool:
    """这个函数判断一次改或删，是不是交给程序去办。

    时间是从更长的时间里截出来的，也交给程序。程序说它固定的话，不把调用退回给模型。
    模型只给日期补上今年的，同样按别处的判法办（``edit_calls.this_year_read``）。
    """
    verdict = judge_edit(call, around.user_said, now=around.now, zone=around.zone)
    return isinstance(verdict, EditCall)


def first_edit(calls: Sequence[ToolCall]) -> ToolCall | None:
    """这个函数返回一步里第一个改或删一笔买卖的调用，没有就返回 ``None``。"""
    return next((call for call in calls if call.name in EDIT_TOOLS), None)


def _to_editing(text: str, calls: Sequence[ToolCall], edit: ToolCall) -> Step:
    """这个函数造出交给改动的那一步：第一个改或删的调用算接下，其余都不执行。"""
    handled: list[TakenCall | RefusedCall | NotRunCall] = []
    for call in calls:
        if call is edit:
            handled.append(TakenCall(call=call, tool=ToolName(call.name), result=""))
        else:
            handled.append(NotRunCall(call=call, result=not_done_text()))
    return Step(text=text, calls=tuple(handled))


def _to_recording(text: str, calls: Sequence[ToolCall], user_said: Sequence[str]) -> Step:
    """这个函数造出交给记账的那一步：记账的调用算接下，其余调用都不执行。"""
    handled: list[TakenCall | RefusedCall | NotRunCall] = []
    for call in calls:
        verdict = judge(call, user_said)
        if call.name == ToolName.PROPOSE_TRADE_ADD.value and isinstance(verdict, Accepted):
            handled.append(
                TakenCall(call=call, tool=verdict.tool, result="", dropped=verdict.dropped)
            )
        else:
            handled.append(NotRunCall(call=call, result=not_run_text()))
    return Step(text=text, calls=tuple(handled))


def _as_kept(calls: Sequence[ToolCall]) -> tuple[ToolCall, ...]:
    """这个函数返回聊天里存的调用：没有参数的工具，存下来的参数是空的。

    为什么：模型给这类工具写的参数不读就丢掉。
    再交回给模型，它写的数就会带进下一次问。
    """
    return tuple(
        ToolCall(name=call.name, arguments={}) if _takes_nothing(call.name) else call
        for call in calls
    )


def _takes_nothing(name: str) -> bool:
    tool = tool_named(name)
    return tool is not None and not tool.arguments


def _step(text: str, calls: Sequence[ToolCall], turn: _Turn, around: _Around) -> Step:
    """这个函数按顺序判并执行一步里的每个调用，把每个结果都交回去。"""
    handled: list[TakenCall | RefusedCall | NotRunCall] = []
    edit = first_edit(calls)
    for index, call in enumerate(calls):
        if call.name in EDIT_TOOLS and call is not edit:
            not_done = NotRunCall(call=call, result=not_done_text())
            handled.append(not_done)
            turn.items.append(ToolResult(name=call.name, content=not_done.result))
            continue
        try:
            done = _handled(call, turn, around)
        except LedgerError as error:
            if error.kind not in _TOLD_TO_THE_MODEL:
                raise _LedgerFailedError(error, Step(text=text, calls=tuple(handled))) from None
            # 只有接下的调用才碰账本，所以它的工具一定在清单里。
            tool = ToolName(call.name)
            done = TakenCall(call=call, tool=tool, result=ledger_error_text(error))
        except _AnsweredByProgramError as answered:
            rest = [NotRunCall(call=other, result=skipped_text()) for other in calls[index + 1 :]]
            for one in (*answered.step.calls, *rest):
                turn.items.append(ToolResult(name=one.call.name, content=one.result))
            step = Step(text=text, calls=(*handled, *answered.step.calls, *rest))
            raise _AnsweredByProgramError(answered.words, step) from None
        handled.append(done)
        turn.items.append(ToolResult(name=call.name, content=done.result))
    return Step(text=text, calls=tuple(handled))


def _handled(call: ToolCall, turn: _Turn, around: _Around) -> TakenCall | RefusedCall:
    """这个函数判一个调用，接下的才执行。"""
    asset: str | None = None
    if call.name in NARROWED_TOOLS:
        verdict, asset = judge_read(call, around.user_said)
        period = verdict.arguments.get("period") if isinstance(verdict, Accepted) else None
        if period is not None and is_cut(period, around.user_said, around.now, around.zone):
            verdict = cut_misstep(period)
    elif call.name in EDIT_TOOLS:
        # 走到这里的只会是没被接下的第一次改动；接下的那一次已经结束了循环。
        edit_verdict = judge_edit_at(call, around.user_said, now=around.now, zone=around.zone)
        if isinstance(edit_verdict, EditCall):
            raise AssertionError("a change taken is gone on with before the step is run")
        verdict = edit_verdict
    else:
        verdict = judge(call, around.user_said)
    if isinstance(verdict, Misstep):
        if _period_not_copied(verdict):
            result = period_misstep_text(verdict, around.user_said[-1])
        else:
            result = misstep_text(verdict)
        return RefusedCall(call=call, misstep=verdict, result=result)
    if verdict.tool in READ_TOOLS:
        found = look_up(
            verdict, asset, around.ledger, around.user_said, now=around.now, zone=around.zone
        )
        if isinstance(found, ProgramWords):
            taken = TakenCall(
                call=call, tool=verdict.tool, result=answered_by_program_text(found.words)
            )
            raise _AnsweredByProgramError(found.words, Step(text="", calls=(taken,)))
        return TakenCall(
            call=call,
            tool=verdict.tool,
            result=lookup_text(found),
            dropped=verdict.dropped,
            lookup=found,
        )
    result = _run(verdict, around.ledger, turn.chat.proposals)
    return TakenCall(call=call, tool=verdict.tool, result=result, dropped=verdict.dropped)


def _period_not_copied(misstep: Misstep) -> bool:
    """这个函数判断这次判错，是不是时间不是用户的原话。"""
    return misstep.kind is MisstepKind.NOT_COPIED and misstep.detail.startswith("'period' is ")


def _checked_words(text: str, steps: Sequence[Step], said: str) -> tuple[str, Withheld | None]:
    """这个函数返回模型最后的话；没过检查就换成程序的话，并说为什么。

    有没有查过账本，检查不一样。查过的，话里每个数必须在账本给的结果、表里，
    或用户刚说的话里。没查过的，话里不能有看着像金额的数。
    模型的话留在这一步里备查。聊天记录里存的是程序的话，所以错的数不会再被模型读到。
    """
    taken = [call for step in steps for call in step.calls if isinstance(call, TakenCall)]
    lookups = [call.lookup for call in taken if call.lookup is not None]
    if not lookups:
        withheld = check_plain_answer(text)
        return (NO_TABLE, withheld) if withheld is not None else (text, None)
    against = [call.result for call in taken]
    against.extend(line for lookup in lookups for line in lookup_lines(lookup))
    against.append(said)
    withheld = check_explanation(text, against)
    return (AFTER_A_TABLE, withheld) if withheld is not None else (text, None)


def _run(accepted: Accepted, ledger: LedgerPort, proposals: Sequence[tuple[str, ...]]) -> str:
    """这个函数返回接下的非读账本调用，程序交回去的结果。

    问提议的状态时，对上一次留在账本里等的每份提议，各问一次账本。
    """
    if accepted.tool is ToolName.GET_PROPOSAL_STATUS:
        if not proposals:
            return no_proposal_text()
        return status_text([ledger.proposal_status(one) for one in proposals[-1]])
    return not_connected_text()
