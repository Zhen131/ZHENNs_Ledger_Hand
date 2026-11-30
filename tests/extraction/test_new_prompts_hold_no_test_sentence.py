"""这个文件测三份提示词（`screen-1`、`answer-1`、`bookkeeper-1`）里，没有测试用的句子。
50 条测试句子用来量模型读没见过的话读得怎么样。
提示词里若含了其中一句或小句，就等于教了答案。
这里查整句，也查每个不短于 8 个字符的小句。比较前先按评分用的办法整理。
这个文件不向任何模型发东西。
"""

from __future__ import annotations

import re

import pytest

from evals.cells import tidy_text
from evals.gold import DEBUG_SET, FINAL_SET, Split, load_set
from ledger_hand.asking.prompts.bookkeeper import BOOKKEEPER_PROMPT
from ledger_hand.extraction.prompts.answer import ANSWER_PROMPT
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT

SENTENCES = load_set(DEBUG_SET, Split.DEBUG) + load_set(FINAL_SET, Split.FINAL)
# 比 8 个字符短的片段（「0.5 ETH」「昨天」）是日常用语，不算哪句自己的。
SHORTEST_CLAUSE = 8
_CLAUSE_ENDS = re.compile(r"[，,；;。.!！?？:：]")

PROMPTS = {
    SCREEN_PROMPT.name: SCREEN_PROMPT.instructions + SCREEN_PROMPT.ask_again,
    ANSWER_PROMPT.name: "\n".join(
        [ANSWER_PROMPT.instructions, ANSWER_PROMPT.ask_again, *ANSWER_PROMPT.fields.values()]
    ),
    BOOKKEEPER_PROMPT.name: BOOKKEEPER_PROMPT.instructions,
}


def clauses(text: str) -> list[str]:
    """这个函数把 `text` 按标点切成小句，整理后只留不短于 8 个字符的。"""
    return [
        piece
        for piece in (tidy_text(part) for part in _CLAUSE_ENDS.split(text))
        if len(piece) >= SHORTEST_CLAUSE
    ]


def test_there_are_fifty_sentences_to_check_against() -> None:
    """调试集和最终集合在一起，一共 50 条测试句子。"""
    assert len(SENTENCES) == 50


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_no_sentence_nor_any_of_its_clauses_is_in_the_prompt(name: str) -> None:
    """三份提示词里，都不含这 50 条句子的整句，也不含其中不短于 8 个字符的小句。"""
    prompt = tidy_text(PROMPTS[name])
    found = [
        (sentence.id, piece)
        for sentence in SENTENCES
        for piece in [tidy_text(sentence.text), *clauses(sentence.text)]
        if piece in prompt
    ]

    assert found == []


def test_the_three_prompts_are_zero_shot_or_a_persona_without_examples() -> None:
    """`screen-1` 没有例子；`bookkeeper-1` 的指令以「You are a meticulous bookkeeper」开头。
    三份提示词的名字正是 `screen-1`、`answer-1`、`bookkeeper-1`。
    """
    assert SCREEN_PROMPT.examples == ()
    assert BOOKKEEPER_PROMPT.instructions.startswith("You are a meticulous bookkeeper")
    assert {SCREEN_PROMPT.name, ANSWER_PROMPT.name, BOOKKEEPER_PROMPT.name} == {
        "screen-1",
        "answer-1",
        "bookkeeper-1",
    }


def test_the_check_finds_a_clause_planted_in_a_prompt() -> None:
    """把第一句测试句子的第一个小句塞进一段话里，检查能找到它。"""
    sentence = SENTENCES[0]
    planted = tidy_text("Some instructions. " + clauses(sentence.text)[0] + " More words.")

    assert any(piece in planted for piece in clauses(sentence.text))
