"""Tests of "a piece" said after a figure ("一股", "each"), apart from how numbers are read."""

from __future__ import annotations

import pytest

from ledger_hand.core.numbers import NotANumber, is_per_one, per_one_readings, read_number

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


# --- per_one_readings: one "a piece" taken off either end -------------------


def readings_of(
    text: str, units: tuple[str, ...] = ()
) -> tuple[list[tuple[str, str | None]], bool]:
    """The values and units ``per_one_readings`` gives for ``text``, and its bool."""
    found, said = per_one_readings(text, units, UNITS)
    return [(str(one.reading.value), one.reading.unit) for one in found], said


@pytest.mark.parametrize(
    ("text", "units", "expected"),
    [
        ("一个65000", (), [("65000", None)]),
        ("65000一个", (), [("65000", None)]),
        ("412.5美元一股", ("美元",), [("412.5", "美元")]),
        ("一股70.5美元", ("美元",), [("70.5", "美元")]),
        ("每股69.5美元", ("美元",), [("69.5", "美元")]),
        ("2650 USDT一个", (), [("2650", "USDT")]),
        ("412.5 USD each", ("USD",), [("412.5", "USD")]),
        ("412.5 USD per share", ("USD",), [("412.5", "USD")]),
        ("30万一个", (), [("300000", None)]),
        ("十一个", (), [("10", None)]),
        ("六万五一个", (), [("65000", None)]),
    ],
)
def test_the_rest_after_one_a_piece_is_read(
    text: str, units: tuple[str, ...], expected: list[tuple[str, str | None]]
) -> None:
    assert readings_of(text, units) == (expected, True)


@pytest.mark.parametrize(
    "text", ["一个", "一 个", "一个ETH", "一个65000左右", "一个65000一个", "each"]
)
def test_an_a_piece_with_nothing_read_beside_it_is_still_said(text: str) -> None:
    assert readings_of(text) == ([], True)


@pytest.mark.parametrize("text", ["65000", "一BTC", "1个", "30万一", "一", "一万", "一共6000"])
def test_a_text_without_an_a_piece_at_either_end_gives_nothing(text: str) -> None:
    assert readings_of(text, ("BTC",)) == ([], False)


def test_where_the_number_read_stands_leaves_the_a_piece_and_the_spaces_out() -> None:
    found, _ = per_one_readings("一个 65000 ", (), UNITS)

    assert [(one.start, one.end) for one in found] == [(3, 8)]


def test_the_whole_text_is_never_read() -> None:
    assert read_number("30万一个") != read_number("30万")
    assert readings_of("30万一个") == ([("300000", None)], True)
