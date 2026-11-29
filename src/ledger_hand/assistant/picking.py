"""这个文件管一件事：程序问「哪一笔」或「哪个数跟着变」，读用户的回答。

多笔买卖符合一次修改或删除时，程序按时间排好、从 1 编号列出来，问选哪笔。
改数量、成交价或成交金额后，三个数对不上时，程序问另外两个里哪个跟着变。
用户的下一句话就是回答，由规则来读，从不交给模型。

read_pick 读一个编号，read_follower 读两个数里哪个跟着变。
这个文件不管怎么列清单、怎么提问。
没有特别的决定。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.core.followup import Cell
from ledger_hand.core.trade import Amount
from ledger_hand.extraction.answer_words import CANCEL_WORDS, CELL_WORDS, tidy

# 程序最多列出并询问几笔符合的买卖。再多就没法一眼读完，
# 程序会请用户说得更具体些。这是猜的，要核。要看真人怎么读这个清单。
MOST_LISTED = 10

_CHINESE = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
_ENGLISH = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
}
_DIGITS = re.compile(r"^(?:#|no\.? ?)?(?P<n>[0-9]{1,2})$")
_DI = re.compile(
    r"^(?:选|要)?第 ?(?P<n>[0-9]{1,2}|[一二三四五六七八九十]) ?(?:笔|个|条|项|种)?(?:交易)?$"
)
_ORDINAL = re.compile(
    r"^(?:the )?(?:(?P<word>[a-z]+)|(?P<n>[0-9]{1,2})(?:st|nd|rd|th))(?: one| trade)?$"
)
_LAST = frozenset(
    {
        "最后一笔",
        "最后一个",
        "最后一条",
        "最后那笔",
        "最后那个",
        "最后",
        "last",
        "the last",
        "last one",
        "the last one",
        "the last trade",
    }
)


@dataclass(frozen=True)
class Picked:
    """选中的那笔买卖：它在清单里的编号，从 1 起。"""

    number: int


@dataclass(frozen=True)
class NotPicked:
    """没选中买卖，以及为什么，一句话，给用户看。"""

    why: str


def is_cancel(answer: str) -> bool:
    """这个函数问回答是不是要放弃手上等着的事，用记账流程自己的那批词。"""
    return tidy(answer) in CANCEL_WORDS


def _number(answer: str, last: int) -> int | None:
    """这个函数按 read_pick 的规则读出回答说的编号；没说编号就返回 None。"""
    text = tidy(answer)
    if text in _LAST:
        return last
    for pattern in (_DIGITS, _DI):
        found = pattern.fullmatch(text)
        if found is not None:
            n = found.group("n")
            return int(n) if n.isdigit() else _CHINESE[n]
    found = _ORDINAL.fullmatch(text)
    if found is None:
        return None
    if found.group("n") is not None:
        return int(found.group("n"))
    return _ENGLISH.get(found.group("word"))


def read_pick(answer: str, count: int) -> Picked | NotPicked:
    """这个函数读用户的回答，看选中 count 笔里的哪一笔。

    回答先经过 extraction.answer_words.tidy，除了编号不能有别的字。认这几种：

    - 数字："2"、"#2"、"no. 2"。
    - 「第」加数字（阿拉伯或中文），后面可带「笔」「个」「条」「项」，前面可带「选」「要」。
    - 英文序数，到第十："second"、"2nd"、"the second one"。
    - 最后一个：「最后一笔」「最后」、"last"、"the last one"。

    举例：回答「第二笔」，count 是 5 → 答 Picked(number=2)。
    举例：回答 "7"，count 是 5 → 答 NotPicked，说清清单从 1 到 5。

    什么时候出错：不抛错。读不出编号，或编号不在 1 到 count 之间，返回 NotPicked。
    """
    number = _number(answer, count)
    if number is None:
        return NotPicked(why=f"I could not read {answer.strip()!r} as the number of a trade.")
    if not 1 <= number <= count:
        return NotPicked(why=f"There is no trade {number} in the list; it runs from 1 to {count}.")
    return Picked(number=number)


# 三个数的名字，加上记账流程里已有的叫法。
_NAMES: dict[Amount, tuple[str, ...]] = {
    Amount.QUANTITY: CELL_WORDS[Cell.QUANTITY],
    Amount.PRICE: (*CELL_WORDS[Cell.PRICE], "成交价", "成交价格", "均价"),
    Amount.TOTAL: (*CELL_WORDS[Cell.TOTAL], "总价格"),
}
_AROUND = re.compile(r"^(?:让|改)?(?P<name>.+?) ?(?:跟着变|跟着改|跟着走|变|改|follows|changes)?$")


def read_follower(answer: str, offered: Sequence[Amount]) -> Amount | None:
    """这个函数读用户的回答，看 offered 里哪个数跟着变；读不出就返回 None。

    回答可以是 "1" 或 "2" 和同样的序数词（「第一种」、"the first one"）。
    也可以是数的名字（「总额」"total"、「成交价」"price"、「数量」"quantity"）。
    名字前后可带「跟着变」之类的话。不在 offered 里的名字不认。

    举例：offered 是（成交价, 成交金额），回答「总额跟着变」→ 答成交金额。
    """
    number = _number(answer, len(offered))
    if number is not None:
        return offered[number - 1] if 1 <= number <= len(offered) else None
    found = _AROUND.fullmatch(tidy(answer))
    name = found.group("name") if found is not None else ""
    named = [amount for amount in offered if name in _NAMES[amount]]
    return named[0] if len(named) == 1 else None
