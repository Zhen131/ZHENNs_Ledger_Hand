"""这个文件测 Assistant 页怎么写数字：每一位都写全，千位加逗号，数值一点不变。

它存在是为了防止数字被四舍五入、被写成指数。
也防止表格里的数和买卖本身对不上。
每个显示出来的数都要能读回成原来的小数。
表里每个数也要能读回成买卖里的那个数。
用到的数字都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.trade import Side
from ledger_hand.ui.assistant_numbers import shown
from ledger_hand.ui.assistant_tables import proposed_rows


def read_back(text: str) -> Decimal:
    """这个函数把 `shown` 写出的文字 `text` 读回成小数，先去掉千位逗号。"""
    return Decimal(text.replace(",", ""))


EXAMPLES = [
    ("0", "0"),
    ("94900", "94,900"),
    ("1898", "1,898"),
    ("0.02", "0.02"),
    ("0.00012345", "0.00012345"),
    ("0.000009", "0.000009"),
    ("1234567.891011121314", "1,234,567.891011121314"),
    ("62704.69135802", "62,704.69135802"),
    ("-1500.50", "-1,500.50"),
    ("1E+3", "1,000"),
    ("1.0E-7", "0.00000010"),
    ("410", "410"),
    ("999", "999"),
    ("1000", "1,000"),
]


@pytest.mark.parametrize(("value", "text"), EXAMPLES)
def test_a_number_is_written_in_full_with_thousands_marks(value: str, text: str) -> None:
    """每组例子里，数字写成完整的样子并带千位逗号。

    例如 94900 写成「94,900」，1E+3 写成「1,000」。
    """
    assert shown(Decimal(value)) == text


@pytest.mark.parametrize(("value", "_text"), EXAMPLES)
def test_what_is_shown_reads_back_to_the_same_value(value: str, _text: str) -> None:
    """每组例子里，显示出来的文字去掉逗号读回去，数值和原来完全相等。"""
    assert read_back(shown(Decimal(value))) == Decimal(value)


def test_many_numbers_read_back_unchanged() -> None:
    """7 个整数部分配 5 种小数部分，正数和负数都读回原值。

    整数部分是 0、7、42、999、1000、123456 和 10 的 15 次方，小数部分最长 12 位。
    """
    for whole in (0, 7, 42, 999, 1000, 123456, 10**15):
        for places in ("", ".5", ".05", ".123456789", ".000000000001"):
            value = Decimal(f"{whole}{places}")
            assert read_back(shown(value)) == value
            assert read_back(shown(-value)) == -value


def test_only_a_decimal_is_shown() -> None:
    """给 `shown` 一个浮点数 0.1 而不是 `Decimal`，它抛 `TypeError`。"""
    with pytest.raises(TypeError):
        shown(0.1)  # type: ignore[arg-type]


def test_every_figure_of_the_proposal_table_reads_back_to_the_trade() -> None:
    """买 2 股 MSFT、成交价 410.125、成交金额 820.25、手续费 1，币种都是 USD。

    提议表里的数量、成交价、成交金额、手续费读回去，都等于这笔买卖的数，币种是 USD。
    """
    facts = TradeFacts(
        occurred=datetime(2026, 11, 24, 15, 30, tzinfo=ZoneInfo("Europe/Budapest")),
        side=Side.BUY,
        asset="MSFT",
        quantity=Decimal("2"),
        price=Decimal("410.125"),
        total=Decimal("820.25"),
        quote="USD",
        fee=Decimal("1"),
        fee_asset="USD",
        platform="IBKR",
        note="",
        raw_text="invented",
        zone=None,
        date_only=False,
        cost_rate=None,
    )

    (cells,) = proposed_rows((1,), (facts,))

    assert read_back(cells["Quantity"]) == facts.quantity
    for name, value in (("Price", facts.price), ("Total", facts.total), ("Fee", facts.fee)):
        number, money = cells[name].split(" ")
        assert read_back(number) == value
        assert money == "USD"
