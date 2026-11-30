"""这个文件测只有助手在用的提示词新版本里，没有测试用的句子。
查的是每个新版本比它所依据的旧版本多出来的话，包括例子的原话和回复。
50 条测试句子的整句和小句，股票集的句子和小句，都不能出现在这些话里。
还查股票例子本身：每个字段抄自原话，数和时间都是核心读得出的。
"""

from __future__ import annotations

import pytest

from evals.cells import tidy_text
from evals.stock_set import load_stock_set
from ledger_hand.core.ledger_table import SHARE_UNITS
from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.core.timeparse import TimeRecognised, read_time
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.prompting import PromptVersion, example_reply
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first2 import FIRST_PROMPT_2
from ledger_hand.extraction.prompts.first2_examples import SHARE_EXAMPLES
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.first3_examples import SHARE_EXAMPLES_3
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.extraction.prompts.screen2 import SCREEN_PROMPT_2
from ledger_hand.extraction.prompts.spoken1 import SPOKEN_PROMPT_1
from ledger_hand.extraction.prompts.spoken2 import SPOKEN_PROMPT_2
from ledger_hand.extraction.prompts.spoken3 import SPOKEN_PROMPT_3
from ledger_hand.extraction.reply_table import Field
from tests.extraction.test_new_prompts_hold_no_test_sentence import SENTENCES, clauses
from tests.flows.scripted_flow import NOW, ZONE


def whole(prompt: PromptVersion) -> str:
    """这个函数把一份提示词说的全部话拼成一段：指令、再问一遍的话、例子的原话和回复。"""
    return "\n".join(
        [
            prompt.instructions,
            prompt.ask_again,
            *(example.passage for example in prompt.examples),
            *(example_reply(example) for example in prompt.examples),
        ]
    )


# 每个新版本，和它所依据的旧版本；只查新版本多出来的话。
PROMPTS = {
    SCREEN_PROMPT_2.name: (whole(SCREEN_PROMPT_2), whole(SCREEN_PROMPT)),
    FIRST_PROMPT_2.name: (whole(FIRST_PROMPT_2), whole(FIRST_PROMPT)),
    FIRST_PROMPT_3.name: (whole(FIRST_PROMPT_3), whole(FIRST_PROMPT)),
    SPOKEN_PROMPT_1.name: (whole(SPOKEN_PROMPT_1), whole(FIRST_PROMPT_3)),
    SPOKEN_PROMPT_2.name: (whole(SPOKEN_PROMPT_2), whole(FIRST_PROMPT_3)),
    SPOKEN_PROMPT_3.name: (whole(SPOKEN_PROMPT_3), whole(FIRST_PROMPT_3)),
}
SHARE_SENTENCES = [sentence.text for sentence in load_stock_set().sentences]


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_no_sentence_nor_any_of_its_clauses_is_in_what_the_new_version_adds(name: str) -> None:
    """对六个新版本，各查它比旧版本多出来的话。
    里面没有 50 条测试句子的整句，也没有其中的小句。
    """
    new, old = (tidy_text(text) for text in PROMPTS[name])
    found = [
        (sentence.id, piece)
        for sentence in SENTENCES
        for piece in [tidy_text(sentence.text), *clauses(sentence.text)]
        if piece in new and piece not in old
    ]

    assert found == []


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_no_sentence_of_the_share_set_is_in_what_the_new_version_adds(name: str) -> None:
    """对六个新版本，各查它比旧版本多出来的话。
    里面没有股票集的整句，也没有其中的小句。
    """
    new, old = (tidy_text(text) for text in PROMPTS[name])
    found = [
        piece
        for text in SHARE_SENTENCES
        for piece in [tidy_text(text), *clauses(text)]
        if piece in new and piece not in old
    ]

    assert found == []


def test_the_new_versions_are_named_apart_and_keep_the_first_one_s_examples() -> None:
    """`screen-2` 没有例子；`first-2` 和 `first-3` 的例子，都是第一版的例子后面接各自的股票例子。
    名字依次是 `screen-2`、`first-2`、`first-3`。
    """
    assert SCREEN_PROMPT_2.examples == ()
    assert (SCREEN_PROMPT_2.name, FIRST_PROMPT_2.name) == ("screen-2", "first-2")
    assert FIRST_PROMPT_2.examples[: len(FIRST_PROMPT.examples)] == FIRST_PROMPT.examples
    assert FIRST_PROMPT_2.examples[len(FIRST_PROMPT.examples) :] == SHARE_EXAMPLES
    assert FIRST_PROMPT_3.name == "first-3"
    assert FIRST_PROMPT_3.examples[: len(FIRST_PROMPT.examples)] == FIRST_PROMPT.examples
    assert FIRST_PROMPT_3.examples[len(FIRST_PROMPT.examples) :] == SHARE_EXAMPLES_3


@pytest.mark.parametrize("example", (*SHARE_EXAMPLES, *SHARE_EXAMPLES_3))
def test_every_share_example_is_copied_from_its_passage_and_read_by_the_core(example) -> None:  # type: ignore[no-untyped-def]
    """对每个股票例子：除买卖方向外，每个非空字段都是原话里的一段，原样抄出。
    数量、成交价、成交金额、手续费都读得成数，时间也读得成时刻。
    """
    passage = Passage(example.passage)
    for row in example.rows:
        for field, text in row.items():
            if field is Field.SIDE or not text:
                continue
            found = passage.find(text)
            assert isinstance(found, Piece) and found.text == text, (field, text)
        allowed = (*SHARE_UNITS, *(row[f] for f in (Field.COIN, Field.FEE_CURRENCY) if f in row))
        for field in (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE):
            if row.get(field):
                assert isinstance(read_number(row[field], allowed), Recognised), row[field]
        if row.get(Field.TIME):
            assert isinstance(read_time(row[Field.TIME], NOW, ZONE), TimeRecognised)
