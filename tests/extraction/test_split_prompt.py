"""这个文件测「先切分」用的提示词 `split-1`：里面没有测试句子，例子也教得对。
测试句子是用来量模型读没见过的话读得多好。提示词里要是有，模型就等于背了答案。
这里拿调试集、最终集、写作集的七十句来查：整句，和每一句里够长的小段。
查的范围是说明、重问的话，和每个例子的原话与回复，比较前先做评分用的整理。
另外查这一版的五个例子：片段都是原话的一段，多笔的例子能拼出段，回复能读回来。
不向任何模型发东西。
"""

from __future__ import annotations

import pytest

from evals.cells import tidy_text
from evals.gold import DEBUG_SET, FINAL_SET, Split, load_set
from evals.writings import WRITINGS_SET
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.prompts.split import SPLIT_PROMPT
from ledger_hand.extraction.segments import segments_of
from ledger_hand.extraction.split_table import SplitExample, example_split_reply, read_split_reply
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord
from tests.extraction.test_new_prompts_hold_no_test_sentence import SHORTEST_CLAUSE, clauses

SENTENCES = (
    load_set(DEBUG_SET, Split.DEBUG)
    + load_set(FINAL_SET, Split.FINAL)
    + load_set(WRITINGS_SET, Split.WRITINGS)
)
PROMPT_TEXT = "\n".join(
    [
        SPLIT_PROMPT.instructions,
        SPLIT_PROMPT.ask_again,
        *(example.passage for example in SPLIT_PROMPT.examples),
        *(example_split_reply(example) for example in SPLIT_PROMPT.examples),
    ]
)


def test_there_are_seventy_sentences_to_check_against() -> None:
    """要对着查的句子有七十句：调试集 30、最终集 20、写作集 20。
    小段的最短长度和别的检查一样，是 8 个字符。
    """
    assert len(SENTENCES) == 70
    assert SHORTEST_CLAUSE == 8


def test_no_sentence_nor_any_of_its_clauses_is_in_the_split_prompt() -> None:
    """这七十句里，每一句和它够长的小段，都不在切分提示词里。"""
    prompt = tidy_text(PROMPT_TEXT)
    found = [
        (sentence.id, piece)
        for sentence in SENTENCES
        for piece in [tidy_text(sentence.text), *clauses(sentence.text)]
        if piece in prompt
    ]

    assert found == []


def test_the_version_is_named_and_shows_a_few_examples() -> None:
    """这一版叫 `split-1`，带五个例子。"""
    assert SPLIT_PROMPT.name == "split-1"
    assert len(SPLIT_PROMPT.examples) == 5


@pytest.mark.parametrize("example", SPLIT_PROMPT.examples, ids=lambda e: e.passage[:12])
def test_every_piece_of_an_example_is_a_piece_of_its_passage(example: SplitExample) -> None:
    """每个例子里，每一笔买卖的每个片段，都是它原话的一段。
    五个例子各查一次。
    """
    passage = Passage(example.passage)

    for pieces in example.trades:
        for piece in pieces:
            assert isinstance(passage.find(piece), Piece), piece


@pytest.mark.parametrize("example", SPLIT_PROMPT.examples, ids=lambda e: e.passage[:12])
def test_an_example_gives_one_segment_per_trade_when_it_reports_several(
    example: SplitExample,
) -> None:
    """例子说了两笔以上的买卖时，每笔拼出一段，段数和笔数一样。
    一笔的例子片段是空的，没有买卖的例子没有片段，这两个结果都是空的。五个例子各查一次。
    """
    trades = example.trades
    segments = segments_of(Passage(example.passage), trades)

    if len(trades) >= 2:
        assert isinstance(segments, tuple) and len(segments) == len(trades)
    else:
        assert segments == ()


@pytest.mark.parametrize("example", SPLIT_PROMPT.examples, ids=lambda e: e.passage[:12])
def test_an_example_reply_reads_back_as_its_trades(example: SplitExample) -> None:
    """把例子写成回复，再读回来，得到的买卖片段和例子里的一样。"""
    record = ReplyRecord(
        model="x",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.STOPPED,
    )
    written = ModelReply(text=example_split_reply(example), record=record)

    assert read_split_reply(written) == example.trades


def test_the_check_finds_a_clause_planted_in_the_prompt() -> None:
    """查得出来：把第一句的第一个小段混进提示词里，就能找到。"""
    sentence = SENTENCES[0]
    planted = tidy_text(PROMPT_TEXT + " " + clauses(sentence.text)[0])

    assert any(piece in planted for piece in clauses(sentence.text))
