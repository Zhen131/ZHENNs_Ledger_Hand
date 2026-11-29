"""这个文件造一本带欧元的演示账本：现金、欧元，以及每个资产自己用哪种钱标价。

助手页面和试跑脚本用它启动 fake ledger（2026-11-26 定）。
这样「花了128欧元买了2股KO」可以按真账本的做法演示：用欧元付钱，买美元标价的股票。

它在 demo_cash 的演示账本上加三样，买卖和市场价不变：
- 一种欧元（asset-eur、EUR），买卖可以用它付钱，排在所有资产之后。
- 自有的七个资产各自用哪种钱标价：SOL、DOT 用 USDT，另五个股票用美元。
  借自 invented_book 的四个（BTC、ETH、ADA、MSFT）不写，所以「花欧元买微软」仍会追问。
- 编的 5000 欧元期初现金。

demo_book.py 逐字节不动（有考试测试钉着）。
演示账本里没有用欧元付的买卖，所以只用 demo_ledger_with_euro 时，汇率没有前例可比。
demo_ledger_with_euro_rates 再加两条编的欧元和美元汇率（2026-11-27 定）。
这时算出的汇率改成和账本里的比。
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from ledger_hand.core.ledger_rate import RateRow
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_MARKET_PRICES, DEMO_TRADES
from ledger_hand.ledger.demo_cash import DEMO_OPENING_CASH
from ledger_hand.ledger.fake_ledger import FakeLedger

# 这种钱是用户在账本里自己加的，做法和账本加钱一样（73C1）。
EURO = Asset(
    id="asset-eur",
    code="EUR",
    name="Euro",
    kind=AssetKind.CASH,
    pricing=Pricing.CAN_PRICE,
)

# 演示账本自有的七个资产，各自用哪种钱标价。
DEMO_PRICED_IN = {
    "SOL": "USDT",
    "DOT": "USDT",
    "INTC": "USD",
    "KO": "USD",
    "AAPL": "USD",
    "NVDA": "USD",
    "PEP": "USD",
}

DEMO_EURO_ASSETS = (
    *(
        dataclasses.replace(asset, price_currency=DEMO_PRICED_IN[asset.code])
        if asset.code in DEMO_PRICED_IN
        else asset
        for asset in DEMO_ASSETS
    ),
    EURO,
)

# 演示账本的期初现金，再加编的 5000 欧元。
DEMO_EURO_OPENING_CASH = {**DEMO_OPENING_CASH, "EUR": Decimal("5000")}


# 两条编的欧元和美元汇率，都不晚于演示账本的「现在」（2026-11-24）。
# 一条手填：1 EUR = 1.08 USD。
# 一条是账本从 frankfurter 抓的反方向汇率：1 USD = 0.93 EUR。
# 「花了128欧元买了2股KO，一股69.5美元」算出 1.0859375，
# 和两条都差约 1%，所以不标记。
DEMO_EURO_RATES = (
    RateRow(
        base_id="asset-usd",
        base_code="USD",
        quote_id="asset-eur",
        quote_code="EUR",
        rate="0.93",
        rate_date="2026-11-21",
        source="online",
        online_source="frankfurter",
    ),
    RateRow(
        base_id="asset-eur",
        base_code="EUR",
        quote_id="asset-usd",
        quote_code="USD",
        rate="1.08",
        rate_date="2026-11-20",
        source="manual",
        online_source=None,
    ),
)


def demo_ledger_with_euro_rates() -> FakeLedger:
    """这个函数造带欧元的演示账本，再加牌和编的汇率清单。

    助手页面和试跑脚本用它。
    """
    return demo_ledger_with_euro().taking_cards().listing_rates(DEMO_EURO_RATES)


def demo_ledger_with_euro() -> FakeLedger:
    """这个函数造一本新的演示账本，含演示数据、欧元和各资产自己的标价货币，并带现金。"""
    return FakeLedger(
        assets=DEMO_EURO_ASSETS,
        trades=DEMO_TRADES,
        prices=DEMO_MARKET_PRICES,
        opening_cash=DEMO_EURO_OPENING_CASH,
    )
