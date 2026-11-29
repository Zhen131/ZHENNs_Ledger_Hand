"""这个文件管一件事：把账本的各种上限集中放在一处，并给出账本量这些上限的办法。

买卖记录会导出成账本能读的文件，文件里有一项超限，账本就拒收。
这里每个值都抄自账本自己的检查代码。账本改了哪个值，只要改这一个文件。

有三样东西必须和账本量得一模一样，所以量的办法也放在这里。
这三样是文字的长度、数字写全后的位数、什么算首尾的空白。

这个文件不判断一笔买卖对不对。上限由 validation.py 去用，
币符号的规矩由 coins.py 去用。没有特别的决定。
"""

from __future__ import annotations

import re
from decimal import Decimal

# 账本给买卖定价的唯一一种钱。币不能拿它当自己的符号。
QUOTE_CURRENCY = "USDT"

# 币符号：只许大写字母和数字。
SYMBOL_MAX_LENGTH = 32
SYMBOL_PATTERN = re.compile(rf"[A-Z0-9]{{1,{SYMBOL_MAX_LENGTH}}}")

# 币的全名最长多少，交易所里市场的名字最长多少。
COIN_NAME_MAX_LENGTH = 128
MARKET_PAIR_MAX_LENGTH = 32

# 一个数字写全后，小数点后最多几位，一共最多几位有效数字。
MAX_DECIMAL_PLACES = 18
MAX_SIGNIFICANT_DIGITS = 40

# 数量乘以成交价，和写下的成交金额最多差多少还算对得上（0.01，抄自账本）。
TOTAL_TOLERANCE = Decimal("0.01")

# 账本把每个乘积、每个差都四舍五入到这么多位有效数字，再拿来比。
ARITHMETIC_PRECISION = 40

# 一笔买卖上自由写的文字的长度上限。
PLATFORM_MAX_LENGTH = 128
NOTE_MAX_LENGTH = 4_096
RAW_TEXT_MAX_LENGTH = 16_384

# 文件里一笔买卖、一个币的编号，以及写文件的程序的名字和版本，长度上限。
# 它们首尾也不许有空白。
ID_MAX_LENGTH = 128
APP_VERSION_MAX_LENGTH = 128

# 一个文件最多放多少：币、买卖，以及按 UTF-8 数的字节数。账本是读文件之前就这样数。
# 账本里对应 src/core/validation/resourcePolicy.ts 的 DEFAULT_LEDGER_RESOURCE_LIMITS。
MAX_COINS_PER_FILE = 500
MAX_TRADES_PER_FILE = 250_000
MAX_FILE_BYTES = 128 * 1024 * 1024

# 账本运行时会从文字两头去掉的字符：空白和换行符。
# Python 自己的空白范围在边缘上不一样，所以这里单列。
_WHITESPACE = "".join(
    map(
        chr,
        (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20, 0xA0, 0x1680)
        + tuple(range(0x2000, 0x200B))
        + (0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF),
    )
)


def text_length(text: str) -> int:
    """这个函数按账本的数法给出文字的长度：数 UTF-16 的单元，一个 emoji 算两个。

    举例："ab" → 答 2。一个笑脸 emoji 单独一个 → 答 2。
    """
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def trim(text: str) -> str:
    """这个函数去掉 ``text`` 首尾那些账本会拒收的空白，返回剩下的部分。"""
    return text.strip(_WHITESPACE)


def is_symbol(text: str) -> bool:
    """这个函数回答：``text`` 能不能当账本里的币符号。

    符号要符合 SYMBOL_PATTERN，并且不是 USDT 本身。
    举例："BTC" → 答 True。"btc" 或 "USDT" → 答 False。
    """
    return SYMBOL_PATTERN.fullmatch(text) is not None and text != QUOTE_CURRENCY


def decimal_places(value: Decimal) -> int:
    """这个函数数 ``value`` 写全（不用指数）后小数点后有几位。

    举例：Decimal("0.0100") → 答 4。
    """
    return len(_written_out(value)[1])


def significant_digits(value: Decimal) -> int:
    """这个函数按账本的数法数 ``value`` 有几位有效数字。

    末尾的零算，开头的零不算。
    举例：Decimal("0.0100") → 答 3。Decimal("253") → 答 3。
    """
    whole, fraction = _written_out(value)
    return len((whole + fraction).lstrip("0")) or 1


def fits_digit_limits(value: Decimal) -> bool:
    """这个函数回答：就位数来说，账本会不会收下 ``value`` 这样写出来的数。

    小数最多 18 位，有效数字最多 40 位，两条都满足才答 True。
    """
    return (
        decimal_places(value) <= MAX_DECIMAL_PLACES
        and significant_digits(value) <= MAX_SIGNIFICANT_DIGITS
    )


def _written_out(value: Decimal) -> tuple[str, str]:
    """这个函数给出去掉正负号和指数后，小数点前和小数点后的数字。"""
    whole, _, fraction = format(value.copy_abs(), "f").partition(".")
    return whole, fraction
