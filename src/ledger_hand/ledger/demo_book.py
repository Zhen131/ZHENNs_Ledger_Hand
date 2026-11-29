"""这个文件造演示账本的数据：在虚构账本上再加七个资产和 2026 年 8 月的九笔买入。

助手页面和试跑脚本用它启动 fake ledger。以前的测试和量分仍用 invented_book，它不动。
这里原样拿 invented_book 的资产、买卖和市场价，再加两样：
- 七个资产：SOL、DOT（币），英特尔、可口可乐、苹果、英伟达、百事（股票）。
  它们都不能给买卖标价。
- 8 月 3 日到 24 日的九笔买入（t-12 到 t-20）。
  数量大到秋天说的卖出不会因持仓不够被拒。
  币用 USDT 标价，股票用美元。

百事和 DOT 一笔买卖都没有，用来试「账本列了、却没交易过」的资产。
九笔买入都早于虚构账本的第一笔买卖（2026-09-12），所以原有买卖的先后不变。
SOL、英特尔、可口可乐、苹果、英伟达有靠近 8 月买入的市场价。
ADA、百事、DOT 没有，所以 ADA 的账面盈亏算不出来。
所有数字都是编的。做它是因为虚构账本装不下中文名股票和几个月后的卖出（2026-11-25 定）。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing, TradeFacts
from ledger_hand.core.trade import Side
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import (
    INVENTED_ASSETS,
    INVENTED_MARKET_PRICES,
    INVENTED_TRADES,
    INVENTED_ZONE,
)

_BUDAPEST = ZoneInfo(INVENTED_ZONE)


def _asset(code: str, name: str, kind: AssetKind) -> Asset:
    return Asset(
        id=f"asset-{code.lower()}", code=code, name=name, kind=kind, pricing=Pricing.CANNOT_PRICE
    )


DEMO_ASSETS = (
    *INVENTED_ASSETS,
    _asset("SOL", "Solana", AssetKind.CRYPTO),
    _asset("INTC", "Intel", AssetKind.STOCK),
    _asset("KO", "Coca-Cola", AssetKind.STOCK),
    _asset("AAPL", "Apple", AssetKind.STOCK),
    _asset("NVDA", "NVIDIA", AssetKind.STOCK),
    _asset("PEP", "PepsiCo", AssetKind.STOCK),
    _asset("DOT", "Polkadot", AssetKind.CRYPTO),
)


def _buy(
    day: int,
    clock: tuple[int, int],
    asset: str,
    amounts: tuple[str, str, str],
    quote: str,
    fee: str,
    platform: str,
    raw_text: str,
) -> TradeFacts:
    """这个函数造一笔 2026 年 8 月的编造买入，amounts 依次是数量、成交价、成交金额。"""
    quantity, price, total = (Decimal(amount) for amount in amounts)
    return TradeFacts(
        occurred=datetime(2026, 8, day, *clock, tzinfo=_BUDAPEST),
        side=Side.BUY,
        asset=asset,
        quantity=quantity,
        price=price,
        total=total,
        quote=quote,
        fee=Decimal(fee),
        fee_asset=quote,
        platform=platform,
        note="",
        raw_text=raw_text,
        zone=INVENTED_ZONE,
        date_only=False,
        cost_rate=None,
    )


# 先放九笔买入，从旧到新；再放虚构账本的买卖，从旧到新。
DEMO_TRADES = (
    (
        "t-12",
        _buy(
            3,
            (10, 0),
            "BTC",
            ("1", "58000", "58000"),
            "USDT",
            "58",
            "OKX",
            "8月3号10:00在OKX买了1个BTC，58000 USDT一个，手续费58 USDT",
        ),
    ),
    (
        "t-13",
        _buy(
            5,
            (11, 0),
            "ETH",
            ("10", "2600", "26000"),
            "USDT",
            "26",
            "Binance",
            "Bought 10 ETH at 2600 USDT on Binance, 5 August 11:00, fee 26 USDT.",
        ),
    ),
    (
        "t-14",
        _buy(
            7,
            (12, 0),
            "SOL",
            ("100", "160", "16000"),
            "USDT",
            "16",
            "Binance",
            "8月7号12:00在币安买了100个SOL，160 USDT一个，手续费16 USDT",
        ),
    ),
    (
        "t-15",
        _buy(
            10,
            (13, 0),
            "ADA",
            ("20000", "0.38", "7600"),
            "USDT",
            "7.6",
            "OKX",
            "8月10号13:00在OKX买了20000个ADA，均价0.38，手续费7.6 USDT",
        ),
    ),
    (
        "t-16",
        _buy(
            12,
            (15, 40),
            "MSFT",
            ("50", "405", "20250"),
            "USD",
            "1",
            "Broker",
            "Bought 50 MSFT at 405 USD a share, 12 August 15:40, fee 1 USD.",
        ),
    ),
    (
        "t-17",
        _buy(
            14,
            (16, 0),
            "INTC",
            ("50", "22", "1100"),
            "USD",
            "1",
            "Broker",
            "8月14号16:00买了50股INTC，22美元一股，手续费1美元",
        ),
    ),
    (
        "t-18",
        _buy(
            18,
            (16, 10),
            "KO",
            ("50", "70", "3500"),
            "USD",
            "1",
            "Broker",
            "8月18号16:10买了50股KO，70美元一股，手续费1美元",
        ),
    ),
    (
        "t-19",
        _buy(
            20,
            (16, 20),
            "AAPL",
            ("50", "225", "11250"),
            "USD",
            "1",
            "Broker",
            "Bought 50 AAPL at 225 USD a share, 20 August 16:20, fee 1 USD.",
        ),
    ),
    (
        "t-20",
        _buy(
            24,
            (16, 30),
            "NVDA",
            ("50", "120", "6000"),
            "USD",
            "1",
            "Broker",
            "8月24号16:30买了50股NVDA，120美元一股，手续费1美元",
        ),
    ),
    *INVENTED_TRADES,
)

# 虚构账本的市场价，再加五个靠近各资产 8 月买入价的。
# 这样说出的成交价在那个水平上，就不会被当成离谱。
# ADA、百事、DOT 故意没有。
# 一个有持仓却没市场价的资产，加两个从没交易过的资产。
# （2026-11-25 定，数字都是编的。）
DEMO_MARKET_PRICES = {
    **INVENTED_MARKET_PRICES,
    ("SOL", "USDT"): Decimal("150"),
    ("INTC", "USD"): Decimal("24"),
    ("KO", "USD"): Decimal("70"),
    ("AAPL", "USD"): Decimal("230"),
    ("NVDA", "USD"): Decimal("130"),
}


def demo_ledger() -> FakeLedger:
    """这个函数造一本新的演示账本，装着这本书的资产、买卖和市场价。"""
    return FakeLedger(assets=DEMO_ASSETS, trades=DEMO_TRADES, prices=DEMO_MARKET_PRICES)
