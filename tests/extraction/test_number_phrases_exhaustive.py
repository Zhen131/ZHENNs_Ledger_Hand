"""这个文件把「查找放行的每个数片段」对着核心的读数，在很多短文本上整个查一遍。
查找承诺：它放行一个片段，周围就没有更长的一段，被读成值不同的数。
文本用一组字符拼出：阿拉伯数字（含全角）、中文数字和位、点、逗号、量词。
还有别的字（张、笔、天）、k 和 w、三种空隙。
长度不超过 3 个字符的文本每一种都试，更长的用固定种子抽 4,000 个。更大的范围由人手工跑。
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Iterable, Iterator
from functools import cache

from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.extraction.passage import Passage, Piece

CHARACTERS = (
    "1509"
    "\N{FULLWIDTH DIGIT ONE}\N{FULLWIDTH DIGIT ZERO}"
    "零〇两一二十"
    "百千万亿"
    "萬仟拾"
    "点.,"
    "个個枚颗顆"
    "张笔天"
    "kw"
    " \t\N{IDEOGRAPHIC SPACE}"
)
SHORTEST_DRAWN, LONGEST_DRAWN, DRAWN = 4, 9, 4_000


@cache
def reading(text: str) -> object:
    """这个函数读一段文字的数，并记住结果。"""
    return read_number(text)


def every_text(longest: int) -> Iterator[str]:
    """这个函数按字符表，列出长度 1 到 `longest` 的每一种组合。"""
    for length in range(1, longest + 1):
        for characters in itertools.product(CHARACTERS, repeat=length):
            yield "".join(characters)


def drawn_texts(seed: int) -> Iterator[str]:
    """这个函数用固定种子抽 4,000 个长度 4 到 9 的文本。"""
    draw = random.Random(seed)
    for _ in range(DRAWN):
        yield "".join(draw.choices(CHARACTERS, k=draw.randint(SHORTEST_DRAWN, LONGEST_DRAWN)))


def broken_promises(texts: Iterable[str]) -> list[tuple[str, str, str]]:
    """这个函数列出违背承诺的情况：放行的片段被周围更长的一段读成值不同的数。"""
    broken: list[tuple[str, str, str]] = []
    for text in texts:
        passage = Passage(text)
        phrases = {text[i:j] for i in range(len(text)) for j in range(i + 1, len(text) + 1)}
        for phrase in phrases:
            found = passage.find_number(phrase)
            if not isinstance(found, Piece):
                continue
            own = reading(found.text)
            if not isinstance(own, Recognised):
                continue
            for start in range(found.start + 1):
                for end in range(found.end, len(text) + 1):
                    wider = reading(text[start:end])
                    if isinstance(wider, Recognised) and wider.value != own.value:
                        broken.append((text, phrase, text[start:end]))
    return broken


def test_no_number_phrase_let_through_in_a_short_text_is_part_of_a_longer_number() -> None:
    """长度不超过 3 个字符的文本，每一种都试。
    放行的每个数片段，都不是更长的、值不同的数的一部分。
    """
    assert broken_promises(every_text(3)) == []


def test_no_number_phrase_let_through_in_a_longer_text_is_part_of_a_longer_number() -> None:
    """用种子 67 抽的 4,000 个长度 4 到 9 的文本，也一样没有违背承诺。"""
    assert broken_promises(drawn_texts(seed=67)) == []
