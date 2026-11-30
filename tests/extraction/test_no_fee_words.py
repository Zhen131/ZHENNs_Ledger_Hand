"""这个文件测「没有手续费」的说法：点名手续费的词、单独一个词，和两者合起来。
还测按这些词把手续费读成 0 时，要加的标记。
它存在是为了防词表悄悄变了：多收了含糊的说法，或标记的原因写错、写得太长。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.marks import REASON_MOST, Field, MarkKind, no_fee_marks, reason_length
from ledger_hand.core.validation import Missing
from ledger_hand.extraction.answer_phrase import AnswerSetting, Filled, read_answer
from ledger_hand.extraction.answer_words import (
    ALL_WORDS,
    CONNECTING_WORDS,
    CORRECTING_WORDS,
    FEE_NAMED_NONE,
    LEADING_WORDS,
    NO_FEE_WORDS,
    NONE_WORDS,
    STATING_WORDS,
)
from ledger_hand.ports import ModelError, ModelErrorKind
from tests.fakes.scripted_model import ScriptedModel

# 把词分成两张表之前，回答手续费时读成 0 的十二个词。
BEFORE_THE_SPLIT = frozenset(
    {
        "no",
        "none",
        "no fee",
        "zero",
        "free",
        "没有",
        "没",
        "无",
        "没有手续费",
        "无手续费",
        "免手续费",
        "免费",
    }
)


def test_the_answer_about_the_fee_takes_the_words_before_the_split_and_two_more() -> None:
    """回答手续费时，读成 0 的词，是两张表分开之前的 12 个词，再加「零手续费」「0手续费」两个。"""
    assert {"零手续费", "0手续费"} | BEFORE_THE_SPLIT == NO_FEE_WORDS


def test_the_words_naming_the_fee_and_the_bare_words_do_not_overlap() -> None:
    """点名手续费的词和单独的词两张表不重叠。
    前一张的每个词都含 `fee` 或「手续费」，后一张没有一个含。
    """
    assert not FEE_NAMED_NONE & NONE_WORDS
    assert all("fee" in word or "手续费" in word for word in FEE_NAMED_NONE)
    assert not any("fee" in word or "手续费" in word for word in NONE_WORDS)


def test_the_joining_words_hold_no_word_that_asks() -> None:
    """小句开头可以接上前一句的词里，没有「还有」，因为「还有没有手续费」是在问。
    其中的英文词都以空格结尾；「都」类的词正是「全都」「全部」「都」。
    """
    assert "还有" not in LEADING_WORDS
    assert all(word.endswith(" ") for word in LEADING_WORDS if word.isascii())
    assert ALL_WORDS == ("全都", "全部", "都")


def test_the_words_joining_a_name_to_its_value_are_the_stating_and_the_correcting_ones() -> None:
    """格子名和值之间的连接词，正是分开之前的 11 个，个数不变。
    说明值的词（`is`、「是」等）和改值的词（`should be`、「改为」等）互不相同。
    """
    before_the_split = {
        "should be",
        "is",
        "was",
        "=",
        ":",
        "应该是",
        "应为",
        "改成",
        "改为",
        "是",
        "为",
    }
    assert set(CONNECTING_WORDS) == before_the_split
    assert len(CONNECTING_WORDS) == len(before_the_split)
    assert not set(STATING_WORDS) & set(CORRECTING_WORDS)


def test_a_fee_taken_as_0_is_assumed_on_the_fee_and_on_its_money_with_the_words_quoted() -> None:
    """用户说「没有手续费」、买卖用 `USD` 付时，加两个「推断」标记。
    一个标在手续费上，一个标在手续费的钱上，原因里都引用用户的话。
    后一条还说明这个钱是这笔买卖付的钱 `USD`。
    """
    fee, money = no_fee_marks("没有手续费", "USD")

    assert (fee.field, fee.kind) == (Field.FEE, MarkKind.INFERRED)
    assert fee.reason == 'you said "没有手续费", so the fee is taken as 0'
    assert (money.field, money.kind) == (Field.FEE_ASSET_ID, MarkKind.INFERRED)
    assert money.reason == (
        'a fee of 0 is taken in the money this trade is paid in, USD; you said "没有手续费"'
    )


def test_with_no_money_only_the_fee_is_marked_and_long_words_are_cut_to_fit() -> None:
    """没有钱时，只标手续费这一个。
    用户的话很长（「然后」加 200 个「很长」加「没有手续费」）时，每条原因都被截短到上限以内。
    """
    (fee,) = no_fee_marks("没有手续费", None)
    assert fee.field is Field.FEE

    long_words = "然后" + "很长" * 200 + "没有手续费"
    for mark in no_fee_marks(long_words, "USDT"):
        assert mark.reason is not None and reason_length(mark.reason) <= REASON_MOST


def _read_fee(answer: str) -> object:
    """这个函数把 `answer` 当作「手续费是多少」的回答来读，交回结果。
    假模型连不上，所以只会用规则读。
    """
    zone = "Europe/Budapest"
    setting = AnswerSetting(
        now=datetime(2026, 10, 5, 22, 0, tzinfo=ZoneInfo(zone)), zone=zone, assets=BUILT_IN_ASSETS
    )
    model = ScriptedModel([ModelError(ModelErrorKind.UNREACHABLE, "none")])
    return read_answer(answer, AskCell(Cell.FEE, Missing.FEE), model, setting, asks_again=0).outcome


def test_an_answer_about_the_fee_takes_the_two_new_words_and_nothing_more() -> None:
    """回答手续费时，「零手续费」「0手续费」、全角的「０手续费」、「没有」和 `none` 都读成手续费 0。
    「然后没有手续费」「都没有手续费」不读成手续费 0。
    """
    for answer in ("零手续费", "0手续费", "０手续费", "没有", "none"):
        assert _read_fee(answer) == Filled(Cell.FEE, Decimal(0)), answer
    for answer in ("然后没有手续费", "都没有手续费"):
        assert not isinstance(_read_fee(answer), Filled), answer
