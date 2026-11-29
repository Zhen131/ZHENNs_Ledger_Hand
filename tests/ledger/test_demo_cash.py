"""这个文件测「带现金的演示账本」：演示账本再加上 USDT 和美元的期初金额。
助手页面和试跑脚本用它，所以现金余额必须算对，也不能跌到 0 以下。
还测 8 月买入花的钱和 `demo_cash.py` 写的对得上，存一笔买卖余额跟着变。
它还防给带现金的这本加了东西，却把原来不带现金的演示账本也改了。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import NO_CASH_TOOL, TradeFilter
from ledger_hand.ledger.demo_book import DEMO_TRADES, demo_ledger
from ledger_hand.ledger.demo_cash import DEMO_OPENING_CASH, demo_ledger_with_cash
from ledger_hand.ports import LedgerError
from tests.ledger.test_fake_ledger_cash import buy


def test_it_is_the_demo_book_with_cash_and_the_demo_ledger_has_none() -> None:
    """带现金的演示账本，资产清单和买卖清单都和演示账本一样。
    演示账本自己被问现金余额时，报没有现金工具（`NO_CASH_TOOL`）。
    """
    with_cash, without = demo_ledger_with_cash(), demo_ledger()

    assert with_cash.list_assets() == without.list_assets()
    assert with_cash.list_trades(TradeFilter()) == without.list_trades(TradeFilter())
    with pytest.raises(LedgerError) as raised:
        without.cash_balances()
    assert raised.value.code == NO_CASH_TOOL


def test_every_balance_is_the_opening_amount_moved_by_every_trade_and_none_is_below_zero() -> None:
    """期初 250000 USDT、60000 美元，被 20 笔买卖增减后，剩 140080.18724 USDT 和 17093.94 美元。
    两个余额都大于 0，币种和期初金额里的一样。
    """
    rows = {row.code: row.balance for row in demo_ledger_with_cash().cash_balances().balances}

    assert rows == {"USDT": Decimal("140080.18724"), "USD": Decimal("17093.94")}
    assert all(balance > 0 for balance in rows.values())
    assert set(rows) == set(DEMO_OPENING_CASH)


def test_the_august_buys_alone_take_about_what_the_file_says() -> None:
    """只算 8 月的买卖，成交金额加手续费：USDT 共 107707.6，美元共 42105。
    `demo_cash.py` 的文件头里写的是约 107708 USDT 和 42105 美元。
    """
    august = [facts for _, facts in DEMO_TRADES if facts.occurred.month == 8]
    by_money: dict[str, Decimal] = {}
    for facts in august:
        by_money[facts.quote] = by_money.get(facts.quote, Decimal(0)) + facts.total + facts.fee

    assert by_money == {"USDT": Decimal("107707.6"), "USD": Decimal("42105")}


def test_a_trade_saved_in_the_demo_moves_its_cash() -> None:
    """提议买 1 个 BTC，成交金额 100 USDT、手续费 1 USDT，存下后 USDT 余额变成 139979.18724。
    比上面全部买卖做完的 140080.18724 少了 101。
    """
    ledger = demo_ledger_with_cash()
    (check,) = ledger.propose_add((buy("BTC", "100", "USDT", "1", "USDT"),), "invented").checks
    assert check.proposal_id is not None

    ledger.save(check.proposal_id)

    usdt = ledger.cash_balances().balances[0]
    assert (usdt.code, usdt.balance) == ("USDT", Decimal("139979.18724"))
