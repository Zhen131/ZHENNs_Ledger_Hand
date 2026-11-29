"""这个文件测账本的各个上限，和程序量文字长度、数字位数的办法。
期望值是照账本自己的检查代码手抄的，所以上限一变，测试就会红。
它存在是为了防止程序和账本对「超不超限」看法不同，导出的文件被账本拒收。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core import ledger_limits
from ledger_hand.core.ledger_limits import (
    decimal_places,
    fits_digit_limits,
    is_symbol,
    significant_digits,
    text_length,
    trim,
)

# --- 各个上限 ---


def test_limits_match_the_ledger() -> None:
    """程序里的各个上限和账本一致。
    例：币符号最长 32 位，小数最多 18 位，有效数字最多 40 位，备注最长 4096。
    """
    assert ledger_limits.QUOTE_CURRENCY == "USDT"
    assert ledger_limits.SYMBOL_MAX_LENGTH == 32
    assert ledger_limits.COIN_NAME_MAX_LENGTH == 128
    assert ledger_limits.MARKET_PAIR_MAX_LENGTH == 32
    assert ledger_limits.MAX_DECIMAL_PLACES == 18
    assert ledger_limits.MAX_SIGNIFICANT_DIGITS == 40
    assert Decimal("0.01") == ledger_limits.TOTAL_TOLERANCE
    assert ledger_limits.ARITHMETIC_PRECISION == 40
    assert ledger_limits.PLATFORM_MAX_LENGTH == 128
    assert ledger_limits.NOTE_MAX_LENGTH == 4096
    assert ledger_limits.RAW_TEXT_MAX_LENGTH == 16384


def test_identifier_and_program_version_limits_match_the_ledger() -> None:
    """编号和程序版本的长度上限都是 128，和账本一致。"""
    assert ledger_limits.ID_MAX_LENGTH == 128
    assert ledger_limits.APP_VERSION_MAX_LENGTH == 128


def test_the_limits_of_one_file_match_the_ledger() -> None:
    """一个文件最多 500 个币、250000 笔买卖。
    文件最大 134217728 字节（128 MiB，约 134 MB），和账本一致。
    """
    assert ledger_limits.MAX_COINS_PER_FILE == 500
    assert ledger_limits.MAX_TRADES_PER_FILE == 250_000
    assert ledger_limits.MAX_FILE_BYTES == 134_217_728


# --- 文字长度 ---


@pytest.mark.parametrize(
    ("text", "length"),
    [
        ("", 0),
        ("abc", 3),
        ("买了 0.02 BTC", 11),
        ("\N{GRINNING FACE}", 2),
        ("up \N{ROCKET} again", 11),
        ("e\N{COMBINING ACUTE ACCENT}", 2),
        ("\ud83d", 1),
    ],
)
def test_text_length_counts_utf16_code_units(text: str, length: int) -> None:
    """文字长度按 UTF-16 的编码单位数，不按字符数。
    例：一个笑脸表情算 2，「买了 0.02 BTC」算 11。
    """
    assert text_length(text) == length


# --- 首尾空白 ---


@pytest.mark.parametrize(
    ("text", "trimmed"),
    [
        ("OKX", "OKX"),
        ("  OKX\t\n", "OKX"),
        ("\N{IDEOGRAPHIC SPACE}币安\N{IDEOGRAPHIC SPACE}", "币安"),
        ("\N{NO-BREAK SPACE}OKX\N{ZERO WIDTH NO-BREAK SPACE}", "OKX"),
        ("\N{LINE SEPARATOR}OKX\N{PARAGRAPH SEPARATOR}", "OKX"),
        ("Gate io", "Gate io"),
        (" \t\r\n", ""),
    ],
)
def test_trim_removes_what_the_ledger_calls_whitespace(text: str, trimmed: str) -> None:
    """去掉首尾空白时，账本认哪些算空白，这里就认哪些。
    例：全角空格、不换行空格、行分隔符都去掉，中间的空格不动。
    """
    assert trim(text) == trimmed


def test_trim_keeps_characters_the_ledger_does_not_call_whitespace() -> None:
    # 账本去空白时不动这两个控制字符。
    # 这里去掉的话，同一段文字两边的看法就不同了。
    """账本不算空白的两个控制字符，原样保留，不去掉。"""
    assert trim("\x1cOKX\x85") == "\x1cOKX\x85"


# --- 币符号 ---


@pytest.mark.parametrize("text", ["BTC", "ETH", "1INCH", "A", "USDC", "X" * 32])
def test_well_formed_symbol_is_accepted(text: str) -> None:
    """合格的币符号由大写字母和数字组成，长度 1 到 32。
    例：BTC、1INCH。
    """
    assert is_symbol(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "btc",
        "Btc",
        "BT-C",
        "BT C",
        "BTC ",
        "BTC\n",
        "比特币",
        "\N{FULLWIDTH LATIN CAPITAL LETTER B}TC",
        "X" * 33,
    ],
)
def test_malformed_symbol_is_refused(text: str) -> None:
    """小写、带横杠、带空格或换行、中文、全角字母、33 位长，都不是币符号。"""
    assert not is_symbol(text)


def test_the_quote_currency_is_not_a_coin_symbol() -> None:
    """USDT 是定价用的钱，不能当币符号。"""
    assert not is_symbol("USDT")


# --- 一个数的位数 ---


@pytest.mark.parametrize(
    ("value", "significant", "places"),
    [
        ("0.02", 1, 2),
        ("94900", 5, 0),
        ("1000", 4, 0),
        ("100.50", 5, 2),
        ("0", 1, 0),
        ("0.000", 1, 3),
        ("0.020", 2, 3),
        ("1E+3", 4, 0),
        ("1.5E-7", 2, 8),
        ("-12.5", 3, 1),
        ("123456789.123456789", 18, 9),
    ],
)
def test_digits_are_counted_as_the_ledger_counts_them(
    value: str, significant: int, places: int
) -> None:
    """有效数字和小数位的数法，和账本一样。
    例：0.020 是 2 位有效数字、3 位小数。1E+3 是 4 位有效数字、0 位小数。
    """
    number = Decimal(value)

    assert significant_digits(number) == significant
    assert decimal_places(number) == places


@pytest.mark.parametrize(
    "value",
    [
        "1",
        "0.02",
        "0." + "0" * 17 + "1",
        "1." + "1" * 18,
        "9" * 40,
        "9" * 22 + "." + "9" * 18,
    ],
)
def test_number_within_the_digit_limits_fits(value: str) -> None:
    """有效数字不超过 40 位、小数不超过 18 位的数，算合格。
    例：40 个 9。
    """
    assert fits_digit_limits(Decimal(value))


@pytest.mark.parametrize(
    "value",
    [
        "0." + "0" * 18 + "1",
        "1." + "1" * 19,
        "9" * 41,
        "9" * 23 + "." + "9" * 18,
        "1E+40",
    ],
)
def test_number_beyond_the_digit_limits_does_not_fit(value: str) -> None:
    """小数超过 18 位，或有效数字超过 40 位的数，不合格。
    例：41 个 9，小数点后有 19 位的数。
    """
    assert not fits_digit_limits(Decimal(value))
