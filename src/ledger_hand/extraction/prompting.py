"""这个文件管一件事：一版提示词是什么，和它为一段话拼出的消息。

PromptVersion 是说明、例子、回答读不懂时再问用的话，
和抽取的回答要符合的表：没有自己的表就用 REPLY_TABLE。
每一版放在 prompts 文件夹里自己的文件，例子放在它旁边的文件。
这样试验用的句子可以和例子对照检查。

build_messages 把一版摆成一场对话。说明当系统消息，每个例子是用户说的话和模型写的表，
最后才是要读的话。这样摆，例子正好是要模型接着往下演的那种来回。
再问一次时，多加一条用户消息，说上次错在哪。
这个文件不发消息，也不读回答。没有特别的决定。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.extraction.reply_parser import ReplyProblem
from ledger_hand.extraction.reply_table import REPLY_TABLE, TRADES_KEY, Field
from ledger_hand.ports import JsonSchema, Message, Role

type ExampleRow = Mapping[Field, str]
"""One row of an example's table; a field that is left out is empty."""

# 一版再问用的话里，放「上次错在哪」的位置。
PROBLEM_MARK = "<problem>"


@dataclass(frozen=True)
class Example:
    """这个类是一段编出来的话，和模型应该为它写的表。"""

    passage: str
    rows: tuple[ExampleRow, ...]


@dataclass(frozen=True)
class PromptVersion:
    """这个类是一版提示词。

    ask_again 里 PROBLEM_MARK 要正好出现一次，上次回答错在哪的话放在那里。
    reply_table 是这一版交给模型的表。自带的表可以在行的列表外多加键，读回答时不理它们。

    什么时候出错：ask_again 里 PROBLEM_MARK 的次数不是一次，抛 ValueError。
    """

    name: str
    instructions: str
    examples: tuple[Example, ...]
    ask_again: str
    reply_table: JsonSchema = dataclasses.field(default_factory=lambda: REPLY_TABLE)

    def __post_init__(self) -> None:
        if self.ask_again.count(PROBLEM_MARK) != 1:
            raise ValueError(f"the words for asking again must hold {PROBLEM_MARK} once")


def example_row(**cells: str) -> ExampleRow:
    """这个函数用关键字写的字段名拼出一行；没给的字段就是空。"""
    return {Field(name): text for name, text in cells.items()}


def example_reply(example: Example) -> str:
    """这个函数把 example 的表写成模型应该写的样子（JSON 文字）。"""
    rows = [{field.value: row.get(field, "") for field in Field} for row in example.rows]
    return json.dumps({TRADES_KEY: rows}, ensure_ascii=False)


def build_messages(
    prompt: PromptVersion, passage: str, problem: ReplyProblem | None = None
) -> tuple[Message, ...]:
    """这个函数拼出要 passage 那张表的整场对话。

    带 problem 时，最后多一条消息，说上次回答错在哪。
    """
    messages = [Message(Role.SYSTEM, prompt.instructions)]
    for example in prompt.examples:
        messages.append(Message(Role.USER, example.passage))
        messages.append(Message(Role.ASSISTANT, example_reply(example)))
    messages.append(Message(Role.USER, passage))
    if problem is not None:
        messages.append(Message(Role.USER, prompt.ask_again.replace(PROBLEM_MARK, problem.value)))
    return tuple(messages)
