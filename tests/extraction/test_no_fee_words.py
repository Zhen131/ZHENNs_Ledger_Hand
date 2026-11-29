"""Tests of the words for "no fee": named by the fee, a bare word, and the two together;
and the marks on a fee taken as 0 from them."""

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

# The twelve words an answer about the fee was read as zero with before the
# words were split into two lists.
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
    assert {"零手续费", "0手续费"} | BEFORE_THE_SPLIT == NO_FEE_WORDS


def test_the_words_naming_the_fee_and_the_bare_words_do_not_overlap() -> None:
    assert not FEE_NAMED_NONE & NONE_WORDS
    assert all("fee" in word or "手续费" in word for word in FEE_NAMED_NONE)
    assert not any("fee" in word or "手续费" in word for word in NONE_WORDS)


def test_the_joining_words_hold_no_word_that_asks() -> None:
    assert "还有" not in LEADING_WORDS
    assert all(word.endswith(" ") for word in LEADING_WORDS if word.isascii())
    assert ALL_WORDS == ("全都", "全部", "都")


def test_the_words_joining_a_name_to_its_value_are_the_stating_and_the_correcting_ones() -> None:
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
    fee, money = no_fee_marks("没有手续费", "USD")

    assert (fee.field, fee.kind) == (Field.FEE, MarkKind.INFERRED)
    assert fee.reason == 'you said "没有手续费", so the fee is taken as 0'
    assert (money.field, money.kind) == (Field.FEE_ASSET_ID, MarkKind.INFERRED)
    assert money.reason == (
        'a fee of 0 is taken in the money this trade is paid in, USD; you said "没有手续费"'
    )


def test_with_no_money_only_the_fee_is_marked_and_long_words_are_cut_to_fit() -> None:
    (fee,) = no_fee_marks("没有手续费", None)
    assert fee.field is Field.FEE

    long_words = "然后" + "很长" * 200 + "没有手续费"
    for mark in no_fee_marks(long_words, "USDT"):
        assert mark.reason is not None and reason_length(mark.reason) <= REASON_MOST


def _read_fee(answer: str) -> object:
    """How ``answer`` is read as the answer to "what was the fee", the model never reached."""
    zone = "Europe/Budapest"
    setting = AnswerSetting(
        now=datetime(2026, 10, 5, 22, 0, tzinfo=ZoneInfo(zone)), zone=zone, assets=BUILT_IN_ASSETS
    )
    model = ScriptedModel([ModelError(ModelErrorKind.UNREACHABLE, "none")])
    return read_answer(answer, AskCell(Cell.FEE, Missing.FEE), model, setting, asks_again=0).outcome


def test_an_answer_about_the_fee_takes_the_two_new_words_and_nothing_more() -> None:
    for answer in ("零手续费", "0手续费", "０手续费", "没有", "none"):
        assert _read_fee(answer) == Filled(Cell.FEE, Decimal(0)), answer
    for answer in ("然后没有手续费", "都没有手续费"):
        assert not isinstance(_read_fee(answer), Filled), answer
