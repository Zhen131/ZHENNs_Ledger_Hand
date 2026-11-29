"""这个文件管一件事：规则读不懂回答时，问模型什么，以及怎么读模型的回答。

规则读不懂整句回答时，让模型从里面抄出给答案的那一小段（Wanted）。
模型回的是一个 JSON 对象，只有一个文字：{"phrase": "..."}。
ANSWER_TABLE 是这个形状写成的 JSON schema，随每次调用发给模型。
read_copy_reply 交回这个片段；形状不对就交回 CopyReplyUnreadable，说明差在哪。
它不会替模型改错，也不会因为模型写了什么而抛错。

这个文件不管片段是不是回答的一部分，那是 answer_phrase.py 的事。
形状只有三条：模型自己说完、字数不超上限、是合法 JSON 且 phrase 是合法文字。
没有特别的决定。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.strict_json import RepeatedKeyError, is_text, strict_json
from ledger_hand.ports import FinishReason, ModelReply

# 回答最长也就和一段话一样长，抄出的片段更短，所以字数超过 10 万的回答不读。
MAX_COPY_REPLY_CHARACTERS = 100_000

_PHRASE_KEY = "phrase"


class Wanted(enum.Enum):
    """这个类列出要模型从回答里抄的东西。"""

    SIDE = "side"
    COIN = "coin"
    QUANTITY = "quantity"
    PRICE = "price"
    TOTAL = "total"
    FEE = "fee"
    FEE_COIN = "fee coin"
    TIME = "time"
    YES_OR_NO = "yes or no"


@dataclass(frozen=True)
class AnswerPromptVersion:
    """这个类是「从回答里抄一小段」的一版提示词。

    fields 用发给模型的话，描述每一样可能要抄的东西。
    ask_again 里 PROBLEM_MARK 要正好出现一次。
    """

    name: str
    instructions: str
    fields: Mapping[Wanted, str]
    ask_again: str

    def __post_init__(self) -> None:
        if set(self.fields) != set(Wanted):
            raise ValueError("a version must describe everything that may be wanted")
        if self.ask_again.count(PROBLEM_MARK) != 1:
            raise ValueError(f"the words for asking again must hold {PROBLEM_MARK} once")


ANSWER_TABLE: Mapping[str, object] = {
    "type": "object",
    "properties": {_PHRASE_KEY: {"type": "string"}},
    "required": [_PHRASE_KEY],
    "additionalProperties": False,
}


class CopyProblem(enum.Enum):
    """这个类列出回答没合上形状的各种原因。"""

    CUT_OFF = "the model stopped at the length limit, so the reply is not whole"
    TOO_LONG = "the reply is longer than any copy of a piece of an answer"
    NOT_JSON = "the reply is not valid JSON"
    REPEATED_KEY = "the reply writes the same key twice in one object"
    NO_PHRASE = "the reply is not an object with a text under 'phrase'"


@dataclass(frozen=True)
class CopyReplyUnreadable:
    """这个类表示回答不合形状，problem 说明差在哪。"""

    problem: CopyProblem


def read_copy_reply(reply: ModelReply) -> str | CopyReplyUnreadable:
    """这个函数取出 reply 里模型写的片段，原样不改（可以是空的）；取不出就说明原因。

    什么时候出错：不抛错。被截断、太长、不是 JSON、键写了两遍、
    没有文字的 phrase，都返回 CopyReplyUnreadable。
    """
    if reply.record.finish is FinishReason.LENGTH_LIMIT:
        return CopyReplyUnreadable(CopyProblem.CUT_OFF)
    if len(reply.text) > MAX_COPY_REPLY_CHARACTERS:
        return CopyReplyUnreadable(CopyProblem.TOO_LONG)
    try:
        parsed = strict_json(reply.text)
    except RepeatedKeyError:
        return CopyReplyUnreadable(CopyProblem.REPEATED_KEY)
    except (ValueError, RecursionError):
        return CopyReplyUnreadable(CopyProblem.NOT_JSON)
    phrase = parsed.get(_PHRASE_KEY) if isinstance(parsed, dict) else None
    if not isinstance(phrase, str) or not is_text(phrase):
        return CopyReplyUnreadable(CopyProblem.NO_PHRASE)
    return phrase
