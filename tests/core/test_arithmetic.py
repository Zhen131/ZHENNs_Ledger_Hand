"""这个文件测 core 算数用的两套精确小数规则，以及舍入和写成文字。
它存在是为了防止长数在计算中被悄悄舍掉位数，害得算出的钱差一点。
"""

from __future__ import annotations

import decimal
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction

import pytest

from ledger_hand.core.arithmetic import (
    WORKING_PRECISION,
    ledger_context,
    round_half_up,
    without_ending_zeros,
    working_context,
    written,
)

FORTY_DIGITS = Decimal("1234567890123456789012.123456789012345678")
ANOTHER_FORTY = Decimal("9876543210987654321098.876543210987654321")


# --- 程序自己算数用的规则 ---


def test_working_context_is_wide_and_rounds_half_up() -> None:
    """程序自己算数用的规则留 150 位有效数字，正好一半时往大舍。"""
    context = working_context()

    assert WORKING_PRECISION == 150
    assert context.prec == WORKING_PRECISION
    assert context.rounding == decimal.ROUND_HALF_UP


def test_working_context_multiplies_two_full_length_numbers_exactly() -> None:
    """两个 40 位的数相乘，积的每一位都保留，一位不丢。"""
    product = working_context().multiply(FORTY_DIGITS, ANOTHER_FORTY)

    assert Fraction(product) == Fraction(FORTY_DIGITS) * Fraction(ANOTHER_FORTY)


def test_working_context_subtracts_a_full_length_number_from_such_a_product_exactly() -> None:
    """40 个 9 的平方，减去一个 40 位的数，差的每一位都保留。"""
    context = working_context()
    whole = Decimal("9" * 40)

    difference = context.subtract(context.multiply(whole, whole), FORTY_DIGITS)

    assert Fraction(difference) == Fraction(whole) ** 2 - Fraction(FORTY_DIGITS)


def test_working_context_says_whether_a_division_came_out_even() -> None:
    """1898 除以 94900 正好除尽得 0.02，不标记不精确。
    100 除以 3 除不尽，标记不精确。
    """
    even = working_context()
    uneven = working_context()

    assert even.divide(Decimal("1898"), Decimal("94900")) == Decimal("0.02")
    uneven.divide(Decimal("100"), Decimal("3"))

    assert not even.flags[decimal.Inexact]
    assert uneven.flags[decimal.Inexact]


@pytest.mark.parametrize("make", [working_context, ledger_context])
def test_every_call_gives_a_context_of_its_own(make: Callable[[], decimal.Context]) -> None:
    """每次要算数规则都拿到新的一套。
    一套里标了不精确，另一套不受影响。
    """
    first = make()
    second = make()

    first.divide(Decimal("1"), Decimal("3"))

    assert first is not second
    assert first.flags[decimal.Inexact]
    assert not second.flags[decimal.Inexact]


@pytest.mark.parametrize("make", [working_context, ledger_context])
def test_impossible_operations_raise_instead_of_passing_a_marker_value_on(
    make: Callable[[], decimal.Context],
) -> None:
    """1 除以 0、0 除以 0 都直接报错，不返回非数。"""
    context = make()

    with pytest.raises(decimal.DivisionByZero):
        context.divide(Decimal("1"), Decimal("0"))
    with pytest.raises(decimal.InvalidOperation):
        context.divide(Decimal("0"), Decimal("0"))


# --- 和账本一样的算数规则 ---


def test_ledger_context_keeps_forty_significant_digits_and_rounds_half_up() -> None:
    """和账本一样的算数规则留 40 位有效数字，正好一半时往大舍。"""
    context = ledger_context()

    assert context.prec == 40
    assert context.rounding == decimal.ROUND_HALF_UP


def test_ledger_context_rounds_a_long_product_the_way_the_ledger_does() -> None:
    """5 乘 2000000000000000000000.001000000000000001，积有 41 位。
    舍到 40 位时末位的 5 往大舍，得 10000000000000000000000.00500000000000001。
    """
    product = ledger_context().multiply(
        Decimal("5"), Decimal("2000000000000000000000.001000000000000001")
    )

    assert product == Decimal("10000000000000000000000.00500000000000001")


# --- 舍入 ---


@pytest.mark.parametrize(
    ("value", "places", "rounded"),
    [
        ("0.125", 2, "0.13"),
        ("0.135", 2, "0.14"),
        ("2.5", 0, "3"),
        ("0.124999", 2, "0.12"),
        ("33.333333333333", 8, "33.33333333"),
        ("0.0000000000000000005", 18, "0.000000000000000001"),
        ("1898", 3, "1898.000"),
        ("-0.125", 2, "-0.13"),
    ],
)
def test_round_half_up_rounds_a_tie_away_from_zero(value: str, places: int, rounded: str) -> None:
    """舍到指定的小数位，正好一半时离零更远。
    例：0.125 舍到 2 位得 0.13，-0.125 得 -0.13。
    """
    result = round_half_up(Decimal(value), places)

    assert format(result, "f") == rounded


def test_round_half_up_keeps_every_digit_of_a_long_number() -> None:
    """60 个 9 加小数的长数舍到 4 位，整数部分一位不丢。"""
    long_number = Decimal("9" * 60 + ".123456789")

    assert round_half_up(long_number, 4) == Decimal("9" * 60 + ".1235")


# --- 不受调用方设置的影响，以及写成文字 ---


def test_results_do_not_depend_on_the_decimal_context_of_the_caller() -> None:
    """调用方把全局算数规则设得很苛刻（3 位、直接舍去、不精确就报错）。
    乘法和舍入的结果仍然不受影响。
    """
    hostile = decimal.Context(prec=3, rounding=decimal.ROUND_DOWN)
    hostile.traps[decimal.Inexact] = True
    hostile.traps[decimal.Rounded] = True

    with decimal.localcontext(hostile):
        product = working_context().multiply(FORTY_DIGITS, ANOTHER_FORTY)
        rounded = round_half_up(Decimal("33.333333333333"), 8)

    assert Fraction(product) == Fraction(FORTY_DIGITS) * Fraction(ANOTHER_FORTY)
    assert rounded == Decimal("33.33333333")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("1.0860", "1.086"),
        ("6500.0", "6500"),
        ("1E+2", "100"),
        ("1E+27", "1" + "0" * 27),
        ("1E+28", "1" + "0" * 28),
        ("1E+80", "1" + "0" * 80),
        ("123456789012345678901234567890.100", "123456789012345678901234567890.1"),
        ("0.000100", "0.0001"),
    ],
)
def test_written_writes_any_figure_within_the_working_digits_in_full(value: str, text: str) -> None:
    """把数写成文字：写全、不用指数、末尾不留 0。
    例：1.0860 写成 1.086，1E+2 写成 100。去零后数值不变。
    """
    assert written(Decimal(value)) == text
    assert without_ending_zeros(Decimal(value)) == Decimal(value)
