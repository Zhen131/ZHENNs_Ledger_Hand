"""这个文件测十份口语考题集：能读出来，每一句的标准答案都成立。

十个文件放在单独的文件夹 `evals/sets/spoken/` 里。
有的句子要等账本的现金余额（`wait_for`），程序本来就该在模型之前截住它（`cash_question.caught`）。
`evals/sets/` 里那道「没有句子被截住」的检查会把这类句子当成错，所以这里单独做同样的检查。
这里把这类句子除外：十个文件里别的句子，一句也不该被截住。
检查只用句子编号点名，不写原话和数字，因为有一半句子是锁起来的。
出错时只显示找到的编号。不调用模型。
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from evals.ask_set import load_ask_set
from evals.edit_set import load_edit_set
from evals.exam_book import EXAM_TRADES, exam_ledger
from evals.spoken_set import CANNOT_RECORD, gold_problems, load_spoken_set
from ledger_hand.core.validation import amounts_agree
from ledger_hand.flows.cash_question import caught

SETS = Path(__file__).resolve().parents[2] / "evals" / "sets" / "spoken"
TIERS = ("r100", "r80", "r70")
HALVES = ("practice", "hidden")
# 每个文件里有几句，和原始材料里的句数一致。
SIZES = {
    "spoken-r100-practice.json": 15,
    "spoken-r100-hidden.json": 15,
    "spoken-r80-practice.json": 13,
    "spoken-r80-hidden.json": 12,
    "spoken-r70-practice.json": 13,
    "spoken-r70-hidden.json": 12,
    "spoken-asks-practice.json": 6,
    "spoken-asks-hidden.json": 6,
    "spoken-edits-practice.json": 4,
    "spoken-edits-hidden.json": 4,
}


def _entries(name: str) -> list[dict[str, object]]:
    data = json.loads((SETS / name).read_text(encoding="utf-8"))
    if "groups" in data:
        return [entry for group in data["groups"] for entry in group]
    return list(data["sentences"])


def _number(identifier: str) -> int:
    return int(identifier.rsplit("-", 1)[1])


def test_there_are_ten_files_of_the_sizes_the_material_has() -> None:
    """文件夹里恰好有十个口语考题文件，每个文件的句数和 `SIZES` 里写的一样。"""
    assert sorted(path.name for path in SETS.glob("spoken-*.json")) == sorted(SIZES)
    sizes = {name: len(_entries(name)) for name in SIZES}
    assert sizes == SIZES


@pytest.mark.parametrize("name", sorted(SIZES))
def test_each_file_says_its_half_and_the_exam_book(name: str) -> None:
    """每个文件里写的是练习那一半还是锁起来那一半，要和文件名一致；用的账本都是 `exam`。"""
    data = json.loads((SETS / name).read_text(encoding="utf-8"))
    half = "hidden" if "hidden" in name else "practice"
    assert (data["half"], data["book"]) == (half, "exam")


@pytest.mark.parametrize("name", sorted(SIZES))
def test_odd_identifiers_are_practice_and_even_ones_hidden(name: str) -> None:
    """句子编号末尾的数字是奇数的在练习文件里，是偶数的在锁起来的文件里。"""
    practice = "practice" in name
    off = [str(e["id"]) for e in _entries(name) if (_number(str(e["id"])) % 2 == 1) != practice]
    assert off == []


def test_no_sentence_is_in_both_halves_or_twice() -> None:
    """十个文件里，同一句原话不会出现两次，练习和锁起来两半之间也不重复。"""
    seen: dict[str, str] = {}
    twice: list[str] = []
    for name in SIZES:
        for entry in _entries(name):
            text, identifier = str(entry["text"]), str(entry["id"])
            if text in seen:
                twice.append(identifier)
            seen[text] = identifier
    assert twice == []


@pytest.mark.parametrize("tier", TIERS)
@pytest.mark.parametrize("half", HALVES)
def test_every_gold_answer_holds_against_what_was_said(tier: str, half: str) -> None:
    """三档（`r100`、`r80`、`r70`）各两半共六个文件，档位和半边读对，标准答案对着原话查不出问题。"""
    spoken = load_spoken_set(SETS / f"spoken-{tier}-{half}.json")
    assert (spoken.tier, spoken.half) == (tier, half)
    assert gold_problems(spoken) == []


@pytest.mark.parametrize("tier", TIERS)
@pytest.mark.parametrize("half", HALVES)
def test_a_sentence_not_enabled_has_only_cannot_be_recorded(tier: str, half: str) -> None:
    """没启用的句子，标准答案只能是「记不了」：没有买卖，而且写明在等什么（`wait_for`）。"""
    spoken = load_spoken_set(SETS / f"spoken-{tier}-{half}.json")
    off = [
        sentence.id
        for sentence in spoken.sentences
        if not sentence.enabled
        and (sentence.gold.expect != CANNOT_RECORD or sentence.gold.trades or not sentence.wait_for)
    ]
    assert off == []


@pytest.mark.parametrize("half", HALVES)
def test_the_question_and_change_sets_read(half: str) -> None:
    """问账本和改账本两种口语考题集，练习和锁起来两半都能读出来，账本都是 `exam`。"""
    asks = load_ask_set(SETS / f"spoken-asks-{half}.json")
    edits = load_edit_set(SETS / f"spoken-edits-{half}.json")
    assert (asks.book, asks.half, edits.book, edits.half) == ("exam", half, "exam", half)


@pytest.mark.parametrize("half", HALVES)
def test_every_change_names_a_trade_of_the_exam_book_and_amounts_that_agree(half: str) -> None:
    """改账本的每一句，点名的买卖都在考试账本里。

    写了数量、成交价、合计的，三个数要对得上。
    """
    book = dict(EXAM_TRADES)
    off: list[str] = []
    for sentence in load_edit_set(SETS / f"spoken-edits-{half}.json").sentences:
        gold = sentence.gold
        if gold.trade is not None and gold.trade not in book:
            off.append(sentence.id)
        if gold.amounts is not None:
            quantity, price, total = (Decimal(amount) for amount in gold.amounts)
            if not amounts_agree(quantity, price, total):
                off.append(sentence.id)
    assert off == []


def test_no_sentence_of_the_exam_is_caught_as_a_question_about_cash_unless_marked_so() -> None:
    """除了标明在等现金余额的句子，十个文件里没有一句被程序当成「问现金余额」截住。"""
    caught_ones: list[str] = []
    for name in SIZES:
        for entry in _entries(name):
            if entry.get("wait_for") == "cash_balance":
                continue
            if caught(str(entry["text"]), exam_ledger()) is not None:
                caught_ones.append(str(entry["id"]))
    assert caught_ones == []
