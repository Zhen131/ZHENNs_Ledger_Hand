"""这个文件测「资产名字」那套考题：考题本身写得对不对，和每一句怎么判分。

考题是一句句「买某个股票或币」的话，分「账本里有」和「账本里没有」两组。
它存在是为了防止考题的分组、分半写歪，或判分把对错判反。
这里不碰任何模型。
"""

from __future__ import annotations

from collections import Counter

import pytest

from evals.name_set import Group, Half, NameSentence, Verdict, judge, load_name_set
from ledger_hand.ledger.demo_book import DEMO_ASSETS

NAMES = load_name_set()


def test_each_group_has_enough_sentences_split_into_two_halves_by_number() -> None:
    """「账本里有」那组至少 15 句，「没有」那组至少 20 句，编号奇数归练习、偶数归锁起来。"""
    groups = Counter(sentence.group for sentence in NAMES.sentences)

    assert groups[Group.ON_LIST] >= 15
    assert groups[Group.OFF_LIST] >= 20
    for sentence in NAMES.sentences:
        number = int(sentence.id[1:])
        assert sentence.half is (Half.PRACTICE if number % 2 else Half.LOCKED)


def test_names_alike_and_names_with_more_words_fall_into_both_halves() -> None:
    """名字相近（`similar_name`）、名字加了限定词（`qualified`）这两类句子。

    每一类在练习和锁起来两半里的句数相等，而且都大于 0。
    """
    for kind in ("similar_name", "qualified"):
        halves = Counter(sentence.half for sentence in NAMES.sentences if sentence.kind == kind)
        assert halves[Half.PRACTICE] == halves[Half.LOCKED] > 0


def test_every_gold_code_is_an_asset_of_the_demo_book_and_its_words_are_in_the_sentence() -> None:
    """有标准答案的句子，答案都是演示账本里的资产代码；每句里写的称呼都出现在原话里。"""
    codes = {asset.code for asset in DEMO_ASSETS}

    for sentence in NAMES.sentences:
        assert sentence.words in sentence.text
        if sentence.gold is not None:
            assert sentence.gold in codes


def one(group: Group, gold: str | None) -> NameSentence:
    return NameSentence("T1", group, "on_list", Half.PRACTICE, "text", "words", gold)


@pytest.mark.parametrize(
    ("found", "verdict"),
    [
        ({"MSFT"}, Verdict.RIGHT),
        (set(), Verdict.NOT_MATCHED),
        ({"AAPL"}, Verdict.WRONG),
        ({"MSFT", "INTC"}, Verdict.WRONG),
    ],
)
def test_on_the_list(found: set[str], verdict: Verdict) -> None:
    """标准答案是 MSFT：只找到 MSFT 判对，什么也没找到判没匹配上。

    找到别的 AAPL 判错；MSFT 加上多找的 INTC 也判错。
    """
    assert judge(one(Group.ON_LIST, "MSFT"), found) is verdict


@pytest.mark.parametrize(("found", "verdict"), [(set(), Verdict.RIGHT), ({"KO"}, Verdict.WRONG)])
def test_off_the_list(found: set[str], verdict: Verdict) -> None:
    """账本里没有这个资产时：什么也没找到判对，找到了 KO 判错。"""
    assert judge(one(Group.OFF_LIST, None), found) is verdict
