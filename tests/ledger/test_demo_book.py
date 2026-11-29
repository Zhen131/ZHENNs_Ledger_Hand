"""这个文件测「演示账本的数据」：虚构账本再加七个资产和 2026 年 8 月的九笔买入。
它存在是为了防三种出错。
一是虚构账本的原有数据被改动，二是新加的买入排到了原有买卖后面。
三是演示账本里的资产、持仓、买卖笔数和约定的对不上。
这个文件里没有一条测试会去碰模型。
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.core.ledger_records import AssetKind, TradeFilter
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_TRADES, demo_ledger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS, INVENTED_TRADES


def test_the_demo_book_holds_the_invented_book_whole_and_then_its_own() -> None:
    """演示账本的资产清单以虚构账本的资产开头，买卖清单以虚构账本的买卖结尾。
    新加的七个资产依次是 SOL、INTC、KO、AAPL、NVDA、PEP、DOT；新加的九笔买入是 t-12 到 t-20。
    """
    assert DEMO_ASSETS[: len(INVENTED_ASSETS)] == INVENTED_ASSETS
    assert DEMO_TRADES[-len(INVENTED_TRADES) :] == INVENTED_TRADES
    assert [asset.code for asset in DEMO_ASSETS[len(INVENTED_ASSETS) :]] == [
        "SOL",
        "INTC",
        "KO",
        "AAPL",
        "NVDA",
        "PEP",
        "DOT",
    ]
    assert [key for key, _ in DEMO_TRADES[:9]] == [f"t-{number}" for number in range(12, 21)]


def test_the_new_assets_have_their_names_and_kinds() -> None:
    """新加的七个资产，名字和种类对得上：SOL、DOT 是币，INTC、KO、AAPL、NVDA、PEP 是股票。"""
    new = {asset.code: (asset.name, asset.kind) for asset in DEMO_ASSETS[len(INVENTED_ASSETS) :]}

    assert new == {
        "SOL": ("Solana", AssetKind.CRYPTO),
        "INTC": ("Intel", AssetKind.STOCK),
        "KO": ("Coca-Cola", AssetKind.STOCK),
        "AAPL": ("Apple", AssetKind.STOCK),
        "NVDA": ("NVIDIA", AssetKind.STOCK),
        "PEP": ("PepsiCo", AssetKind.STOCK),
        "DOT": ("Polkadot", AssetKind.CRYPTO),
    }


def test_every_new_buy_falls_before_the_invented_books_first_trade() -> None:
    """新加的九笔买入，每一笔都早于虚构账本最早的那笔买卖，所以原有买卖的先后不变。"""
    first = min(facts.occurred for _, facts in INVENTED_TRADES)

    assert all(facts.occurred < first for _, facts in DEMO_TRADES[:9])


def test_pepsico_and_polkadot_have_no_trade() -> None:
    """百事（PEP）和 DOT 是列在账本里的资产，但一笔买卖也没有。"""
    traded = {facts.asset for _, facts in DEMO_TRADES}

    assert "PEP" not in traded
    assert "DOT" not in traded


def test_the_holdings_are_the_nine_assets_traded() -> None:
    """演示账本的持仓有九个资产，数量依次是 AAPL 50、ADA 20939.06、BTC 1.0174765、
    ETH 10.41995、INTC 50、KO 50、MSFT 52、NVDA 50、SOL 100。
    """
    held = {position.asset: position.quantity for position in demo_ledger().positions()}

    assert held == {
        "AAPL": Decimal("50"),
        "ADA": Decimal("20939.06"),
        "BTC": Decimal("1.0174765"),
        "ETH": Decimal("10.41995"),
        "INTC": Decimal("50"),
        "KO": Decimal("50"),
        "MSFT": Decimal("52"),
        "NVDA": Decimal("50"),
        "SOL": Decimal("100"),
    }


def test_the_ledger_lists_thirteen_assets_and_twenty_trades() -> None:
    """演示账本列出 13 个资产、20 笔买卖。"""
    ledger = demo_ledger()

    assert len(ledger.list_assets()) == 13
    assert len(ledger.list_trades(TradeFilter()).trades) == 20
