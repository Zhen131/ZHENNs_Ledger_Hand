"""这个文件管一件事：core 里所有算数用的精确小数规则。

Python 默认只留 28 位有效数字，遇到正好一半时舍到偶数。
+ - * / 和 abs() 会悄悄用这套默认规则。
但账本里的数可能超过 28 位，而且账本遇到一半是往大的舍。
所以 core 从不用默认规则，而是向这个文件要一套规则，再调它的方法（multiply、divide 等）。
比较两个小数不需要规则，永远是精确的。

working_context 给程序自己算数用。ledger_context 给要和账本算得一模一样的地方用。
每次调用都返回一套新的，所以调用方读自己的标志，不会看到别人的。

这个文件不管一笔买卖要算哪些数，那是 validation 的事。
written 把程序算出来给用户看的数写全，不用指数，末尾不留 0。
用户自己说的数，由调用方照原样写。
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Context, Decimal, DivisionByZero, InvalidOperation, Overflow

from ledger_hand.core.ledger_limits import ARITHMETIC_PRECISION

# 程序自己算数留 150 位有效数字，够宽，该精确的地方都是精确的。
# 账本位数上限内的两个数相乘最多 80 位，再减第三个这样的数最多 99 位。
# 两个这样的数相除，小数点后至少有 92 位。
# 这比舍两次入也和只舍一次结果一样所需的 60 位多得多。
WORKING_PRECISION = 150

# 做不成的运算直接停下，不把非数或无穷大递给别人去踩坑。
_TRAPS = (InvalidOperation, DivisionByZero, Overflow)


def working_context() -> Context:
    """这个函数返回一套新的算数规则，给程序自己算数用：留 150 位，一半往大舍。"""
    return Context(prec=WORKING_PRECISION, rounding=ROUND_HALF_UP, traps=list(_TRAPS))


def ledger_context() -> Context:
    """这个函数返回一套新的算数规则，和账本算得一样：留 40 位，一半往大舍。"""
    return Context(prec=ARITHMETIC_PRECISION, rounding=ROUND_HALF_UP, traps=list(_TRAPS))


def round_half_up(value: Decimal, places: int) -> Decimal:
    """这个函数把 value 四舍五入到小数点后正好 places 位，正好一半时离零更远。

    举例：2.345 舍到 2 位 → 答 2.35。0.5 舍到 0 位 → 答 1。
    """
    return value.quantize(Decimal((0, (1,), -places)), context=working_context())


def without_ending_zeros(value: Decimal) -> Decimal:
    """这个函数去掉 value 末尾多余的 0，而且绝不用指数的写法。

    举例：1.0860 → 答 1.086。6500.0 → 答 6500。1E+2 → 答 100。
    1E+28 → 答 10000000000000000000000000000。

    它和这里所有计算一样按 150 位算。
    整数部分超过 150 位就出错（1E+150 出错，1E+149 不出错）。
    其余的数先舍到 150 位有效数字。账本里两个数的乘积最多 80 位，远够用。

    为什么按 150 位：用 Python 默认的 28 位时，29 位以上的整数会出错。
    这样的乘积那笔买卖就根本送不出去。2026-11-28 验收时发现。

    什么时候出错：整数部分超过 150 位，抛 InvalidOperation。
    """
    context = working_context()
    normal = value.normalize(context=context)
    if normal == normal.to_integral_value():
        return normal.quantize(Decimal(1), context=context)
    return normal


def written(value: Decimal) -> str:
    """这个函数把 value 写成文字：写全，不用指数，末尾不留 0。

    举例：1.0860 → 答 "1.086"。6500.0 → 答 "6500"。

    什么时候出错：整数部分超过 150 位，抛 InvalidOperation，和 without_ending_zeros 一样。
    """
    return format(without_ending_zeros(value), "f")
