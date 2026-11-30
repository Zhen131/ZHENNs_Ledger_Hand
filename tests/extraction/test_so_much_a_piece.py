"""这个文件测「紧跟数字的『一』什么时候单独切出去」。
办法是用一小组字符拼出最长 5 个字符的短文字，一段一段全试。
连着写的数字和中文数字，找片段时算一个数，只有一种写法例外。
例外是：阿拉伯数字后面是「一」，再接量词（个、個、枚、颗、顆）、「股」或「共」。
例如「3000一个」「70一股」「65000一共」，这时「一」前面的数可以单独抄。
第一条测试查：只在这种写法的地方切，别处不切。
第二条查：多放行的片段，周围没有更长的一段能读成一个数。原来放行的，现在不拒。
以后读数那段若把更长的一段读成一个数，第二条就会不过，`passage_numbers` 的切法要跟着改。
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from functools import cache

import pytest

from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.extraction import passage as passage_module
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.passage_numbers import number_runs, number_spans

# 用到的字符：阿拉伯数字 1、5、0，中文数字零（两种写法）、两、一、五。
# 还有位、两种写法的点、逗号。
# 再加「一」后面能接的词：两个量词、股票的「股」、「一共」的「共」。
# 这里自己写出来，不从程序里取，这样查的是程序的清单，不是抄它。
ARABIC = "150"
CHINESE = "零〇两一五"
PLACES = "十百千万亿"
POINTS = "点.,"
WORDS_A_ONE_BEGINS = "个枚股共"
ALPHABET = ARABIC + CHINESE + PLACES + POINTS + WORDS_A_ONE_BEGINS
LONGEST = 5
A_ONE_THAT_BEGINS_A_WORD = re.compile(rf"\d一[{WORDS_A_ONE_BEGINS}]")


@cache
def read_as_one_number(text: str) -> bool:
    """这个函数回答：`text` 整段能不能读成一个数。"""
    return isinstance(read_number(text), Recognised)


def every_text(longest: int) -> Iterator[str]:
    """这个函数依次给出每一段由字符表里的字拼成的、长度从 1 到 `longest` 的文字。"""
    for length in range(1, longest + 1):
        for characters in itertools.product(ALPHABET, repeat=length):
            yield "".join(characters)


def texts_with_a_one_that_begins_a_word(longest: int) -> Iterator[str]:
    """这个函数依次给出至少含「数字、一、个枚股共之一」的文字，长度不超过 `longest`。"""
    seen: set[str] = set()
    for length in range(3, longest + 1):
        for place in range(length - 2):
            for digit, word in itertools.product(ARABIC, WORDS_A_ONE_BEGINS):
                for rest in itertools.product(ALPHABET, repeat=length - 3):
                    text = "".join(rest[:place]) + digit + "一" + word + "".join(rest[place:])
                    if text not in seen:
                        seen.add(text)
                        yield text


def inside(spans: list[tuple[int, int]], length: int) -> list[bool]:
    """这个函数标出每个两字之间的缝，是不是落在 `spans` 某一段的里面。"""
    marks = [False] * (length + 1)
    for start, end in spans:
        for place in range(start + 1, end):
            marks[place] = True
    return marks


def test_runs_are_cut_exactly_where_a_digit_one_and_a_word_it_begins_stand() -> None:
    """每一段短文字（长度到 5）里，只有含「数字、一、个枚股共之一」的才切开，别的不切。
    查的是切开前后的两种数，在这样的文字上不同，在别的文字上相同。
    """
    wrong = [
        text
        for text in every_text(LONGEST)
        if (number_runs(text) != number_spans(text)) != bool(A_ONE_THAT_BEGINS_A_WORD.search(text))
    ]

    assert wrong == []


def test_what_the_cut_lets_through_is_never_part_of_a_longer_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """切开后多放行的片段，周围没有更长的一段能读成一个数。
    查的范围是用那组字符拼成的、含「数字、一、个枚股共之一」的短文字。
    原来放行的片段，现在也没被拒。还要有放行的情况，免得查了个空。
    """
    let_through = 0
    refused_now: list[tuple[str, str]] = []
    longer_numbers: list[tuple[str, str, str]] = []
    for text in texts_with_a_one_that_begins_a_word(LONGEST):
        with monkeypatch.context() as patch:
            # 只用整串数找片段的旧办法。
            patch.setattr(passage_module, "number_spans", number_runs)
            before = Passage(text)
        now = Passage(text)
        no_start = inside(number_runs(text), len(text))
        no_end = inside(number_spans(text), len(text))
        for phrase in {text[i:j] for i in range(len(text)) for j in range(i + 1, len(text) + 1)}:
            was, found = before.find(phrase), now.find(phrase)
            if isinstance(was, Piece) and not isinstance(found, Piece):
                refused_now.append((text, phrase))
            if isinstance(was, Piece) or not isinstance(found, Piece):
                continue
            let_through += 1
            places = [
                (start, start + len(phrase))
                for start in range(len(text) - len(phrase) + 1)
                if text.startswith(phrase, start)
                and not (no_start[start] or no_end[start + len(phrase)])
            ]
            assert places, (text, phrase)
            for start, end in places:
                for wider_start in range(start + 1):
                    for wider_end in range(end, len(text) + 1):
                        wider = text[wider_start:wider_end]
                        if (wider_start, wider_end) != (start, end) and read_as_one_number(wider):
                            longer_numbers.append((text, phrase, wider))

    assert let_through > 0
    assert refused_now == []
    assert longer_numbers == []
