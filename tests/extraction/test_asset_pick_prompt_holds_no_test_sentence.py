"""这个文件测「从账本清单里挑资产」的三份提示词里，没有测试用的句子和名字。
名字集用来量模型对没见过的名字挑得准不准。
提示词里若含了其中一条，就等于把答案教给模型。
这里查名字集的每个资产名和每一句。
也查调试集和最终集的每一句，及其中不短于 8 个字符的小句。
比较前，先按评分用的同一套办法整理文字。这个文件不向任何模型发东西。
"""

from __future__ import annotations

import json

import pytest

from evals.cells import tidy_text
from evals.name_set import load_name_set
from ledger_hand.extraction.prompts.asset_pick import ASSET_PICK_PROMPT, AssetPickPrompt
from ledger_hand.extraction.prompts.asset_pick2 import ASSET_PICK_PROMPT_2
from ledger_hand.extraction.prompts.asset_pick3 import ASSET_PICK_PROMPT_3
from tests.extraction.test_new_prompts_hold_no_test_sentence import SENTENCES, clauses

PICK_PROMPTS = [ASSET_PICK_PROMPT, ASSET_PICK_PROMPT_2, ASSET_PICK_PROMPT_3]
NAMES = load_name_set()
# 名字集里每个资产的名字，和另外列出的几个资产的常见叫法。
NAME_WORDS = sorted(
    {sentence.words for sentence in NAMES.sentences}
    | {
        "微软",
        "英特尔",
        "可口可乐",
        "苹果",
        "英伟达",
        "百事",
        "雪碧",
        "英飞凌",
        "微博",
        "以太坊",
        "比特币",
        "微策略",
        "特斯拉",
        "谷歌",
        "茅台",
        "亚马逊",
        "腾讯",
        "阿里巴巴",
        "狗狗币",
        "柚子币",
        "波卡",
        "Microsoft",
        "Intel",
        "Coca",
        "Apple",
        "NVIDIA",
        "Pepsi",
    }
)


def text_of(prompt: AssetPickPrompt) -> str:
    """这个函数把一份挑资产提示词的指令和例子拼成一段，
    按评分的办法整理后交回。
    """
    examples = [
        json.dumps([one.words, one.said, one.code, [str(asset) for asset in one.listing]])
        for one in prompt.examples
    ]
    return tidy_text("\n".join([prompt.instructions, *examples]))


@pytest.mark.parametrize("prompt", PICK_PROMPTS, ids=lambda prompt: prompt.name)
def test_no_name_of_the_names_set_is_in_the_prompt(prompt: AssetPickPrompt) -> None:
    """三份提示词里，都不含名字集里的资产名，比如「微软」「苹果」`Microsoft`。比较不分大小写。"""
    text = text_of(prompt).casefold()

    assert [word for word in NAME_WORDS if tidy_text(word).casefold() in text] == []


@pytest.mark.parametrize("prompt", PICK_PROMPTS, ids=lambda prompt: prompt.name)
def test_no_sentence_of_the_names_set_is_in_the_prompt(prompt: AssetPickPrompt) -> None:
    """三份提示词里，都不含名字集里的任何一句整句。"""
    text = text_of(prompt)

    assert [one.id for one in NAMES.sentences if tidy_text(one.text) in text] == []


@pytest.mark.parametrize("prompt", PICK_PROMPTS, ids=lambda prompt: prompt.name)
def test_no_sentence_of_the_debug_and_final_sets_nor_any_clause_is_in_the_prompt(
    prompt: AssetPickPrompt,
) -> None:
    """三份提示词里，都不含调试集和最终集的整句，也不含其中不短于 8 个字符的小句。"""
    text = text_of(prompt)
    found = [
        (sentence.id, piece)
        for sentence in SENTENCES
        for piece in [tidy_text(sentence.text), *clauses(sentence.text)]
        if piece in text
    ]

    assert found == []


def test_each_prompt_has_an_example_that_answers_with_no_code() -> None:
    """三份提示词里，每份都至少有一个例子的答案代码是空串。
    空串表示清单里没有用户说的那个资产。
    """
    for prompt in PICK_PROMPTS:
        assert any(example.code == "" for example in prompt.examples)
