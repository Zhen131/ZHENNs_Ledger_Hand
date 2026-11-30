"""这个文件测第三版提示词：第一版加上第二版的两条规则，不再多加。
第三版的说明是第一版的说明，加第二版的那两条规则（同一批常量）。
例子就是第一版的十个，一个没加。重问的话和回复表也是第一版的。
它没有第二版不含的新话，所以第二版那份「没有测试句子」的检查已经管到它。
原话和回复都是编的，不向任何模型发东西。
"""

from __future__ import annotations

from ledger_hand.extraction import prompts
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.prompting import build_messages
from ledger_hand.extraction.prompts import second, third
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES
from ledger_hand.extraction.reply_table import REPLY_TABLE
from ledger_hand.ports import Role
from tests.extraction.scripted_runs import row, run, table

THIRD = third.THIRD_PROMPT
# 第一版说明后面加的两段话，按先后。
ADDED_AFTER = (second.BUY_WORDS_RULE, second.U_TOTAL_RULE)
MOST_PARAGRAPHS = 2


def test_the_name_is_the_file_name_and_the_file_says_what_it_holds() -> None:
    """第三版的名字是 `third`，也是它所在文件的名字，文件有说明文字。"""
    assert THIRD.name == "third"
    assert third.__name__ == f"{prompts.__name__}.{THIRD.name}"
    assert third.__doc__


def test_the_instructions_are_the_first_ones_then_the_second_versions_two_rules() -> None:
    """第三版的说明，等于第一版的说明加第二版的两条规则，也就是第二版的说明。
    规则最多两段。
    """
    assert THIRD.instructions == FIRST_PROMPT.instructions + "".join(ADDED_AFTER)
    assert THIRD.instructions == second.SECOND_PROMPT.instructions
    assert len(ADDED_AFTER) <= MOST_PARAGRAPHS


def test_the_examples_are_the_first_ten_themselves_and_none_more() -> None:
    """第三版的例子就是第一版的那十个，同一批对象，一个没加。"""
    assert THIRD.examples is FIRST_EXAMPLES
    assert len(THIRD.examples) == len(FIRST_EXAMPLES)


def test_the_words_for_asking_again_and_the_reply_table_are_the_first_prompts() -> None:
    """第三版重问的话和回复表，都是第一版的。
    回复表是同一份对象：假模型靠它分辨一次调用是哪一种。
    """
    assert THIRD.ask_again == FIRST_PROMPT.ask_again
    assert THIRD.reply_table is REPLY_TABLE


def test_the_messages_are_the_instructions_the_first_examples_and_the_passage() -> None:
    """发给模型的消息，系统消息放第三版的说明，后面的例子和原话和第一版一样。"""
    messages = build_messages(THIRD, "买了 BTC")
    first = build_messages(FIRST_PROMPT, "买了 BTC")

    assert (messages[0].role, messages[0].content) == (Role.SYSTEM, THIRD.instructions)
    assert messages[1:] == first[1:]


def test_a_reply_to_the_third_version_is_read_as_with_the_first() -> None:
    """用第三版问和用第一版问，同一份回复读出的草稿一样。
    发给模型的是回复表和第三版的说明。
    """
    passage = "今天在OKX补了20U的DOT，均价4.1"
    rows = [row(side="buy", coin="DOT", total="20U", price="4.1", platform="OKX")]

    with_third, model = run(passage, table(*rows), prompt=THIRD)
    with_first, _ = run(passage, table(*rows))

    assert isinstance(with_third, Extracted) and isinstance(with_first, Extracted)
    assert with_third.drafts == with_first.drafts
    assert model.calls[0].reply_schema is REPLY_TABLE
    assert model.calls[0].messages[0].content == THIRD.instructions
