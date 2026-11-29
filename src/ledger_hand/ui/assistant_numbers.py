"""这个文件管助手页上的数字怎么写：原样写，或者按账本显示钱的方式写。

助手页显示的每个数（数量、成交价、成交金额、手续费、合计）都只在这里写，有两种写法。
``shown`` 把拿到的小数完整写出来，千位加逗号，不用指数，不舍入、不删位、不做任何计算。
原话里的数、数量、现金余额这样显示。
``money_shown`` 管账本除出来的钱（一个持仓的成本、盈亏），按账本自己页面显示钱的方式舍入。

这个文件不管记账页的数字，那是 ``preview`` 的事，记账页的写法不受影响。
没有特别的决定。
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.core.arithmetic import round_half_up, without_ending_zeros

# 账本显示钱的规矩，来自它的 formatLedgerNumber.ts 里的 MONEY_FORMAT。
# 2026-11-28 读的。
# 规矩是：六位有效数字；1 以上留两位小数；1 以下最多留十二位小数。
MONEY_SIGNIFICANT_DIGITS = 6
MONEY_PLACES = 2
MONEY_MOST_PLACES = 12


def shown(value: Decimal) -> str:
    """这个函数把 ``value`` 完整写出来，每一位都留着，千位加逗号。

    举例：``Decimal("94900")`` → 答 "94,900"。
    举例：``Decimal("0.00012345")`` → 答 "0.00012345"。

    什么时候出错：拿到的不是 ``Decimal``，抛 ``TypeError``。
    """
    if not isinstance(value, Decimal):
        raise TypeError(f"a figure is shown from a Decimal, not {type(value).__name__}")
    return format(value, ",f")


def money_shown(value: Decimal) -> str:
    """这个函数把账本算出来的钱，按账本页面显示钱的方式四舍五入后写出来。

    1 以上（正负都算）留两位小数：351.42325119992 → 答 "351.42"，22239 → 答 "22,239.00"。
    1 以下留六位有效数字，末尾的零去掉但至少留两位，最多十二位：
    0.123456789 → 答 "0.123457"，0.5 → 答 "0.50"，0.00000000001234 → 答 "0.000000000012"。
    舍入后是 0 就写 "0.00"，不带符号：-1E-13 → 答 "0.00"。

    为什么这样：2026-11-27 产品负责人走查时，成本显示成 "351.42325119992 USD"，
    而账本的持仓页显示 351.42。

    什么时候出错：拿到的不是 ``Decimal``，抛 ``TypeError``。
    舍入最多算 150 位，所以大过约 1E+148 的数会抛 ``InvalidOperation``；账本最多存 40 位。
    """
    if not isinstance(value, Decimal):
        raise TypeError(f"money is shown from a Decimal, not {type(value).__name__}")
    places = MONEY_PLACES
    if not value.is_zero() and value.copy_abs() < 1:
        wanted = MONEY_SIGNIFICANT_DIGITS - 1 - value.adjusted()
        places = min(MONEY_MOST_PLACES, max(MONEY_PLACES, wanted))
    rounded = round_half_up(value, places)
    if rounded.is_zero():
        return "0.00"
    return format(round_half_up(rounded, _places_kept(rounded, places)), ",f")


def _places_kept(rounded: Decimal, places: int) -> int:
    """这个函数算出去掉末尾的零之后还留几位小数，至少留两位。"""
    exponent = without_ending_zeros(rounded).as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError(f"money is a finite number, not {rounded}")
    return min(places, max(MONEY_PLACES, -exponent))
