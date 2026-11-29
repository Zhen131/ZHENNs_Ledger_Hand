"""这个文件测 `third_amount` 和 `amounts_agree`：账本里一笔买卖数量、成交价、成交金额缺一个时，
用另外两个算出来。
也测三个数乘起来对不对得上。
它存在是为了防算出来的数不对。
位数多了、四舍五入错了，或者给出一个没有意义的结果，都算出错。
所有数额都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.trade import Amount
from ledger_hand.core.validation import amounts_agree, third_amount

D = Decimal


def test_a_total_is_the_product_without_trailing_zeros() -> None:
    """已知数量 0.0081、成交价 61940，算成交金额得 501.714，末尾不带多余的零。"""
    assert (
        str(third_amount(Amount.TOTAL, {Amount.QUANTITY: D("0.0081"), Amount.PRICE: D("61940")}))
        == "501.714"
    )


def test_a_price_that_does_not_come_out_even_is_rounded_half_up_to_eight_places() -> None:
    """已知数量 0.0081、成交金额 507.908，算成交价：除不尽，四舍五入到 8 位小数，
    得 62704.69135802。"""
    price = third_amount(Amount.PRICE, {Amount.QUANTITY: D("0.0081"), Amount.TOTAL: D("507.908")})
    assert str(price) == "62704.69135802"


def test_a_quantity_that_comes_out_even_is_kept_whole() -> None:
    """已知成交价 2446、成交金额 244.6，算数量：除得尽，原样得 0.1。"""
    quantity = third_amount(Amount.QUANTITY, {Amount.PRICE: D("2446"), Amount.TOTAL: D("244.6")})
    assert str(quantity) == "0.1"


def test_a_result_rounded_to_zero_is_not_offered() -> None:
    """已知成交价 3 万亿、成交金额 0.001，算出的数量在 8 位小数里成了 0，不给出，返回 `None`。"""
    assert (
        third_amount(Amount.QUANTITY, {Amount.PRICE: D("3000000000000"), Amount.TOTAL: D("0.001")})
        is None
    )


def test_the_two_others_must_be_given() -> None:
    """算成交金额时只给了数量，没给成交价，是调用方写错了，报 `ValueError`。"""
    with pytest.raises(ValueError, match="two other amounts"):
        third_amount(Amount.TOTAL, {Amount.QUANTITY: D("1")})


def test_amounts_agree_within_the_ledgers_tolerance() -> None:
    """数量乘成交价和成交金额相差不超过 0.01，就算对得上。
    0.0082 乘 61940 刚好是 507.908；0.006 乘 66120 是 396.72，和 396.7249 差 0.0049，都对得上。
    0.0081 乘 61940 是 501.714，和 507.908 差 6 多，对不上。
    """
    assert amounts_agree(D("0.0082"), D("61940"), D("507.908"))
    assert amounts_agree(D("0.006"), D("66120"), D("396.7249"))
    assert not amounts_agree(D("0.0081"), D("61940"), D("507.908"))
