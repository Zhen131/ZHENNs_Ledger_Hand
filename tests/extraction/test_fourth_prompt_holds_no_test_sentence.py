"""这个文件测第四版提示词比第一版多出来的话里，没有测试用的句子。
也没有其中的小句。
多出来的话是：从第二版拿来的两条规矩，和第四版自己的例子的原话和回复。
对照四套句子（调试集、最终集、`writings`、`voice`）和冒烟检查用的几段话，查整句和小句。
最终集只报句子编号，不报原文。语音集的小句还要换掉数和币名再查一遍，免得改个数就漏掉。
这个文件不向任何模型发东西。
"""

from __future__ import annotations

import re

import pytest

from evals.cells import tidy_text
from evals.gold import Sentence, Split
from ledger_hand.extraction.prompting import example_reply
from ledger_hand.extraction.prompts import second
from ledger_hand.extraction.prompts.fourth_examples import ADDED_EXAMPLES
from tests.extraction.test_second_prompt_holds_no_test_sentence import (
    _CLAUSE_ENDS,
    _COIN,
    COIN_MARK,
    NUMBER_MARK,
    SETS,
    SHORTEST_CLAUSE,
    SMOKE,
    clauses,
    found_in,
    pieces,
)

# 数字写的数（含里面的点、逗号、冒号），或连着两个以上的中文数（「两千四」）。
# 单独一个中文数字（「一个」的「一」）只是个字，不算。
_FIGURES = re.compile(r"\d+(?:[.,:]\d+)*|[零一二两三四五六七八九十百千万亿]{2,}")


def added_words() -> str:
    """这个函数把第四版比第一版多说的话拼成一段：两条规矩、新例子的原话和回复。"""
    texts = [second.BUY_WORDS_RULE, second.U_TOTAL_RULE]
    texts += [example.passage for example in ADDED_EXAMPLES]
    texts += [example_reply(example) for example in ADDED_EXAMPLES]
    return "\n".join(texts)


def findings(sentences: tuple[Sentence, ...], text: str) -> list[tuple[str, str]]:
    """这个函数列出 `text` 里出现过的句子编号，和出现的那一整句或小句。"""
    tidied = tidy_text(text)
    return [(s.id, piece) for s in sentences for piece in pieces(s.text) if piece in tidied]


def figures_marked(text: str) -> str:
    """这个函数整理 `text`，并把每个数（数字或连着的中文数）和每个币名都换成一个记号。"""
    return _COIN.sub(COIN_MARK, _FIGURES.sub(NUMBER_MARK, tidy_text(text)))


def figures_marked_clauses(text: str) -> list[str]:
    """这个函数把换过记号的 `text` 切成小句，只留不短于 8 个字符的。"""
    return [
        piece
        for piece in (tidy_text(part) for part in _CLAUSE_ENDS.split(figures_marked(text)))
        if len(piece) >= SHORTEST_CLAUSE
    ]


def marked_findings(sentences: tuple[Sentence, ...], text: str) -> list[tuple[str, str]]:
    """这个函数列出换过记号后，`text` 里出现过的句子编号和小句。"""
    marked = figures_marked(text)
    return [
        (s.id, piece)
        for s in sentences
        for piece in figures_marked_clauses(s.text)
        if piece in marked
    ]


@pytest.mark.parametrize("split", [Split.DEBUG, Split.WRITINGS, Split.VOICE])
def test_no_sentence_nor_any_of_its_clauses_is_in_the_added_words(split: Split) -> None:
    """调试集、`writings`、`voice` 三套里，每个整句和小句，都不在第四版多出来的话里。"""
    assert findings(SETS[split], added_words()) == []


def test_no_final_sentence_nor_any_of_its_clauses_is_in_the_added_words() -> None:
    # 最终集的原文不外露，出了问题只报句子编号。
    """最终集的每个整句和小句，也都不在多出来的话里。出了问题只报句子编号。"""
    assert found_in(SETS[Split.FINAL], added_words()) == []


def test_no_smoke_passage_nor_any_of_its_clauses_is_in_the_added_words() -> None:
    """冒烟检查用的 4 段话，整段和小句都不在多出来的话里。"""
    text = tidy_text(added_words())

    assert [piece for passage in SMOKE for piece in pieces(passage) if piece in text] == []


def test_no_voice_clause_is_in_the_added_words_with_only_its_numbers_or_coins_changed() -> None:
    """语音集的小句，数和币名都换成记号后，也不在多出来的话里。只改了数或币的抄法也查得出。"""
    assert marked_findings(SETS[Split.VOICE], added_words()) == []


def test_the_check_finds_a_sentence_or_a_clause_planted_in_the_added_words() -> None:
    """把调试集第一句的小句塞进一段话，检查找得到；整句塞进去也找得到。
    一段不含它的话（`Some words.`）找不到。
    """
    sentence = SETS[Split.DEBUG][0]
    clause = clauses(sentence.text)[0]

    assert findings((sentence,), "Some words. " + clause + " More words.") == [
        (sentence.id, clause)
    ]
    assert (sentence.id, tidy_text(sentence.text)) in findings((sentence,), sentence.text)
    assert findings((sentence,), "Some words.") == []


def test_the_marked_check_finds_a_clause_planted_with_other_numbers_and_another_coin() -> None:
    """小句「今天在OKX用30USDT补了一点ADA的仓位」换成 45.5USDT 和 SOL 后，换过记号的样子相同。
    所以换了数和币的抄法仍找得到。语音集第一句里的 ADA 换成 SOL，检查也找得到。
    """
    sentence = SETS[Split.VOICE][0]
    clause = "今天在OKX用30USDT补了一点ADA的仓位"
    changed = "今天在OKX用45.5USDT补了一点SOL的仓位"

    assert figures_marked(clause) == figures_marked(changed)
    assert figures_marked_clauses(clause)[0] in figures_marked(
        "前面的话，" + changed + "，后面的话"
    )
    planted = sentence.text.replace("ADA", "SOL")
    assert marked_findings((sentence,), planted)


def test_the_marked_check_puts_chinese_numbers_as_one_mark_but_not_a_single_one() -> None:
    """连着两个以上的中文数（「两千四」「六万三千五」）和写成 2,450 的数，换成同一个记号。
    单独一个中文数字（「一个」的「一」）不换；`0.314一个` 换成 `#一个`；`Unit price` 不变。
    """
    assert figures_marked("价格两千四先拿着") == figures_marked("价格六万三千五先拿着")
    assert figures_marked("价格两千四先拿着") == figures_marked("价格2,450先拿着")
    assert figures_marked("0.314一个") == f"{NUMBER_MARK}一个"
    assert figures_marked("Unit price") == "Unit price"
