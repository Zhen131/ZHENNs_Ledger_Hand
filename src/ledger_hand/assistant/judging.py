"""这个文件管一件事：模型每调一次工具，程序先判这次调用合不合规矩。

工具调用不可信。judge 拿到一次调用和用户本次聊天说过的全部话，
返回 Accepted（收下这次调用），或 Misstep（错在哪一步）。
Misstep 的说明是写给模型看的话，让它能重试。错步有六种，见 MisstepKind。

这个文件不管工具怎么执行，也不管抄来的话怎么转成数字，那在别处。
一个决定：不带参数的工具，模型给什么参数都不读，只记下名字。
因为模型常给 propose_trade_add 塞买卖的数字。
丢掉它们就不会白判错，也保证模型写的数字进不了账本。2026-11-24 定（第一步第一次量分之后）。
带参数的工具遇到不认识的参数仍算错步，否则查询范围会悄悄变成全部。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ledger_hand.assistant.tools import (
    NUMBER_FIELDS,
    Argument,
    ArgumentKind,
    Need,
    Tool,
    ToolName,
    tool_named,
)
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss
from ledger_hand.ports import ToolCall


class MisstepKind(enum.Enum):
    """工具调用错在哪一步。

    - UNKNOWN_TOOL：叫的工具不是八个之一。
    - UNKNOWN_ARGUMENT：给了工具没有的参数。
    - MISSING_ARGUMENT：漏了必填的参数。
    - NOT_TEXT：参数不是文字。
    - NOT_A_CHOICE：选项不在清单里。
    - NOT_COPIED：抄的话不是用户说过的话的一部分。
    """

    UNKNOWN_TOOL = "unknown_tool"
    UNKNOWN_ARGUMENT = "unknown_argument"
    MISSING_ARGUMENT = "missing_argument"
    NOT_TEXT = "not_text"
    NOT_A_CHOICE = "not_a_choice"
    NOT_COPIED = "not_copied"


@dataclass(frozen=True, kw_only=True)
class Misstep:
    """一个错步：哪一种，加一句给模型看的说明。"""

    kind: MisstepKind
    detail: str


@dataclass(frozen=True, kw_only=True)
class Accepted:
    """被收下的调用：工具、给的参数（都是文字）、被丢掉的参数的名字。

    dropped 是模型塞给不带参数的工具的那些参数的名字。
    它们的值不留，所以判完之后没有任何地方能用到。
    """

    tool: ToolName
    arguments: Mapping[str, str]
    dropped: tuple[str, ...] = ()


def judge(call: ToolCall, user_said: Sequence[str]) -> Accepted | Misstep:
    """这个函数拿 call 对照八个工具和用户本次聊天说过的话，判它合不合规矩。

    可选参数给了空白文字，算没给。
    模型常把看到的参数全填上，而空的参数不是用户的话。

    什么时候出错：不抛错，错了就返回 Misstep，让模型改了再调。
    """
    tool = tool_named(call.name)
    if tool is None:
        return Misstep(
            kind=MisstepKind.UNKNOWN_TOOL, detail=f"There is no tool called {call.name!r}."
        )
    if not tool.arguments:
        return Accepted(tool=tool.name, arguments={}, dropped=tuple(call.arguments))
    given: dict[str, str] = {}
    for name, value in call.arguments.items():
        argument = tool.argument(name)
        if argument is None:
            return Misstep(
                kind=MisstepKind.UNKNOWN_ARGUMENT,
                detail=f"{tool.name.value} takes no argument {name!r}.",
            )
        if not isinstance(value, str):
            return Misstep(kind=MisstepKind.NOT_TEXT, detail=f"The argument {name!r} must be text.")
        if value.strip() or argument.need is Need.REQUIRED:
            given[name] = value
    return _checked(tool, given, user_said)


def _checked(tool: Tool, given: dict[str, str], user_said: Sequence[str]) -> Accepted | Misstep:
    for argument in tool.arguments:
        value = given.get(argument.name)
        if value is None:
            if argument.need is Need.REQUIRED:
                return Misstep(
                    kind=MisstepKind.MISSING_ARGUMENT,
                    detail=f"{tool.name.value} needs the argument {argument.name!r}.",
                )
            continue
        problem = _problem(argument, value, given, user_said)
        if problem is not None:
            return problem
    return Accepted(tool=tool.name, arguments=given)


def _problem(
    argument: Argument, value: str, given: Mapping[str, str], user_said: Sequence[str]
) -> Misstep | None:
    if argument.kind is ArgumentKind.CHOICE:
        if value in argument.choices:
            return None
        return Misstep(
            kind=MisstepKind.NOT_A_CHOICE,
            detail=(
                f"{argument.name!r} must be one of {', '.join(argument.choices)}, not {value!r}."
            ),
        )
    # 抄来的话是不是用户原话的一部分，和 extraction.passage 判抄来的片段一样。
    # 全角半角、连续空白先理平，大小写不理；切断数字的片段不算。
    # 举例："0.0016" 不是 "改成 0.00167" 的一部分。
    # 数字栏的新值按数字来判。用户的每句话单独找一遍。
    as_number = argument.name == "new_value" and given.get("field") in NUMBER_FIELDS
    find = _find_number if as_number else _find
    if any(isinstance(find(Passage(said), value), Piece) for said in user_said):
        return None
    return Misstep(
        kind=MisstepKind.NOT_COPIED,
        detail=(
            f"{argument.name!r} is {value!r}, which is not copied from what the user said. "
            "Copy the user's own words exactly; never convert or rewrite them."
        ),
    )


def judge_argument(
    tool: ToolName, name: str, given: Mapping[str, object], user_said: Sequence[str]
) -> Misstep | None:
    """这个函数单独判一次调用里的一个参数 name，没毛病就返回 None。

    given 是这次调用的全部参数：调用指明的栏是数字栏时，新值要按数字判。
    工具没有的参数、不是文字的参数、漏掉的参数，在这里各算错。
    不管这次调用的其余部分怎么样。
    程序用它说清一次错调用里哪些参数是对的。
    """
    known = tool_named(tool.value)
    argument = known.argument(name) if known is not None else None
    if argument is None:
        return Misstep(
            kind=MisstepKind.UNKNOWN_ARGUMENT, detail=f"{tool.value} takes no argument {name!r}."
        )
    value = given.get(name)
    if value is None:
        return Misstep(
            kind=MisstepKind.MISSING_ARGUMENT, detail=f"{tool.value} needs the argument {name!r}."
        )
    if not isinstance(value, str):
        return Misstep(kind=MisstepKind.NOT_TEXT, detail=f"The argument {name!r} must be text.")
    texts = {key: text for key, text in given.items() if isinstance(text, str)}
    return _problem(argument, value, texts, user_said)


def _find(passage: Passage, value: str) -> Piece | PieceMiss:
    return passage.find(value)


def _find_number(passage: Passage, value: str) -> Piece | PieceMiss:
    return passage.find_number(value)
