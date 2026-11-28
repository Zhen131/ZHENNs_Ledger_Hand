"""Tests of the money the ledger worked out, shown on the assistant page as the ledger shows it.

A holding's cost, its unrealized gain or loss and the realized ones are
the ledger's own division and so can run to many places; the assistant
page writes them as the ledger's own pages write money: two places from 1
up, six significant digits below 1 (at most twelve places, at least two),
rounded half up, a result of 0 as "0.00" with no sign, commas between
thousands. Every other figure (what the user said, a quantity, a cash
balance, the sums spent and received) is shown in full as before. Every
number is invented.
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
    assert money_shown(D(value)) == text


def test_money_is_shown_from_a_decimal_only() -> None:
    with pytest.raises(TypeError):
        money_shown(1.5)  # type: ignore[arg-type]


def position(cost: str, unrealized: str, quantity: str = "5") -> Position:
    return Position(
        asset="KO",
        currency="USD",
        quantity=D(quantity),
        cost=MoneyAmount(amount=D(cost), currency="USD"),
        cost_unreliable=None,
        unrealized=MoneyAmount(amount=D(unrealized), currency="USD"),
    )


def test_the_walkthroughs_holding_of_ko_shows_its_cost_and_gain_to_the_cent() -> None:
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
    lookup = Lookup(
        tool=ToolName.GET_POSITIONS,
        positions=(position("1", "0", quantity="1.0174765"),),
    )

    (row,) = lookup_rows(lookup)

    assert row["Quantity"] == "1.0174765"


def test_the_demo_ledgers_msft_cost_is_shown_to_the_cent() -> None:
    ledger = demo_ledger_with_euro_rates()

    rows = lookup_rows(Lookup(tool=ToolName.GET_POSITIONS, positions=ledger.positions()))

    (msft,) = [row for row in rows if row["Asset"] == "MSFT"]
    assert (msft["Cost"], msft["Unrealized"]) == ("21,083.70 USD", "1,880.54 USD")
    (ada,) = [row for row in rows if row["Asset"] == "ADA"]
    assert ada["Unrealized"].startswith("not worked out: ")


def test_a_trades_own_figures_are_still_shown_in_full_and_its_realized_to_the_cent() -> None:
    ledger = demo_ledger_with_euro_rates()
    trades = ledger.list_trades(TradeFilter()).trades

    rows = lookup_rows(Lookup(tool=ToolName.LIST_TRADES, trades=trades))

    for trade, row in zip(trades, rows, strict=True):
        assert row["Price"].split(" ")[0].replace(",", "") == format(trade.facts.price, "f")
        assert row["Total"].split(" ")[0].replace(",", "") == format(trade.facts.total, "f")
        assert row["Fee"].split(" ")[0].replace(",", "") == format(trade.facts.fee, "f")
    assert "31.64 USD" in [row["Realized"] for row in rows]


def test_the_sums_spent_received_and_fees_are_still_shown_in_full() -> None:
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
    balances = CashBalances(
        day=date(2026, 11, 24),
        balances=(CashBalance(code="EUR", name="Euro", balance=D("1200.5")),),
    )

    assert cash_rows(balances) == [{"Money": "EUR", "Name": "Euro", "Balance": "1,200.5 EUR"}]
