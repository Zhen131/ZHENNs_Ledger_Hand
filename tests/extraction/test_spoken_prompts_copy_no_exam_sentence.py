"""这个文件测三个口语版提示词：它们新加的话，没有抄口语考试集的句子。
每个版本在 `first-3` 上加规则和例子，照产品负责人说话的方式写。
可以学他怎么说，不许抄考试集的句子，不管是练习那一半还是隐藏那一半。
抄袭有四种：连着 12 个字相同；数换成「#」后连着 20 个字相同。
例子里的数（至少 3 位有效数字）和标准答案里的数相同；整句或其中一小段原样出现。
出问题时只说哪个例子、哪一半、哪一种、多长，不露句子的字，免得隐藏那一半被看到。
另外查这些例子自己守规矩：每格是原话的一段，数和时间读得出，原话已经整理过。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

from evals.ask_set import load_ask_set
from evals.cells import tidy_text
from evals.edit_set import load_edit_set
from evals.spoken_set import load_spoken_set
from ledger_hand.core.ledger_table import SHARE_UNITS
from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.core.spoken_text import tidy_spoken
from ledger_hand.core.timeparse import TimeRecognised, read_time
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.prompting import Example, PromptVersion, example_reply
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.spoken1 import SPOKEN_PROMPT_1
from ledger_hand.extraction.prompts.spoken2 import SPOKEN_PROMPT_2
from ledger_hand.extraction.prompts.spoken3 import SPOKEN_PROMPT_3
from ledger_hand.extraction.reply_table import Field
from tests.extraction.test_new_prompts_hold_no_test_sentence import clauses
from tests.flows.scripted_flow import NOW, ZONE

SETS = Path(__file__).resolve().parents[2] / "evals" / "sets" / "spoken"
RECORDING = ("r100", "r80", "r70")
VERSIONS: tuple[PromptVersion, ...] = (SPOKEN_PROMPT_1, SPOKEN_PROMPT_2, SPOKEN_PROMPT_3)

SAME_IN_A_ROW = 12
SAME_IN_A_ROW_NUMBERS_HIDDEN = 20
FEWEST_SIGNIFICANT_DIGITS = 3

_NUMBER_RUN = re.compile("[0-9零〇一二两三四五六七八九十百千万亿点.]+")
_DIGITS = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
# 标准答案里装着数的那几个格子。
AMOUNTS = ("quantity", "price", "total", "fee")


def _hidden_numbers(text: str) -> str:
    """这个函数把 `text` 里每一串数字和数字词都换成「#」。"""
    return _NUMBER_RUN.sub("#", text)


def _exam() -> dict[str, list[tuple[str, str]]]:
    """这个函数列出考试集每一半的每个句子。
    每句配两种写法：原话，和按它所在时区整理后的。"""
    halves: dict[str, list[tuple[str, str]]] = {"practice": [], "hidden": []}
    for half in halves:
        texts: list[tuple[str, str]] = []
        for tier in RECORDING:
            spoken = load_spoken_set(SETS / f"spoken-{tier}-{half}.json")
            texts += [(one.text, spoken.zone) for one in spoken.sentences]
        asks = load_ask_set(SETS / f"spoken-asks-{half}.json")
        texts += [(one.text, ZONE) for one in asks.sentences]
        edits = load_edit_set(SETS / f"spoken-edits-{half}.json")
        texts += [(one.text, ZONE) for one in edits.sentences]
        halves[half] = [(text, tidy_spoken(text, zone).text) for text, zone in texts]
    return halves


def _gold_numbers() -> dict[str, set[Decimal]]:
    """这个函数列出考试集每一半标准答案里的数量、成交价、成交金额和手续费。
    只留至少 3 位有效数字的。"""
    found: dict[str, set[Decimal]] = {"practice": set(), "hidden": set()}
    for half, numbers in found.items():
        for tier in RECORDING:
            spoken = load_spoken_set(SETS / f"spoken-{tier}-{half}.json")
            for sentence in spoken.sentences:
                for trade in sentence.gold.trades:
                    for name in AMOUNTS:
                        cell = trade.cells.get(name)
                        if cell is not None and cell.value is not None:
                            numbers.update(_decimals(cell.value))
    return {half: {n for n in numbers if _significant(n)} for half, numbers in found.items()}


def _decimals(text: str) -> set[Decimal]:
    """这个函数从 `text` 里找出每个能读成数的片段。"""
    numbers: set[Decimal] = set()
    for match in _DIGITS.findall(text):
        try:
            numbers.add(Decimal(match))
        except InvalidOperation:
            continue
    return numbers


def _significant(number: Decimal) -> bool:
    """这个函数回答：`number` 是不是至少有 3 位有效数字。"""
    return number != 0 and len(number.normalize().as_tuple().digits) >= FEWEST_SIGNIFICANT_DIGITS


def _longest_shared(one: str, other: str) -> int:
    """这个函数交回 `one` 和 `other` 里同时出现的最长一段连续字符的长度。"""

    def shares(length: int) -> bool:
        runs = {other[i : i + length] for i in range(len(other) - length + 1)}
        return any(one[i : i + length] in runs for i in range(len(one) - length + 1))

    low, high = 0, min(len(one), len(other))
    while low < high:
        middle = (low + high + 1) // 2
        if shares(middle):
            low = middle
        else:
            high = middle - 1
    return low


def _added(version: PromptVersion) -> list[tuple[str, str]]:
    """这个函数列出 `version` 比 `first-3` 多出来的话，每一段配一个不露内容的标签。"""
    base = FIRST_PROMPT_3.instructions
    rules = version.instructions.removeprefix(base)
    added = [("the rules", rules)] if rules else []
    for number, example in enumerate(_new_examples(version), start=1):
        added.append((f"example {number}, its passage", example.passage))
        added.append((f"example {number}, its table", example_reply(example)))
    return added


def _new_examples(version: PromptVersion) -> tuple[Example, ...]:
    """这个函数列出 `version` 的例子里，`first-3` 没有的那些。"""
    return tuple(one for one in version.examples if one not in FIRST_PROMPT_3.examples)


def _example_numbers(example: Example) -> set[Decimal]:
    """这个函数列出 `example` 各行里读得出的数量、成交价、成交金额和手续费。"""
    numbers: set[Decimal] = set()
    for row in example.rows:
        allowed = (*SHARE_UNITS, *(row[f] for f in (Field.COIN, Field.FEE_CURRENCY) if f in row))
        for field in _NUMBER_FIELDS:
            if row.get(field):
                read = read_number(row[field], allowed)
                if isinstance(read, Recognised):
                    numbers.add(read.value)
    return numbers


EXAM = _exam()


@pytest.mark.parametrize("version", VERSIONS, ids=lambda version: version.name)
def test_nothing_a_version_adds_copies_a_sentence_of_the_exam(version: PromptVersion) -> None:
    """每个版本新加的话，对考试集两半的每一句，都不构成抄袭，三个版本各查一次。
    连着 12 个字相同、数换成 # 后连着 20 个字相同、整句或其中一小段原样出现，都算抄。
    """
    copied: list[tuple[str, str, str, int]] = []
    for label, text in _added(version):
        mine = tidy_text(text)
        for half, sentences in EXAM.items():
            longest = longest_hidden = 0
            whole = False
            for said, tidied in sentences:
                for form in (tidy_text(said), tidy_text(tidied)):
                    longest = max(longest, _longest_shared(mine, form))
                    longest_hidden = max(
                        longest_hidden,
                        _longest_shared(_hidden_numbers(mine), _hidden_numbers(form)),
                    )
                pieces = [tidy_text(said), tidy_text(tidied), *clauses(said), *clauses(tidied)]
                whole = whole or any(piece and piece in mine for piece in pieces)
            if longest >= SAME_IN_A_ROW:
                copied.append((label, half, "characters in a row", longest))
            if longest_hidden >= SAME_IN_A_ROW_NUMBERS_HIDDEN:
                copied.append((label, half, "characters in a row, numbers as #", longest_hidden))
            if whole:
                copied.append((label, half, "a whole sentence or clause", 0))

    assert copied == []


@pytest.mark.parametrize("version", VERSIONS, ids=lambda version: version.name)
def test_no_number_of_an_example_is_a_number_of_the_exam(version: PromptVersion) -> None:
    """每个版本新加的例子里，至少有 3 位有效数字的数，不等于考试集标准答案里的数。
    两半都查，三个版本各查一次。
    """
    exam = _gold_numbers()
    same = [
        (f"example {number}", half, "a number of the exam", 0)
        for number, example in enumerate(_new_examples(version), start=1)
        for half, numbers in exam.items()
        if {n for n in _example_numbers(example) if _significant(n)} & numbers
    ]

    assert same == []


def test_the_twelve_and_the_twenty_are_the_numbers_written_above() -> None:
    """三个界线定在 12、20 和 3，被人改了这里就不过。
    旧注释说 12 和 20 是对练习那一半量出来的，没能重核（这是猜的，要核。）
    """
    assert (SAME_IN_A_ROW, SAME_IN_A_ROW_NUMBERS_HIDDEN, FEWEST_SIGNIFICANT_DIGITS) == (12, 20, 3)


def _examples() -> list[tuple[str, Example]]:
    """这个函数列出三个版本各自新加的每个例子，配上「版本名加序号」的名字。"""
    return [
        (f"{version.name} example {number}", example)
        for version in VERSIONS
        for number, example in enumerate(_new_examples(version), start=1)
    ]


@pytest.mark.parametrize(("name", "example"), _examples(), ids=[n for n, _ in _examples()])
def test_every_example_is_already_tidied(name: str, example: Example) -> None:
    """每个新加的例子，它的原话已经是整理过的样子，再整理一遍不变。"""
    assert tidy_spoken(example.passage, ZONE).text == example.passage, name


@pytest.mark.parametrize(("name", "example"), _examples(), ids=[n for n, _ in _examples()])
def test_every_example_is_copied_from_its_passage_and_read_by_the_core(
    name: str, example: Example
) -> None:
    """每个新加的例子，每个格子都是原话的一段。
    数量、成交价、成交金额、手续费读得出数，时间也读得出。
    """
    passage = Passage(example.passage)
    for row in example.rows:
        for field, text in row.items():
            if field is Field.SIDE or not text:
                continue
            found = passage.find(text)
            assert isinstance(found, Piece) and found.text == text, (name, field, text)
        allowed = (*SHARE_UNITS, *(row[f] for f in (Field.COIN, Field.FEE_CURRENCY) if f in row))
        for field in _NUMBER_FIELDS:
            if row.get(field):
                assert isinstance(read_number(row[field], allowed), Recognised), (name, field)
        if row.get(Field.TIME):
            assert isinstance(read_time(row[Field.TIME], NOW, ZONE), TimeRecognised), name


def test_each_version_keeps_every_word_and_example_of_the_third_version() -> None:
    """三个口语版都留着 `first-3` 的全部说明和例子，重问的话也和它一样。
    新加的话只加在后面。
    """
    for version in VERSIONS:
        assert version.instructions.startswith(FIRST_PROMPT_3.instructions)
        assert version.examples[: len(FIRST_PROMPT_3.examples)] == FIRST_PROMPT_3.examples
        assert version.ask_again == FIRST_PROMPT_3.ask_again
