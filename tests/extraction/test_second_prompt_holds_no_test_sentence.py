"""这个文件测第二版提示词多出来的话里，没有测试句子，也没有测试句子的一小段。
多出来的话有两条规则，和第二版自己的例子（原话和回复）。
测试句子是用来量模型读没见过的话读得多好。
提示词里要是有，模型就等于背了答案。
这里拿调试集、最终集、写作集、语音集的每一句，再加四句冒烟测试的原话来查。
整句和每一小段（至少 `SHORTEST_CLAUSE` 个字符）都查，比较前先做评分用的整理。
语音集的小段还把数和币名换成记号再查，只改了数或币名的也找得出。
最终集只报句子编号，不露句子的字。不向任何模型发东西。
"""

from __future__ import annotations

import re

import pytest

from evals.cells import tidy_text
from evals.gold import DEBUG_SET, FINAL_SET, Sentence, Split, load_set
from evals.voice import VOICE_SET
from evals.writings import WRITINGS_SET
from ledger_hand.core.coins import BUILT_IN_COINS
from ledger_hand.extraction.prompting import example_reply
from ledger_hand.extraction.prompts import second
from ledger_hand.extraction.prompts.second_examples import OWNER_EXAMPLES
from tests.live.test_live_extraction import PASSAGES as SMOKE_PASSAGES

SETS = {
    Split.DEBUG: load_set(DEBUG_SET, Split.DEBUG),
    Split.FINAL: load_set(FINAL_SET, Split.FINAL),
    Split.WRITINGS: load_set(WRITINGS_SET, Split.WRITINGS),
    Split.VOICE: load_set(VOICE_SET, Split.VOICE),
}
SMOKE = [str(param.values[0]) for param in SMOKE_PASSAGES]
# 更短的小段（「0.5 ETH」「昨天」）是平常用语，不算哪一句自己的。
SHORTEST_CLAUSE = 8
_CLAUSE_ENDS = re.compile(r"[，,；;。.!！?？:：]")
# 一个数，含数里的点、逗号和冒号，和换成的记号。
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
NUMBER_MARK = "#"
COIN_MARK = "@"
_LATIN = re.compile(r"[A-Za-z]")


def added_words() -> str:
    """这个函数把第二版比第一版多出来的话拼在一起：两条规则，和例子的原话与回复。"""
    texts = [second.BUY_WORDS_RULE, second.U_TOTAL_RULE]
    texts += [example.passage for example in OWNER_EXAMPLES]
    texts += [example_reply(example) for example in OWNER_EXAMPLES]
    return "\n".join(texts)


def clauses(text: str) -> list[str]:
    """这个函数把 `text` 按标点切成小段，整理后，只留够长的。"""
    return [
        piece
        for piece in (tidy_text(part) for part in _CLAUSE_ENDS.split(text))
        if len(piece) >= SHORTEST_CLAUSE
    ]


def pieces(text: str) -> list[str]:
    """这个函数列出 `text` 整理后的整句，和它每个够长的小段。"""
    return [tidy_text(text), *clauses(text)]


def _coin_pattern() -> re.Pattern[str]:
    """这个函数造一个匹配币名的写法：内置币表里每个符号、名字和别名。"""
    names = {form for coin in BUILT_IN_COINS for form in (coin.symbol, coin.name, *coin.aliases)}
    shapes = []
    for name in sorted(names, key=len, reverse=True):
        shape = re.escape(name)
        # 英文名只在单独出现时算，不算长词的一部分。
        shapes.append(rf"(?<![A-Za-z]){shape}(?![A-Za-z])" if _LATIN.search(name) else shape)
    return re.compile("|".join(shapes), re.IGNORECASE)


_COIN = _coin_pattern()


def marked(text: str) -> str:
    """这个函数把 `text` 整理后，每个数和每个币名都换成同一个记号。"""
    return _COIN.sub(COIN_MARK, _NUMBER.sub(NUMBER_MARK, tidy_text(text)))


def found_in(sentences: tuple[Sentence, ...], text: str) -> list[str]:
    """这个函数列出这样的句子编号：句子的整句或某个小段，出现在 `text` 里。"""
    tidied = tidy_text(text)
    return [s.id for s in sentences if any(piece in tidied for piece in pieces(s.text))]


@pytest.mark.parametrize("split", [Split.DEBUG, Split.WRITINGS, Split.VOICE])
def test_no_sentence_nor_any_of_its_clauses_is_in_the_added_words(split: Split) -> None:
    """调试集、写作集、语音集的每一句，和每一句里够长的小段，都不在多出来的话里。
    三个集各查一次。
    """
    text = tidy_text(added_words())
    found = [
        (sentence.id, piece)
        for sentence in SETS[split]
        for piece in pieces(sentence.text)
        if piece in text
    ]

    assert found == []


def test_no_final_sentence_nor_any_of_its_clauses_is_in_the_added_words() -> None:
    # 只报句子编号：最终集的字不让人看到。
    """最终集的每一句和它够长的小段，也都不在多出来的话里。
    出问题时只报句子编号，不报句子的字。
    """
    assert found_in(SETS[Split.FINAL], added_words()) == []


def test_no_smoke_passage_nor_any_of_its_clauses_is_in_the_added_words() -> None:
    """四句冒烟测试用的原话，和它们够长的小段，都不在多出来的话里。"""
    text = tidy_text(added_words())

    assert [piece for passage in SMOKE for piece in pieces(passage) if piece in text] == []


def marked_clauses(text: str) -> list[str]:
    """这个函数把 `text` 里的数和币名换成记号后，列出够长的小段。"""
    return [
        piece
        for piece in (tidy_text(part) for part in _CLAUSE_ENDS.split(marked(text)))
        if len(piece) >= SHORTEST_CLAUSE
    ]


def test_no_voice_clause_is_in_the_added_words_with_only_its_numbers_or_coins_changed() -> None:
    """语音集的小段，只改了数或币名，也不在多出来的话里。
    做法是把数和币名都换成同一个记号再比。
    """
    text = marked(added_words())
    found = [
        (sentence.id, piece)
        for sentence in SETS[Split.VOICE]
        for piece in marked_clauses(sentence.text)
        if piece in text
    ]

    assert found == []


def test_the_check_finds_a_clause_planted_in_the_added_words() -> None:
    """查得出来：把语音集第一句的第一个小段，混进别的话里，就能找到那句的编号。
    没混进去的话里，找不到。
    """
    sentence = SETS[Split.VOICE][0]
    planted = "Some words. " + clauses(sentence.text)[0] + " More words."

    assert found_in((sentence,), planted) == [sentence.id]
    assert found_in((sentence,), "Some words.") == []


def test_the_marked_check_finds_a_clause_planted_with_other_numbers_and_another_coin() -> None:
    """换记号的查法也查得出来：数和币名都改了的小段，换成记号后和原来一样。
    例如「30USDT」「ADA」改成「45.5USDT」「SOL」。
    币名只当单独的词算：「Unit」开头像币名 UNI，但「Unit price」不换成记号。
    """
    clause = "今天在OKX用30USDT补了一点ADA的仓位"
    changed = "今天在OKX用45.5USDT补了一点SOL的仓位"

    assert marked(clause) == marked(changed)
    assert marked_clauses(clause)[0] in marked("前面的话，" + changed + "，后面的话")
    assert marked("Unit price") == "Unit price"
