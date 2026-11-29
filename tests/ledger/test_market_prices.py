"""这个文件测「读账本的市场价」：假账本的，和真账本插头的。
真账本的答复用抓来的 `get_positions` 样本（`tests/ledger/samples/positions.json`），
样本里没有一个持仓带市场价。有市场价的那几行，是照账本的说明文档写的。
抓的时候没碰到带市场价的持仓。测试里也没有连真账本页面。数字都是编的。
它还测一件事：只知道日期的买卖，发出去时只带日期，不带时刻和时区。
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest

from ledger_hand.core.ledger_records import MarketPrice, MoneyAmount
from ledger_hand.core.proposals import CheckOutcome
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.ledger.test_link_ledger import ASSETS, SAID, facts, plug, sample, twin_assets


def priced(price: str, money: str, day: str) -> dict[str, Any]:
    """这个函数造一条市场价，写法照账本的说明文档（抓到的样本里没有）。
    `money` 是标价的钱，`day` 是日期。
    """
    return {
        "price": price,
        "priceCurrencyAssetId": f"asset-{money.lower()}",
        "priceCurrencyCode": money,
        "source": "manual",
        "onlineSourceId": None,
        "priceDate": day,
        "adjustedForSplit": False,
    }


def positions_with(prices: dict[str, dict[str, Any] | None]) -> ToolAnswer:
    """这个函数把抓来的持仓答复里，`prices` 点名的资产配上市场价，返回新的答复。"""
    answer = sample("positions")
    content = copy.deepcopy(dict(answer.content))
    for row in content["positions"]:
        if row["assetCode"] in prices:
            row["marketPrice"] = prices[row["assetCode"]]
    return ToolAnswer(kind=AnswerKind.RESULT, content=content)


# --- 假账本 ---


def test_the_demo_ledger_has_eight_market_prices_none_for_ada_pep_or_dot() -> None:
    """演示账本有 8 个市场价：SOL 150 USDT、KO 70 美元、BTC 64880 USDT 等。
    ADA、PEP、DOT 没有，日期都是 2026-11-24。
    """
    found = {
        (one.asset, one.price.currency): one.price.amount for one in demo_ledger().market_prices()
    }

    assert found[("SOL", "USDT")] == Decimal("150")
    assert found[("KO", "USD")] == Decimal("70")
    assert found[("BTC", "USDT")] == Decimal("64880")
    assert len(found) == 8
    assert not {asset for asset, _ in found} & {"ADA", "PEP", "DOT"}
    assert {one.day for one in demo_ledger().market_prices()} == {date(2026, 11, 24)}


def test_an_asset_with_a_price_in_two_moneys_has_both() -> None:
    """ETH 有 USDT 和美元两种钱的市场价：两个都读得出来，`calls` 里记了一次 `market_prices`。"""
    ledger = FakeLedger(prices={("ETH", "USDT"): Decimal("2701"), ("ETH", "USD"): Decimal("2700")})

    assert {one.price.currency for one in ledger.market_prices()} == {"USDT", "USD"}
    assert ledger.calls == ["market_prices"]


def test_the_fake_ledger_can_fail_to_give_its_market_prices_alone() -> None:
    """造账本时只让查市场价失败（超时）：查市场价抛出这个错，列资产仍然正常。"""
    failure = LedgerError(LedgerErrorKind.TIMED_OUT, "timed_out", "No answer.")
    ledger = FakeLedger(market_failure=failure)

    with pytest.raises(LedgerError):
        ledger.market_prices()
    assert ledger.list_assets()


# --- 真账本的插头 ---


def test_a_holding_with_a_market_price_gives_it_with_its_money_and_day() -> None:
    """BTC 的持仓带市场价 64880 USDT、日期 2026-11-24：读出一个市场价，钱和日期都对。
    插头先调 `get_positions`，再调 `list_assets`。
    """
    answer = positions_with({"BTC": priced("64880", "USDT", "2026-11-24")})
    ledger, link = plug(("get_positions", answer), ASSETS)

    (found,) = ledger.market_prices()

    assert found == MarketPrice(
        asset="BTC",
        price=MoneyAmount(currency="USDT", amount=Decimal("64880")),
        day=date(2026, 11, 24),
    )
    assert link.names() == ["get_positions", "list_assets"]


def test_a_holding_whose_market_price_is_null_gives_none() -> None:
    """抓来的样本里持仓的市场价都是空：读出来一个也没有。"""
    ledger, _ = plug(("get_positions", sample("positions")), ASSETS)

    assert ledger.market_prices() == ()


def test_a_sold_out_holding_still_gives_its_market_price() -> None:
    """AAPL 已卖光（数量 0），给它一个 230 美元、日期写成 2026-11-24T21:00:00.000Z 的市场价：
    仍然读出来，日期取 2026-11-24。
    """
    # 样本里 AAPL 那一行的数量是 0，也就是卖光了。
    answer = positions_with({"AAPL": priced("230", "USD", "2026-11-24T21:00:00.000Z")})
    ledger, _ = plug(("get_positions", answer), ASSETS)

    (found,) = ledger.market_prices()

    assert (found.asset, found.price.amount, found.day) == (
        "AAPL",
        Decimal("230"),
        date(2026, 11, 24),
    )


def test_two_assets_sharing_a_code_give_no_market_price_for_either() -> None:
    """账本里两个资产共用代码 BTC，两个都有市场价：
    这个代码的市场价一个也不给。
    """
    answer = positions_with({"BTC": priced("64880", "USDT", "2026-11-24")})
    content = copy.deepcopy(dict(answer.content))
    twin = copy.deepcopy(next(row for row in content["positions"] if row["assetCode"] == "BTC"))
    twin.update(assetId="asset-stock-btc", marketPrice=priced("12", "USD", "2026-11-24"))
    content["positions"].append(twin)
    both = ToolAnswer(kind=AnswerKind.RESULT, content=content)
    ledger, _ = plug(("get_positions", both), ("list_assets", twin_assets()))

    assert ledger.market_prices() == ()


@pytest.mark.parametrize("odd", ["NaN", "Infinity", "-Infinity", "not a number"])
def test_a_market_price_that_is_not_a_number_is_no_market_price(odd: str) -> None:
    """BTC 的市场价写成 NaN、Infinity、-Infinity 或 "not a number" 时，各算没有市场价。
    ETH 的 2701 正常，所以只读出 ETH 一个。
    """
    answer = positions_with(
        {"BTC": priced(odd, "USDT", "2026-11-24"), "ETH": priced("2701", "USDT", "2026-11-24")}
    )
    ledger, _ = plug(("get_positions", answer), ASSETS)

    assert [found.asset for found in ledger.market_prices()] == ["ETH"]


def test_a_ledger_that_cannot_be_asked_is_a_ledger_failure() -> None:
    """账本答「页面没连上」：读市场价报错，错误种类是 `UNREACHABLE`。"""
    ledger, _ = plug(("get_positions", sample("page-not-connected")))

    with pytest.raises(LedgerError) as caught:
        ledger.market_prices()

    assert caught.value.kind is LedgerErrorKind.UNREACHABLE


def test_a_trade_known_only_to_its_day_is_sent_with_the_day_alone() -> None:
    """只知道日期的买卖（2026-11-19 买 10 个 ADA，成交价 0.5，成交金额 5）：
    账本收下，检查通过；发出去的只带 `occurredDate`，不带 `occurredTime` 和 `occurredTimeZone`。
    """
    day_only = facts(
        occurred=datetime(2026, 11, 19, 0, 0, tzinfo=timezone.utc),
        asset="ADA",
        quantity=Decimal("10"),
        price=Decimal("0.5"),
        total=Decimal("5"),
        fee_asset="USDT",
        date_only=True,
        zone="Europe/Budapest",
    )
    ledger, link = plug(ASSETS, ("propose_trade_add", sample("propose-add-date-only")))

    result = ledger.propose_add((day_only,), SAID)

    (check,) = result.checks
    assert check.outcome is CheckOutcome.PASSED
    _, sent = link.asked[1]
    (trade,) = sent["trades"]
    assert trade["occurredDate"] == "2026-11-19"
    assert "occurredTime" not in trade and "occurredTimeZone" not in trade
