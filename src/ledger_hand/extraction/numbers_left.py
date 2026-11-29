"""这个文件管一件事：找出原话里写了、却没有哪笔买卖用上的数。

numbers_left_over 交回这些数，照原话写的样子，按原话的先后。
extractor.py 把它们合成一条问题，当提醒：可能漏了一笔买卖。
扣数按写法扣，不按位置：一笔买卖用上一个数，抵掉原话里写法相同的一个数。
先要去掉两种不是用户说的数的「一」。一是「一共」的「一」。
二是紧挨成交价的「一个」「一股」的「一」，前提是这笔的数量和成交价都读出来了。
还要「一个」加成交价正好读成那个价，并且贴在小句的边上。
别的「一」都还算数，比如「一股都没卖」「第一笔」「再买一个65000」。

这个文件不认哪些字是数，那是 passage_numbers.py 的事。
哪些数被一笔买卖用上，由 row_draft.py 定。
"""

from __future__ import annotations

import collections
from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.core.numbers import ALTOGETHER, Recognised, is_per_one, read_amount
from ledger_hand.extraction.passage import NumberPlace, Passage, ends_clause
from ledger_hand.extraction.row_draft import PricePlace, RowDraft

_ONE = "一"


def numbers_left_over(passage: Passage, rows: Sequence[RowDraft]) -> tuple[str, ...]:
    """这个函数交回原话里没有任何一行用上的数，照原话写的样子。

    举例：「买了0.1个BTC，一个65000，一共花了6000 USDT」，一行用了 0.1、65000 和 6000
    → 答：什么都不剩。没有任何一行 → 答：每个数都剩下。
    """
    places = passage.number_places
    around = _Around(
        text=passage.text,
        held=tuple(span for row in rows for span in row.held),
        prices=tuple(
            row.price for row in rows if row.price is not None and row.draft.quantity is not None
        ),
        number_starts=frozenset(place.start for place in places),
    )
    unaccounted = collections.Counter(number for row in rows for number in row.numbers)
    left: list[str] = []
    for place in places:
        if _not_a_number_said(place, around):
            continue
        if unaccounted[place.tidied] > 0:
            unaccounted[place.tidied] -= 1
        else:
            left.append(place.written)
    return tuple(left)


@dataclass(frozen=True)
class _Around:
    """这个类是判断一个「一」要对照的东西。

    有原话，和各行片段所在的位置，和每个数在哪里开头。
    还有数量也读出来了的那些行的成交价。
    """

    text: str
    held: tuple[tuple[int, int], ...]
    prices: tuple[PricePlace, ...]
    number_starts: frozenset[int]


def _not_a_number_said(place: NumberPlace, around: _Around) -> bool:
    """这个函数查 place 是不是「一共」的「一」，或是紧挨已读出成交价的「一个」的「一」。

    为什么：2026-11-28 产品负责人定，「一」只有两种才从没用上的数里去掉。
    一种是完全不是数的（「一共」），一种是紧挨成交价的「一个」。
    宁可多提醒一次，也不让说过的数丢了。
    代价：「一股是69.75美金」「落在一股81.13美金」里的「一」会留在提醒里。
    因为它和成交价之间或前面隔着别的词，这些词不去列清单。
    """
    if place.written != _ONE or place.tidied != _ONE:
        return False
    if any(start <= place.start < end for start, end in around.held):
        return False
    if around.text[place.end : place.end + 1] == ALTOGETHER:
        return True
    return any(_beside(place.start, around, price) for price in around.prices)


def _beside(start: int, around: _Around, price: PricePlace) -> bool:
    """这个函数查从 start 开头的「一个」，和 price 一起读是不是正好是这个成交价。
    还要查它是不是贴在小句的边上。

    举例：「买了0.1个BTC，一个65000，」里成交价 65000 前面的「一个」算。
    举例：「再买一个65000」里的不算，因为前面隔着「买」。
    """
    end = _per_one_end(start, around, price.counters)
    if end is None:
        return False
    text = around.text
    stretch = text[min(start, price.start) : max(end, price.end)].strip()
    reading = read_amount(stretch, price.units, price.counters, price=True).reading
    if not (isinstance(reading, Recognised) and reading.value == price.value):
        return False
    if start < price.start:
        before = len(text[:start].rstrip()) - 1
        return before < 0 or ends_clause(text, before)
    after = len(text) - len(text[end:].lstrip())
    return after == len(text) or ends_clause(text, after)


def _per_one_end(start: int, around: _Around, counters: tuple[str, ...]) -> int | None:
    """这个函数找从 start 开头的「一个」最短在哪里结束；没有就返回 None。

    「一个」是「一」、空格、再加一个量词，量词里没有空格也没有数。
    所以往后试的时候，遇到空格、小句符号或下一个数的开头就停。
    """
    text = around.text
    word = len(text) - len(text[start + 1 :].lstrip())
    for end in range(word + 1, len(text) + 1):
        last = end - 1
        if text[last].isspace() or ends_clause(text, last) or last in around.number_starts:
            return None
        if is_per_one(text[start:end], counters):
            return end
    return None
