"""这个文件测读截图用的提示词 `read-1`：它说的话里，没有测试句子，也没有测试句子的一小段。
测试句子是用来量模型读没见过的话读得多好。
提示词里要是有，模型就等于背了答案。读出的文字也会像原话一样去抽取，所以这里同样要查。
它存在是为了防人把测试句子抄进提示词。检查的做法和第二版提示词那份一样，借用它的零件。
最终集只报句子编号，不露句子的字。不向任何模型发东西。
"""

from __future__ import annotations

import pytest

from evals.cells import tidy_text
from evals.gold import Split
from ledger_hand.extraction.prompts.read import READ_PROMPT
from tests.extraction.test_second_prompt_holds_no_test_sentence import (
    SETS,
    SHORTEST_CLAUSE,
    SMOKE,
    found_in,
    marked,
    marked_clauses,
    pieces,
)


def read_words() -> str:
    """这个函数把 `read-1` 发给模型的全部文字拼在一起：说明和请求。"""
    return "\n".join([READ_PROMPT.instructions, READ_PROMPT.ask])


def test_the_clauses_are_as_long_as_in_the_other_checks() -> None:
    """这里算一小段的最短长度，和别的检查用的一样，都是 8 个字符。"""
    assert SHORTEST_CLAUSE == 8


@pytest.mark.parametrize("split", [Split.DEBUG, Split.WRITINGS, Split.VOICE])
def test_no_sentence_nor_any_of_its_clauses_is_in_the_reading_prompt(split: Split) -> None:
    """调试集、写作集、语音集的每一句，和每一句里够长的小段，都不在 `read-1` 里。
    三个集各查一次，比较前都先做评分用的整理。
    """
    text = tidy_text(read_words())
    found = [
        (sentence.id, piece)
        for sentence in SETS[split]
        for piece in pieces(sentence.text)
        if piece in text
    ]

    assert found == []


def test_no_final_sentence_nor_any_of_its_clauses_is_in_the_reading_prompt() -> None:
    # 只报句子编号：最终集的字不让人看到。
    """最终集的每一句和它够长的小段，也都不在 `read-1` 里。
    出问题时只报句子编号，不报句子的字。
    """
    assert found_in(SETS[Split.FINAL], read_words()) == []


def test_no_smoke_passage_nor_any_of_its_clauses_is_in_the_reading_prompt() -> None:
    """四句冒烟测试用的原话，和它们够长的小段，都不在 `read-1` 里。"""
    text = tidy_text(read_words())

    assert [piece for passage in SMOKE for piece in pieces(passage) if piece in text] == []


def test_no_voice_clause_is_in_the_reading_prompt_with_only_its_numbers_or_coins_changed() -> None:
    """语音集的小段，只改了数或币名，也不在 `read-1` 里。
    做法是把数和币名都换成同一个记号再比。
    """
    text = marked(read_words())
    found = [
        (sentence.id, piece)
        for sentence in SETS[Split.VOICE]
        for piece in marked_clauses(sentence.text)
        if piece in text
    ]

    assert found == []


def test_every_set_is_checked() -> None:
    """四个集（调试、最终、写作、语音）都有句子，冒烟测试的原话有四句。
    防的是集是空的，检查就什么也没查到，却显示通过。
    """
    assert set(SETS) == {Split.DEBUG, Split.FINAL, Split.WRITINGS, Split.VOICE}
    assert all(SETS[split] for split in SETS)
    assert len(SMOKE) == 4
