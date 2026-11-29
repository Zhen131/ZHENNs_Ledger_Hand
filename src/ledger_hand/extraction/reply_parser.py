"""这个文件管一件事：把模型回的表读成一行一行，形状不对就说哪里不对。

回答要全部合乎表的形状才读，形状是这四条。
一，模型自己说完，不是撞到长度上限被截断，字数也不超上限。
二，是合法 JSON：没有 NaN 和 Infinity，一个对象里没有同一个键写两遍。
三，是个有 trades 键的对象，里面是列表，行数不超上限。
四，每一行是对象。表里的字段只要有，就是合法文字。side 只能是 buy、sell 或空。

形状之内，回答可以少写也可以多写。缺的字段和只有空格的字段都算空。
表里没有的键一概不理。形状之外的一律读不出来，并说明差在哪一条。
程序不会替模型改到合乎形状。

这个文件不管片段是不是原话的一部分，也不管片段什么意思。
没有特别的决定。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.core.trade import Side
from ledger_hand.extraction.reply_table import COPIED_FIELDS, SIDE_WORDS, TRADES_KEY, Field
from ledger_hand.extraction.strict_json import RepeatedKeyError, is_text, strict_json
from ledger_hand.ports import FinishReason, ModelReply

# 回答字数的上限：100 万字。一段话最长 16384 字、只抄片段，回答远用不到这么长。
# 超了的不读，这样一个回答最多花固定的功夫。
MAX_REPLY_CHARACTERS = 1_000_000

# 行数的上限：200 行。默认的回答长度只装得下十来行，一段话说不了这么多笔买卖。
MAX_ROWS = 200


class ReplyProblem(enum.Enum):
    """这个类列出回答没合上表的形状的各种原因。"""

    CUT_OFF = "the model stopped at the length limit, so the reply is not whole"
    TOO_LONG = "the reply is longer than any answer to one passage"
    NOT_JSON = "the reply is not valid JSON"
    REPEATED_KEY = "the reply writes the same key twice in one object"
    NO_TRADES_LIST = "the reply is not an object with a list under 'trades'"
    TOO_MANY_ROWS = "the reply lists more rows than one passage can hold"
    ROW_NOT_AN_OBJECT = "a row of the reply is not an object"
    CELL_NOT_TEXT = "a field of a row holds something other than valid text"
    SIDE_NOT_ALLOWED = "the side of a row is not 'buy', 'sell' or empty"


@dataclass(frozen=True)
class ReplyRow:
    """这个类是模型写的一行，原样不改。

    cells 只放不空的字段，文字和模型写的一字不差；空的字段不放。
    """

    side: Side | None
    cells: Mapping[Field, str]

    @property
    def is_empty(self) -> bool:
        return self.side is None and not self.cells


@dataclass(frozen=True)
class ReplyRows:
    """合乎表形状的回答，行按模型写的先后放着。"""

    rows: tuple[ReplyRow, ...]


@dataclass(frozen=True)
class Unreadable:
    """不合表形状的回答，problem 说明差在哪一条。"""

    problem: ReplyProblem


class _NotTheTableError(Exception):
    """这个类是内部用的错误，表示读出来的回答不合形状，并带着原因。"""

    def __init__(self, problem: ReplyProblem) -> None:
        super().__init__(problem)
        self.problem = problem


class _Number:
    """这个类代表 JSON 里的一个数。表里从来不放数，所以不需要它的值，
    也就不会真去造一个几千位的大数。"""


def read_reply(reply: ModelReply) -> ReplyRows | Unreadable:
    """这个函数读出模型这次回答的各行；形状不对就说明原因。

    先看有没有被截断、是不是太长，再当 JSON 读，最后按表的形状取行。
    模型写什么都不会让它抛错：读不出来一律返回 Unreadable。
    """
    if reply.record.finish is FinishReason.LENGTH_LIMIT:
        return Unreadable(ReplyProblem.CUT_OFF)
    if len(reply.text) > MAX_REPLY_CHARACTERS:
        return Unreadable(ReplyProblem.TOO_LONG)
    try:
        parsed = strict_json(reply.text, parse_int=_number, parse_float=_number)
    except RepeatedKeyError:
        return Unreadable(ReplyProblem.REPEATED_KEY)
    except (ValueError, RecursionError):
        # RecursionError 是列表或对象套得比读法能走的层数还深。
        return Unreadable(ReplyProblem.NOT_JSON)
    try:
        return ReplyRows(_rows(parsed))
    except _NotTheTableError as error:
        return Unreadable(error.problem)


def _number(_text: str) -> _Number:
    return _Number()


def _rows(parsed: object) -> tuple[ReplyRow, ...]:
    if not isinstance(parsed, dict) or not isinstance(parsed.get(TRADES_KEY), list):
        raise _NotTheTableError(ReplyProblem.NO_TRADES_LIST)
    listed: list[object] = parsed[TRADES_KEY]
    if len(listed) > MAX_ROWS:
        raise _NotTheTableError(ReplyProblem.TOO_MANY_ROWS)
    return tuple(_row(item) for item in listed)


def _row(item: object) -> ReplyRow:
    if not isinstance(item, dict):
        raise _NotTheTableError(ReplyProblem.ROW_NOT_AN_OBJECT)
    side_word = item.get(Field.SIDE.value, "")
    if not is_text(side_word):
        raise _NotTheTableError(ReplyProblem.CELL_NOT_TEXT)
    if side_word not in SIDE_WORDS:
        raise _NotTheTableError(ReplyProblem.SIDE_NOT_ALLOWED)
    cells: dict[Field, str] = {}
    for field in COPIED_FIELDS:
        text = item.get(field.value, "")
        if not is_text(text):
            raise _NotTheTableError(ReplyProblem.CELL_NOT_TEXT)
        if text.strip():
            cells[field] = text
    return ReplyRow(SIDE_WORDS[side_word], cells)
