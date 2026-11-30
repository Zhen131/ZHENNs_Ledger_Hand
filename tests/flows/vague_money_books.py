"""这个文件造「含糊的钱词」那组测试用的几本假账，资产、买卖和数都是编的。
测试不靠编出来的账和演示账本，那两本改了也不受影响。DOT（币）、PEP（股票）完全没有买卖。
- `jia`：USDT、USD 能定价；ETH、ADA 上次用 USDT 买，MSFT 用 USD 买，没有欧元。
  BTC 第一天用 USD 买，第二天用 USDT 买。
- `yi`：`jia` 加能定价的欧元，KO 上次用欧元买。`bing`：`jia` 里 USD 不再能定价。
- `ding`：每次要买卖清单都失败。`wu`：`jia` 加 SOL，同一天先用 USDT、再用 USD 买。
- `ji`：`jia` 去掉 USD 和用过 USD 的买卖。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.ledger_records import (
    Asset,
    AssetKind,
    Pricing,
    TradeFacts,
    TradeFilter,
    TradeList,
)
from ledger_hand.core.trade import Side
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind

_BUDAPEST = ZoneInfo(INVENTED_ZONE)


def asset(code: str, kind: AssetKind, pricing: Pricing = Pricing.CANNOT_PRICE) -> Asset:
    """这个函数造一个叫 `code` 的资产，种类是 `kind`；默认不能拿来给买卖定价。"""
    return Asset(id=f"asset-{code.lower()}", code=code, name=code, kind=kind, pricing=pricing)


def bought(asset_code: str, quote: str, when: tuple[int, int, int, int, int]) -> TradeFacts:
    """这个函数造一笔买入：在 `when` 那一刻，用 `quote` 这种钱按 10 买 1 个 `asset_code`。
    没有手续费。
    """
    return TradeFacts(
        occurred=datetime(*when, tzinfo=_BUDAPEST),
        side=Side.BUY,
        asset=asset_code,
        quantity=Decimal(1),
        price=Decimal(10),
        total=Decimal(10),
        quote=quote,
        fee=Decimal(0),
        fee_asset=quote,
        platform="",
        note="",
        raw_text=None,
        zone=INVENTED_ZONE,
        date_only=False,
        cost_rate=None,
    )


USDT = asset("USDT", AssetKind.CASH, Pricing.CAN_PRICE)
USD = asset("USD", AssetKind.CASH, Pricing.CAN_PRICE)
EUR = asset("EUR", AssetKind.CASH, Pricing.CAN_PRICE)
JIA_ASSETS = (
    USDT,
    USD,
    asset("BTC", AssetKind.CRYPTO),
    asset("ETH", AssetKind.CRYPTO),
    asset("ADA", AssetKind.CRYPTO),
    asset("DOT", AssetKind.CRYPTO),
    asset("MSFT", AssetKind.STOCK),
    asset("PEP", AssetKind.STOCK),
)
JIA_TRADES = (
    ("t-btc-usd", bought("BTC", "USD", (2026, 8, 1, 10, 0))),
    ("t-btc-usdt", bought("BTC", "USDT", (2026, 8, 2, 10, 0))),
    ("t-eth", bought("ETH", "USDT", (2026, 8, 3, 10, 0))),
    ("t-ada", bought("ADA", "USDT", (2026, 8, 4, 10, 0))),
    ("t-msft", bought("MSFT", "USD", (2026, 8, 5, 16, 0))),
)


def jia() -> FakeLedger:
    """这个函数造上面说的 `jia` 那本账。"""
    return FakeLedger(assets=JIA_ASSETS, trades=JIA_TRADES)


def yi() -> FakeLedger:
    """这个函数造上面说的 `yi` 那本账。"""
    assets = (*JIA_ASSETS, EUR, asset("KO", AssetKind.STOCK))
    trades = (*JIA_TRADES, ("t-ko", bought("KO", "EUR", (2026, 8, 6, 16, 0))))
    return FakeLedger(assets=assets, trades=trades)


def bing() -> FakeLedger:
    """这个函数造上面说的 `bing` 那本账。"""
    assets = tuple(
        dataclasses.replace(one, pricing=Pricing.CANNOT_PRICE) if one.code == "USD" else one
        for one in JIA_ASSETS
    )
    return FakeLedger(assets=assets, trades=JIA_TRADES)


class FailingTrades(FakeLedger):
    """这个类是一本买卖清单永远要不到的假账，`ding` 用它装 `jia` 的资产和买卖。"""

    def list_trades(self, trade_filter: TradeFilter) -> TradeList:
        """这个方法记下被问了一次买卖清单，然后抛出账本连不上的错误。"""
        self.calls.append("list_trades")
        raise LedgerError(LedgerErrorKind.UNREACHABLE, "unreachable", "No ledger answered.")


def ding() -> FakeLedger:
    """这个函数造上面说的 `ding` 那本账。"""
    return FailingTrades(assets=JIA_ASSETS, trades=JIA_TRADES)


def wu() -> FakeLedger:
    """这个函数造上面说的 `wu` 那本账。"""
    assets = (*JIA_ASSETS, asset("SOL", AssetKind.CRYPTO))
    trades = (
        *JIA_TRADES,
        ("t-sol-morning", bought("SOL", "USDT", (2026, 8, 7, 9, 0))),
        ("t-sol-afternoon", bought("SOL", "USD", (2026, 8, 7, 15, 0))),
    )
    return FakeLedger(assets=assets, trades=trades)


def ji() -> FakeLedger:
    """这个函数造上面说的 `ji` 那本账。"""
    assets = tuple(one for one in JIA_ASSETS if one.code != "USD")
    trades = tuple(pair for pair in JIA_TRADES if pair[1].quote != "USD")
    return FakeLedger(assets=assets, trades=trades)
