"""这个文件测假账本的「汇率」：照真账本现在列汇率的办法（它的 dev 提交 1b016ec 之后）。
它存在是为了防四种出错。
一是没有汇率工具的账本被问时没说清，二是汇率行的方向、顺序取错。
三是晚于「今天」或晚于要的最后一天的行没去掉。
四是问到账本里没有的钱、或不是现金的资产，却没有报错。
汇率、日期、编号都是编的。
"""

from __future__ import annotations

from datetime import date

import pytest

from ledger_hand.core.ledger_rate import RateRequest, RateRow
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError


def rate(base: str, quote: str, value: str, day: str) -> RateRow:
    """这个函数造一行汇率：`base` 换成 `quote` 的汇率 `value`，日期是 `day`，来源标为 manual。"""
    return RateRow(
        base_id=f"asset-{base.lower()}",
        base_code=base,
        quote_id=f"asset-{quote.lower()}",
        quote_code=quote,
        rate=value,
        rate_date=day,
        source="manual",
        online_source=None,
    )


ROWS = (
    rate("USD", "USDT", "1.0", "2026-11-20"),
    rate("EUR", "USD", "1.08", "2026-11-18"),
    rate("USD", "EUR", "0.93", "2026-11-21"),
    rate("EUR", "USD", "1.07", "2026-11-21"),
    rate("EUR", "USD", "1.5", "2026-11-26"),
)


def ask(currency: str = "asset-usd", other: str = "asset-usdt", last: int = 30) -> RateRequest:
    """这个函数造一次查汇率的请求：默认问美元和 USDT，最晚查到 2026-11-`last` 那天。"""
    return RateRequest(
        currency_id=currency,
        other_id=other,
        last_day=date(2026, 11, last),
        enough_day=date(2026, 11, 1),
    )


def ledger_with_euro() -> FakeLedger:
    """这个函数造一本有欧元的假账本，并装上上面的五行汇率 `ROWS`。"""
    from tests.flows.paid_apart_books import JIA_ASSETS  # noqa: PLC0415

    return FakeLedger(assets=JIA_ASSETS).listing_rates(ROWS)


def test_with_no_tool_it_says_so_and_names_no_call() -> None:
    """默认造的假账本没有汇率工具：被问汇率，报 `NO_RATE_TOOL`，不记进 `calls`。"""
    ledger = FakeLedger()

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(ask())

    assert caught.value.code == "NO_RATE_TOOL"
    assert ledger.calls == []


def test_rows_between_the_two_moneys_both_ways_newest_first_none_after_today() -> None:
    """问欧元和美元的汇率，两个方向的行都给，共 3 行，从新到旧。
    2026-11-21 的 0.93（美元换欧元）和 1.07（欧元换美元），再是 11-18 的 1.08。
    11-26 的 1.5 晚于「今天」2026-11-24，不给；`calls` 里记一次 `exchange_rates`。
    """
    ledger = ledger_with_euro()

    listed = ledger.exchange_rates(ask("asset-eur", "asset-usd"))

    assert [(one.rate, one.rate_date) for one in listed.rows] == [
        ("0.93", "2026-11-21"),
        ("1.07", "2026-11-21"),
        ("1.08", "2026-11-18"),
    ]
    assert listed.today == date(2026, 11, 24)
    assert ledger.calls == ["exchange_rates"]


def test_no_row_after_the_last_day_asked_for() -> None:
    """要的最后一天是 2026-11-20 时，只剩 11-18 的那行 1.08，11-21 的两行不给。"""
    listed = ledger_with_euro().exchange_rates(ask("asset-eur", "asset-usd", last=20))

    assert [one.rate for one in listed.rows] == ["1.08"]


@pytest.mark.parametrize(
    ("other", "code"),
    [("asset-gbp", "ASSET_NOT_FOUND"), ("asset-btc", "ASSET_IS_NOT_CURRENCY")],
)
def test_a_money_it_lacks_or_one_that_is_not_cash_is_refused(other: str, code: str) -> None:
    """两种情况报的错不同，信息里都点出 `otherCurrencyAssetId`。
    另一种钱是账本里没有的 `asset-gbp`，报 `ASSET_NOT_FOUND`。
    是币不是现金的 `asset-btc`，报 `ASSET_IS_NOT_CURRENCY`。
    """
    with pytest.raises(LedgerError) as caught:
        ledger_with_euro().exchange_rates(ask("asset-eur", other))

    assert caught.value.code == code
    assert "otherCurrencyAssetId" in caught.value.message
