"""这个文件造一本带现金的演示账本：演示账本再加上 USDT 和美元的期初金额。

助手页面和试跑脚本都用它启动 fake ledger（2026-11-26 定）。
这样问「我还有多少USDT」时，助手有现金余额可以摆出来。

它就是 demo_book 里的资产、买卖和市场价，外加一个查现金余额的工具。
每笔期初金额都会被演示账本的每一笔买卖增减（FakeLedger、opening_cash）。
所以在演示里存一笔买卖，下次问余额就能看到变化。

这个文件不改 demo_book.py：那个文件逐字节不动，有一个考试测试钉着它。
demo_book 里的 demo_ledger 仍造不带现金工具的账本，以前写的测试都靠它。

期初金额是编的，大到余额不会跌破 0。
光 8 月的买入就要花约 107708 USDT 和 42105 美元。
全部买卖做完，约剩 140080.19 USDT 和 17093.94 美元。
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_MARKET_PRICES, DEMO_TRADES
from ledger_hand.ledger.fake_ledger import FakeLedger

# 演示账本开始时手里有的现金，早于第一笔买卖。
DEMO_OPENING_CASH = {
    "USDT": Decimal("250000"),
    "USD": Decimal("60000"),
}


def demo_ledger_with_cash() -> FakeLedger:
    """这个函数造一本新的演示账本，里面是演示账本数据，并带现金余额工具。"""
    return FakeLedger(
        assets=DEMO_ASSETS,
        trades=DEMO_TRADES,
        prices=DEMO_MARKET_PRICES,
        opening_cash=DEMO_OPENING_CASH,
    )
