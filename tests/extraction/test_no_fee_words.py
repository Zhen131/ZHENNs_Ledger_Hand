"""Tests of the words for "no fee": named by the fee, a bare word, and the two together."""

from __future__ import annotations

from ledger_hand.extraction.answer_words import FEE_NAMED_NONE, NO_FEE_WORDS, NONE_WORDS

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


def test_the_answer_about_the_fee_takes_the_same_words_as_before_the_split() -> None:
    assert NO_FEE_WORDS == BEFORE_THE_SPLIT


def test_the_words_naming_the_fee_and_the_bare_words_do_not_overlap() -> None:
    assert not FEE_NAMED_NONE & NONE_WORDS
    assert all("fee" in word or "手续费" in word for word in FEE_NAMED_NONE)
    assert not any("fee" in word or "手续费" in word for word in NONE_WORDS)
