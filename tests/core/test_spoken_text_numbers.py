"""这个文件测 `tidy_spoken` 规整数量：汉字说的数改成阿拉伯数字，数值一点不变。
它用固定种子随机抽 2000 个数：一半是 1 到 999999999 的整数，一半是整数部分 0 到 99999、
小数 1 到 8 位的小数。
每个数用本文件自己的写法说成汉字，放进句子里。
它存在是为了防数值被规整改错，每次抽到的数相同，出错能重跑。
没被改的数只许有两种原因。一是小数点后正好三位，读数程序对它给了提醒。
二是汉字说法最后一个字是「一」。
被改的句子至少要占七成。
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_limits import MAX_DECIMAL_PLACES
from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.core.spoken_text import ChangeKind, Tidied, tidy_spoken

ZONE = "Europe/Budapest"
SEED = 20261125
COUNT = 2000
WORDS = "零一二三四五六七八九"
SECTION_NAMES = ("", "万", "亿")


def _section(value: int, *, first: bool) -> str:
    """这个函数把不超过四位的一段数说成汉字；整个数最开头的「一十」说成「十」。"""
    digits = f"{value:04d}"
    said = ""
    zero = False
    for digit, place in zip(digits, ("千", "百", "十", ""), strict=True):
        if digit == "0":
            zero = bool(said)
            continue
        if zero:
            said += "零"
            zero = False
        said += WORDS[int(digit)] + place
    if first and said.startswith("一十"):
        said = said[1:]
    return said


def whole_in_words(value: int) -> str:
    """这个函数把整数 `value` 说成标准的汉字：四位一段，中间跳过的位置补「零」。"""
    if value == 0:
        return "零"
    sections = []
    while value:
        sections.append(value % 10000)
        value //= 10000
    said = ""
    for position in range(len(sections) - 1, -1, -1):
        section = sections[position]
        if section == 0:
            continue
        higher = position < len(sections) - 1
        skipped = higher and (section < 1000 or sections[position + 1] == 0)
        if said and skipped:
            said += "零"
        said += _section(section, first=not said) + SECTION_NAMES[position]
    return said


def _digits_in_words(digits: str) -> str:
    """这个函数把一串阿拉伯数字，逐个换成汉字数字。"""
    return "".join(WORDS[int(digit)] for digit in digits)


def _drawn() -> list[tuple[Decimal, str, str | None]]:
    """这个函数抽出 2000 个数，返回每个数的值、汉字说法，小数还带小数点后的那几位数字。"""
    draw = random.Random(SEED)
    numbers: list[tuple[Decimal, str, str | None]] = []
    for _ in range(COUNT // 2):
        value = draw.randint(1, 999_999_999)
        numbers.append((Decimal(value), whole_in_words(value), None))
    for _ in range(COUNT // 2):
        whole = draw.randint(0, 99_999)
        places = draw.randint(1, 8)
        fraction = "".join(str(draw.randint(0, 9)) for _ in range(places))
        said = f"{whole_in_words(whole)}点{_digits_in_words(fraction)}"
        numbers.append((Decimal(f"{whole}.{fraction}"), said, fraction))
    return numbers


NUMBERS = _drawn()


def _sentences() -> list[tuple[str, str, Decimal, str, str]]:
    """这个函数把每个数放进句子里，返回句子前半、数的说法、值、句子后半和种类。
    种类 `words` 是整个数都用汉字说；`mixed` 是整数部分用数字、小数部分用汉字。
    """
    made = []
    for value, words, fraction in NUMBERS:
        made.append(("买了", words, value, "个BTC", "words"))
        made.append(("均价是", words, value, "USDT", "words"))
        if fraction is not None:
            whole = str(value).split(".")[0]
            made.append(("花了", f"{whole}.{_digits_in_words(fraction)}", value, "U", "mixed"))
    return made


SENTENCES = _sentences()


def _left_for_a_reason(said: str, value: Decimal, kind: str) -> bool:
    """这个函数回答：一个没被改的数，是不是出于允许的两种原因之一。"""
    digits = format(value, "f")
    three_places = "." in digits and len(digits.split(".")[1]) == 3
    if three_places:
        reading = read_number(digits)
        if isinstance(reading, Recognised) and reading.cautions:
            return True
    return said.endswith("一")


def _applied(tidied: Tidied) -> str:
    """这个函数把每一处改动放回原话，拼出改完的话。"""
    text, position = "", 0
    for change in tidied.changes:
        assert change.start >= position
        text += tidied.said[position : change.start] + change.written
        position = change.end
    return text + tidied.said[position:]


def test_the_writer_of_this_test_writes_every_number_so_it_reads_back() -> None:
    """本文件自己写的汉字说法，读数程序都能读回原来的值，一个也不许读岔。"""
    unread = [
        words
        for value, words, _fraction in NUMBERS
        if not (isinstance(reading := read_number(words), Recognised) and reading.value == value)
    ]
    assert unread == []


def test_no_number_drawn_has_more_places_than_the_ledger_holds() -> None:
    """抽出的数，小数位数都不超过账本能记的最多位数。"""
    assert all(-value.as_tuple().exponent <= MAX_DECIMAL_PLACES for value, _w, _f in NUMBERS)  # type: ignore[operator]


@pytest.mark.parametrize("chunk", range(10))
def test_tidying_never_changes_a_number(chunk: int) -> None:
    """把句子分成 10 组，每组都测：规整后数值不变，规整两次结果相同。
    没改的句子只许出于文件头说的两种原因；改了的只改数这一处，种类也对得上。
    """
    for prefix, said, value, suffix, kind in SENTENCES[chunk::10]:
        sentence = f"{prefix}{said}{suffix}"
        tidied = tidy_spoken(sentence, ZONE)
        assert _applied(tidied) == tidied.text
        assert tidy_spoken(tidied.text, ZONE).text == tidied.text
        if not tidied.changed:
            assert _left_for_a_reason(said, value, kind), sentence
            continue
        (change,) = tidied.changes
        written = read_number(change.written)
        assert isinstance(written, Recognised) and written.value == value, sentence
        assert not written.cautions
        if kind == "words":
            assert change.kind is ChangeKind.NUMBER
            before = read_number(change.said)
            assert isinstance(before, Recognised) and before.value == value, sentence
        else:
            assert change.kind is ChangeKind.MIXED_DECIMAL
            whole, fraction = said.split(".")
            assert change.written == whole + "." + "".join(
                str(WORDS.index(word)) for word in fraction
            )
        number = tidied.text[len(prefix) : len(tidied.text) - len(suffix)]
        reading = read_number(number)
        assert isinstance(reading, Recognised) and reading.value == value, sentence


def test_at_least_seven_in_ten_sentences_are_tidied() -> None:
    """所有句子里，被规整改过的至少占七成。"""
    tidied = sum(
        tidy_spoken(f"{prefix}{said}{suffix}", ZONE).changed
        for prefix, said, _value, suffix, _kind in SENTENCES
    )
    assert tidied / len(SENTENCES) >= 0.7, (tidied, len(SENTENCES))
