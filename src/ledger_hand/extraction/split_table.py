"""这个文件管一件事：先切分一段话时模型要填的表，和怎么读它的回答。

切分是抽取之前的一步（splitting.py）。模型要为这段话说的每笔买卖，抄出那笔买卖要用的原话片段。
一个细节只说了一次、却属于好几笔时，每一笔里都放一份。
SPLIT_TABLE 是这个回答写成的 JSON schema，随调用发给模型。
read_split_reply 按它读回答，交回每笔买卖的片段；形状不对就交回 SplitUnreadable，说明差在哪。
它不会替模型改错，也不会因为模型写了什么而抛错。

形状只有这些：模型自己说完，字数不超上限，是合法 JSON，没有键写了两遍或 NaN。
是个有 trades 键的对象，里面是不超过上限条数的列表。
每条是对象，pieces 是不超过上限的列表，每个都是合法文字。
这个文件不管片段是不是原话的一部分。没有特别的决定。
"""

from __future__ import annotations

import enum
import json
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.strict_json import RepeatedKeyError, is_text, strict_json
from ledger_hand.ports import FinishReason, ModelReply

# 一段话最长 16384 字，切分的回答远不会这么长。超过 100 万字的回答不读。
MAX_SPLIT_REPLY_CHARACTERS = 1_000_000
# 买卖条数上限 100，片段个数上限 100，都比一段话和一笔买卖需要的多得多。
MAX_SPLIT_TRADES = 100
MAX_PIECES = 100

_TRADES_KEY = "trades"
_PIECES_KEY = "pieces"

SPLIT_TABLE: Mapping[str, object] = {
    "type": "object",
    "properties": {
        _TRADES_KEY: {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {_PIECES_KEY: {"type": "array", "items": {"type": "string"}}},
                "required": [_PIECES_KEY],
                "additionalProperties": False,
            },
        }
    },
    "required": [_TRADES_KEY],
    "additionalProperties": False,
}


class SplitProblem(enum.Enum):
    """这个类列出回答没合上切分表形状的各种原因。"""

    CUT_OFF = "the model stopped at the length limit, so the reply is not whole"
    TOO_LONG = "the reply is longer than any split of one passage"
    NOT_JSON = "the reply is not valid JSON"
    REPEATED_KEY = "the reply writes the same key twice in one object"
    NO_TRADES_LIST = "the reply is not an object with a list under 'trades'"
    TOO_MANY_TRADES = "the reply lists more trades than one passage can hold"
    TRADE_NOT_AN_OBJECT = "a trade of the reply is not an object"
    NO_PIECES_LIST = "a trade of the reply has no list under 'pieces'"
    TOO_MANY_PIECES = "a trade of the reply lists more pieces than a trade needs"
    PIECE_NOT_TEXT = "a piece of the reply is not valid text"


@dataclass(frozen=True)
class SplitUnreadable:
    """这个类表示回答不合表的形状，problem 说明差在哪。"""

    problem: SplitProblem


class _NotTheTableError(Exception):
    def __init__(self, problem: SplitProblem) -> None:
        super().__init__(problem)
        self.problem = problem


def read_split_reply(reply: ModelReply) -> tuple[tuple[str, ...], ...] | SplitUnreadable:
    """这个函数照写的样子取出 reply 里每笔买卖的片段；不合表就说明原因。

    什么时候出错：不抛错。被截断、太长、不是 JSON、形状不对，一律返回 SplitUnreadable。
    """
    if reply.record.finish is FinishReason.LENGTH_LIMIT:
        return SplitUnreadable(SplitProblem.CUT_OFF)
    if len(reply.text) > MAX_SPLIT_REPLY_CHARACTERS:
        return SplitUnreadable(SplitProblem.TOO_LONG)
    try:
        parsed = strict_json(reply.text)
    except RepeatedKeyError:
        return SplitUnreadable(SplitProblem.REPEATED_KEY)
    except (ValueError, RecursionError):
        return SplitUnreadable(SplitProblem.NOT_JSON)
    try:
        return _trades(parsed)
    except _NotTheTableError as error:
        return SplitUnreadable(error.problem)


def _trades(parsed: object) -> tuple[tuple[str, ...], ...]:
    if not isinstance(parsed, dict) or not isinstance(parsed.get(_TRADES_KEY), list):
        raise _NotTheTableError(SplitProblem.NO_TRADES_LIST)
    listed: list[object] = parsed[_TRADES_KEY]
    if len(listed) > MAX_SPLIT_TRADES:
        raise _NotTheTableError(SplitProblem.TOO_MANY_TRADES)
    return tuple(_pieces(item) for item in listed)


def _pieces(item: object) -> tuple[str, ...]:
    if not isinstance(item, dict):
        raise _NotTheTableError(SplitProblem.TRADE_NOT_AN_OBJECT)
    pieces = item.get(_PIECES_KEY)
    if not isinstance(pieces, list):
        raise _NotTheTableError(SplitProblem.NO_PIECES_LIST)
    if len(pieces) > MAX_PIECES:
        raise _NotTheTableError(SplitProblem.TOO_MANY_PIECES)
    if not all(is_text(piece) for piece in pieces):
        raise _NotTheTableError(SplitProblem.PIECE_NOT_TEXT)
    return tuple(pieces)


@dataclass(frozen=True)
class SplitExample:
    """这个类是一段编出来的话，和模型应该为它每笔买卖抄出的片段。"""

    passage: str
    trades: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class SplitPromptVersion:
    """这个类是切分一段话的一版提示词。

    ask_again 里 PROBLEM_MARK 要正好出现一次，上次回答错在哪的话放在那里。

    什么时候出错：PROBLEM_MARK 的次数不是一次，抛 ValueError。
    """

    name: str
    instructions: str
    examples: tuple[SplitExample, ...]
    ask_again: str

    def __post_init__(self) -> None:
        if self.ask_again.count(PROBLEM_MARK) != 1:
            raise ValueError(f"the words for asking again must hold {PROBLEM_MARK} once")


def example_split_reply(example: SplitExample) -> str:
    """这个函数把 example 的表写成模型应该写的样子（JSON 文字）。"""
    trades = [{_PIECES_KEY: list(pieces)} for pieces in example.trades]
    return json.dumps({_TRADES_KEY: trades}, ensure_ascii=False)
