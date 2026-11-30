"""这个文件测 Assistant 页怎么显示账本算出来的钱，要和账本自己的页面显示得一样。

持仓的成本、没卖出的浮动盈亏、已卖出的盈亏是账本除出来的，小数可能很长。
页面按账本页面的写法显示。1 以上留两位小数，1 以下留六位有效数字。
1 以下的小数最少两位、最多十二位。都四舍五入，结果是 0 就写「0.00」。
其余的数（你说的、数量、现金余额、花出去和收进来的合计）仍然写全，和以前一样。
用到的数字都是编的。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.assistant.lookups import Lookup
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import (
    CashBalance,
    CashBalances,
    MoneyAmount,
    PeriodRequest,
    Position,
    TradeFilter,
)
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro_rates
from ledger_hand.ui.assistant_numbers import money_shown
from ledger_hand.ui.assistant_tables import cash_rows, lookup_rows

D = Decimal


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("351.42325119992", "351.42"),
        ("-1.42325119992", "-1.42"),
        ("22239", "22,239.00"),
        ("21083.70415094", "21,083.70"),
        ("3501.00000000", "3,501.00"),
        ("-1.00000000", "-1.00"),
        ("6919.59984044", "6,919.60"),
        ("1880.53584906", "1,880.54"),
        ("0", "0.00"),
        ("0.5", "0.50"),
        ("-0.5", "-0.50"),
        ("0.123456789", "0.123457"),
        ("0.000123456789", "0.000123457"),
        ("0.00000000001234", "0.000000000012"),
        ("0.995", "0.995"),
        ("0.9999995", "1.00"),
        ("1.005", "1.01"),
        ("2.675", "2.68"),
        ("1234567.891", "1,234,567.89"),
        ("-0.0000000000001", "0.00"),
        ("-0", "0.00"),
        ("-1234567.891", "-1,234,567.89"),
        ("1E+3", "1,000.00"),
    ],
)
def test_a_figure_the_ledger_worked_out_is_shown_as_the_ledgers_pages_show_money(
    value: str, text: str
) -> None:
    """账本算出的钱照账本页面的写法显示。

    例如 351.42325119992 写成「351.42」，22239 写成「22,239.00」，0.123456789 写成「0.123457」。
    """
    assert money_shown(D(value)) == text


def test_money_is_shown_from_a_decimal_only() -> None:
    """给 `money_shown` 一个浮点数 1.5 而不是 `Decimal`，它抛 `TypeError`。"""
    with pytest.raises(TypeError):
        money_shown(1.5)  # type: ignore[arg-type]


def position(cost: str, unrealized: str, quantity: str = "5") -> Position:
    """这个函数造出一个 USD 计价的 KO 持仓，成本、浮动盈亏和数量由参数给。"""
    return Position(
        asset="KO",
        currency="USD",
        quantity=D(quantity),
        cost=MoneyAmount(amount=D(cost), currency="USD"),
        cost_unreliable=None,
        unrealized=MoneyAmount(amount=D(unrealized), currency="USD"),
    )


def test_the_walkthroughs_holding_of_ko_shows_its_cost_and_gain_to_the_cent() -> None:
    """KO 持仓 5 股，成本 351.42325119992、浮动盈亏 -1.42325119992 USD。

    表里成本显示「351.42 USD」，浮动盈亏显示「-1.42 USD」，数量显示「5」。
    """
    lookup = Lookup(
        tool=ToolName.GET_POSITIONS, positions=(position("351.42325119992", "-1.42325119992"),)
    )

    assert lookup_rows(lookup) == [
        {
            "Asset": "KO",
            "In": "USD",
            "Quantity": "5",
            "Cost": "351.42 USD",
            "Unrealized": "-1.42 USD",
        }
    ]


def test_a_holdings_quantity_is_still_shown_in_full() -> None:
    """持仓数量 1.0174765 仍然写全，不按钱的写法舍入。"""
    lookup = Lookup(
        tool=ToolName.GET_POSITIONS,
        positions=(position("1", "0", quantity="1.0174765"),),
    )

    (row,) = lookup_rows(lookup)

    assert row["Quantity"] == "1.0174765"


def test_the_demo_ledgers_msft_cost_is_shown_to_the_cent() -> None:
    """演示账本里 MSFT 的成本显示「21,083.70 USD」，浮动盈亏显示「1,880.54 USD」。

    ADA 的浮动盈亏算不出来，显示以「not worked out: 」开头的话。
    """
    ledger = demo_ledger_with_euro_rates()

    rows = lookup_rows(Lookup(tool=ToolName.GET_POSITIONS, positions=ledger.positions()))

    (msft,) = [row for row in rows if row["Asset"] == "MSFT"]
    assert (msft["Cost"], msft["Unrealized"]) == ("21,083.70 USD", "1,880.54 USD")
    (ada,) = [row for row in rows if row["Asset"] == "ADA"]
    assert ada["Unrealized"].startswith("not worked out: ")


def test_a_trades_own_figures_are_still_shown_in_full_and_its_realized_to_the_cent() -> None:
    """演示账本每笔买卖的成交价、成交金额、手续费仍然写全，和买卖里的数一致。

    已卖出的盈亏按钱的写法显示，其中有一笔是「31.64 USD」。
    """
    ledger = demo_ledger_with_euro_rates()
    trades = ledger.list_trades(TradeFilter()).trades

    rows = lookup_rows(Lookup(tool=ToolName.LIST_TRADES, trades=trades))

    for trade, row in zip(trades, rows, strict=True):
        assert row["Price"].split(" ")[0].replace(",", "") == format(trade.facts.price, "f")
        assert row["Total"].split(" ")[0].replace(",", "") == format(trade.facts.total, "f")
        assert row["Fee"].split(" ")[0].replace(",", "") == format(trade.facts.fee, "f")
    assert "31.64 USD" in [row["Realized"] for row in rows]


def test_the_sums_spent_received_and_fees_are_still_shown_in_full() -> None:
    """演示账本的汇总表里，花出去、收进来和手续费的合计仍然写全。

    USD 一行花出去 43,337.11、收进来 438.15、手续费 7.10 USD；USDT 一行花出去 110,730.285。
    """
    ledger = demo_ledger_with_euro_rates()

    rows = lookup_rows(
        Lookup(tool=ToolName.GET_PERIOD_SUMMARY, summary=ledger.period_summary(PeriodRequest()))
    )

    usd, usdt = rows
    assert (usd["Spent on buys"], usd["Received from sells"], usd["Fees"]) == (
        "43,337.11",
        "438.15",
        "7.10 USD",
    )
    assert usdt["Spent on buys"] == "110,730.285"
    assert usdt["Fees"] == "0.94 ADA, 0.0000235 BTC, 0.00005 ETH, 109.84776 USDT"
    assert (usd["Realized"], usdt["Realized"]) == ("31.64 USD", "53.33 USDT")


def test_cash_balances_are_still_shown_in_full() -> None:
    """2026-11-24 的现金余额里，欧元 1200.5 仍写全，显示「1,200.5 EUR」。"""
    balances = CashBalances(
        day=date(2026, 11, 24),
        balances=(CashBalance(code="EUR", name="Euro", balance=D("1200.5")),),
    )

    assert cash_rows(balances) == [{"Money": "EUR", "Name": "Euro", "Balance": "1,200.5 EUR"}]
