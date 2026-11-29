"""这个文件造一张只给测试用的资产表。
表里有两种能用来计价的钱，一种不能，外加几个币和一只股票。
它不是程序自带的那张表，程序里没有哪里用它。
它存在是为了现在就测：程序拿到别的资产表时怎么办。
USDT 和 USD 都是买卖可以用来计价的钱，「刀」两个都指。EUR 是买卖不能用来计价的钱。
资产有比特币、以太坊和一只编出来的股票（微软）。表里没有的资产不能记。「股」「share」「shares」
可以跟在数字后面。
这里定义的名字：`TWO_MONEYS`、`USDT`、`USD`、`EUR`。
"""

from __future__ import annotations

from ledger_hand.core.assets import AssetTable, Money, MoneyUse, UnknownAssets
from ledger_hand.core.coins import Coin, CoinTable

USDT = Money("USDT", ("U", "泰达币", "刀"), MoneyUse.CAN_PRICE)
USD = Money("USD", ("美元", "$", "刀"), MoneyUse.CAN_PRICE)
EUR = Money("EUR", ("欧元",), MoneyUse.CANNOT_PRICE)

TWO_MONEYS = AssetTable(
    coins=CoinTable(
        (
            Coin("BTC", "Bitcoin", None, ("比特币",)),
            Coin("ETH", "Ethereum", None, ("以太坊",)),
            Coin("MSFT", "Microsoft", None, ("微软",)),
        )
    ),
    moneys=(USDT, USD, EUR),
    unknown=UnknownAssets.REFUSE,
    extra_units=("股", "share", "shares"),
)
