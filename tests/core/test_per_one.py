"""Tests of "a piece" said after a figure ("一股", "each"), apart from how numbers are read."""

from __future__ import annotations

import pytest

from ledger_hand.core.numbers import NotANumber, is_per_one, read_number

UNITS = ("股", "share", "shares")


@pytest.mark.parametrize(
    "text",
    [
        "一股",
        "每股",
        "一个",
        "每个",
        "一枚",
        "一颗",
        "一個",
        " 一股 ",
        "each",
        " Each",
        "per share",
        "a share",
        "per coin",
        "a token",
    ],
)
def test_one_a_piece_word_after_a_figure_is_per_one(text: str) -> None:
    assert is_per_one(text, UNITS)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "股",
        "个",
        "一股左右",
        "一个一个",
        "一个转到冷钱包",
        "两股",
        "一",
        "each one",
        "per",
        "a",
        "per meter",
        "每",
    ],
)
def test_anything_else_is_not_per_one(text: str) -> None:
    assert not is_per_one(text, UNITS)


def test_a_counter_the_caller_does_not_pass_is_not_taken() -> None:
    assert is_per_one("一个")
    assert not is_per_one("一股")
    assert not is_per_one("per share")


def test_reading_a_number_is_not_changed_by_it() -> None:
    assert isinstance(read_number("412.5美元一股", extra_units=UNITS), NotANumber)
