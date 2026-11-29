"""这个文件造一本只用 USDT 给买卖标价的假账本，给别处的测试用。

虚构的账本里，买卖可以用 USDT 标价，也可以用美元标价。
有的记账测试，句子里只写了数目、没写是哪种钱，那是只有 USDT 时写的。
现在两种钱都有，助手会反问是哪一种，那样的测试就要改用这本账。
这本账的资产和买卖都一样，只是美元不再用来给买卖标价。
什么都没删，所以买卖的笔数、用美元买的股票，都和原来一样。
"""

from __future__ import annotations

import dataclasses

from ledger_hand.core.ledger_records import Pricing
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ASSETS

USDT_ONLY_ASSETS = tuple(
    dataclasses.replace(asset, pricing=Pricing.CANNOT_PRICE) if asset.code == "USD" else asset
    for asset in INVENTED_ASSETS
)


def usdt_only_ledger() -> FakeLedger:
    """这个函数造一个假账本：装虚构的账，美元不再用来给买卖标价。"""
    return FakeLedger(assets=USDT_ONLY_ASSETS)
