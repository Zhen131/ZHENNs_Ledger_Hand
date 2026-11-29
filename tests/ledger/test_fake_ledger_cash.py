"""这个文件测假账本的「现金余额」：默认没有，可以直接给，也可以由期初金额加买卖算出。
默认的假账本像旧账本一样没有现金工具。
被问时它用自己的错误码说明，不记进调用清单。
它存在是为了防三种出错。
一是现金余额的行数和顺序不对，二是买卖增减现金算错。
三是造账本时给了不该给的现金（币、账本没有的钱、两种给法一起给），却没人拒绝。
另有几条测出错的账本也拒答现金，以及余额那一行本身的规矩。数字都是编的。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import (
    NO_CASH_TOOL,
    Asset,
    AssetKind,
    CashBalance,
    CashBalances,
    Pricing,
    TradeFacts,
)
from ledger_hand.core.trade import Side
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind


def cash_asset(code: str, name: str) -> Asset:
    """这个函数造一个种类是现金的资产，编号是 `asset-` 加小写代码。"""
    return Asset(
        id=f"asset-{code.lower()}",
        code=code,
        name=name,
        kind=AssetKind.CASH,
        pricing=Pricing.CAN_PRICE,
    )


YUAN = cash_asset("CNY", "Chinese yuan")
EURO = cash_asset("EUR", "Euro")


def buy(asset: str, total: str, quote: str, fee: str, fee_asset: str, side: Side = Side.BUY):
    """这个函数造一笔编的买卖：数量 1，成交价等于成交金额 `total`，
    时间是 2026 年 11 月 1 日 10:00。
    """
    return TradeFacts(
        occurred=datetime(2026, 11, 1, 10, 0, tzinfo=INVENTED_NOW.tzinfo),
        side=side,
        asset=asset,
        quantity=Decimal(1),
        price=Decimal(total),
        total=Decimal(total),
        quote=quote,
        fee=Decimal(fee),
        fee_asset=fee_asset,
        platform="",
        note="",
        raw_text=None,
        zone=INVENTED_ZONE,
        date_only=False,
        cost_rate=None,
    )


def test_by_default_it_has_no_tool_and_names_no_call() -> None:
    """默认造的假账本没有现金工具：被问现金余额，报 `NO_CASH_TOOL`，错误种类是 `OTHER`。
    这次提问不记进 `calls`。
    """
    ledger = FakeLedger()

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert raised.value.code == NO_CASH_TOOL
    assert raised.value.kind is LedgerErrorKind.OTHER
    assert ledger.calls == []


def test_balances_given_are_handed_back_as_they_are_one_row_a_cash_asset_in_order() -> None:
    """给了 USDT 1200.5、USD 830、EUR 250，账本里有四个现金资产。
    余额按资产清单的顺序，一个现金资产一行：USDT、USD、CNY、EUR，没给的 CNY 是 0。
    余额的日期是 2026-11-24，`calls` 里记了一次 `cash_balances`。
    """
    ledger = FakeLedger(
        assets=(*INVENTED_ASSETS, YUAN, EURO),
        cash={"USDT": Decimal("1200.5"), "USD": Decimal("830"), "EUR": Decimal("250")},
    )

    balances = ledger.cash_balances()

    assert [(row.code, row.name, row.balance) for row in balances.balances] == [
        ("USDT", "Tether", Decimal("1200.5")),
        ("USD", "US dollar", Decimal("830")),
        ("CNY", "Chinese yuan", Decimal("0")),
        ("EUR", "Euro", Decimal("250")),
    ]
    assert balances.day == date(2026, 11, 24)
    assert ledger.calls == ["cash_balances"]


def test_balances_given_are_not_moved_by_its_trades() -> None:
    """只给了 USDT 的 -30，余额原样是 USDT -30、USD 0。
    账本里原有的那些买卖，不会去增减直接给的余额。
    """
    ledger = FakeLedger(cash={"USDT": Decimal("-30")})

    rows = ledger.cash_balances().balances

    assert [(row.code, row.balance) for row in rows] == [
        ("USDT", Decimal("-30")),
        ("USD", Decimal("0")),
    ]


def test_opening_amounts_are_moved_by_every_trade_the_ledgers_way() -> None:
    """期初 USDT 1000、美元 500，过四笔买卖后，余额是 USDT 937、美元 480。"""
    # USDT：先买花 100 加手续费 1，剩 899；再卖收 50 减手续费 2，剩 947。
    # 第三笔买 10，手续费用 BTC 付，不动现金，只花 10，剩 937。
    # 美元：买花 20，剩 480；那笔手续费 3 USDT 不是用美元付的，美元和 USDT 都不动。
    trades = (
        ("t-1", buy("BTC", "100", "USDT", "1", "USDT")),
        ("t-2", buy("BTC", "50", "USDT", "2", "USDT", side=Side.SELL)),
        ("t-3", buy("BTC", "10", "USDT", "0.001", "BTC")),
        ("t-4", buy("MSFT", "20", "USD", "3", "USDT")),
    )
    ledger = FakeLedger(
        trades=trades, opening_cash={"USDT": Decimal("1000"), "USD": Decimal("500")}
    )

    rows = ledger.cash_balances().balances

    assert [(row.code, row.balance) for row in rows] == [
        ("USDT", Decimal("937")),
        ("USD", Decimal("480")),
    ]


def test_a_trade_saved_shows_in_the_balances_next_asked_for() -> None:
    """期初 USDT 1000，提议买入 100 USDT、手续费 1 USDT，存下前余额还是 1000。
    存下后再问，余额是 899。
    """
    ledger = FakeLedger(trades=(), opening_cash={"USDT": Decimal("1000")})
    (check,) = ledger.propose_add((buy("BTC", "100", "USDT", "1", "USDT"),), "invented").checks
    assert check.proposal_id is not None

    before = ledger.cash_balances().balances[0].balance
    ledger.save(check.proposal_id)
    after = ledger.cash_balances().balances[0].balance

    assert (before, after) == (Decimal("1000"), Decimal("899"))


def test_a_ledger_with_no_cash_asset_hands_back_no_row() -> None:
    """账本里一个现金资产都没有，而且给的现金是空的：现金余额一行也没有。"""
    coins_only = tuple(asset for asset in INVENTED_ASSETS if asset.kind is not AssetKind.CASH)

    balances = FakeLedger(assets=coins_only, trades=(), cash={}).cash_balances()

    assert balances.balances == ()


def test_a_failing_ledger_fails_the_call_for_cash_too() -> None:
    """造账本时给了「连不上」的错（`UNREACHABLE`），问现金余额也抛出这同一个错。"""
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "X", "gone")
    ledger = FakeLedger(failure=failure, cash={"USDT": Decimal("1")})

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert raised.value is failure


@pytest.mark.parametrize(
    "made",
    [
        {"cash": {"BTC": Decimal("1")}},
        {"opening_cash": {"EUR": Decimal("1")}},
        {"cash": {"USDT": Decimal("1")}, "opening_cash": {"USDT": Decimal("1")}},
    ],
    ids=["a coin", "a money it lacks", "both kinds"],
)
def test_cash_of_an_asset_that_is_not_its_cash_or_given_twice_is_refused(
    made: dict[str, dict[str, Decimal]],
) -> None:
    """三种造法都报 `ValueError`，原因各不相同：
    把币 BTC 当现金给；给了默认账本里没有的欧元（EUR）的期初金额；
    `cash` 和 `opening_cash` 两种给法同时给。
    """
    with pytest.raises(ValueError):
        FakeLedger(**made)  # type: ignore[arg-type]


def test_the_shapes_refuse_two_rows_of_one_money_and_keep_a_balance_below_zero() -> None:
    """同一种钱（USD）出现两行，`CashBalances` 报 `ValueError`。
    余额是 -30 的一行照常收下；代码是空格的一行，`CashBalance` 报 `ValueError`。
    """
    row = CashBalance(code="USD", name="US dollar", balance=Decimal("-30"))
    assert row.balance == Decimal("-30")
    with pytest.raises(ValueError):
        CashBalances(day=date(2026, 11, 24), balances=(row, row))
    with pytest.raises(ValueError):
        CashBalance(code=" ", name="US dollar", balance=Decimal(0))
