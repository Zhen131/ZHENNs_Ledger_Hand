"""这个文件造一个币在文件里的那张币卡，账本要求买卖用到的每个币都有一张。

账本收一笔买卖，要求文件里也有它的币的条目。付手续费的币也要有，USDT 除外。
条目写币的符号、全名，和它在 Binance 上的市场（账本去那里取市场价）。
还有一个编号和两个记账用的时刻。

卡上的一切都取自币表，从不来自模型。
用户确认过的币，不知道名字和市场，所以名字就用符号，市场留空。

编号和两个时刻在每次导出里都一样。编号由符号造出。
两个时刻是同一个固定时刻，因为本程序不记一个币第一次什么时候用。
时刻要是每次导出都变，同一个币就会看着像变了。
"""

from __future__ import annotations

from datetime import datetime, timezone

from ledger_hand.core.coins import Coin, CoinOrigin
from ledger_hand.core.ledger_limits import QUOTE_CURRENCY
from ledger_hand.export.moments import write_moment

# 每张币卡上的创建时刻和修改时刻，都是这一个。
COIN_CARD_MOMENT = datetime(2026, 10, 4, tzinfo=timezone.utc)

_ID_PREFIX = "asset-hand-"


def coin_card_id(symbol: str) -> str:
    """这个函数返回符号为 symbol 的币的那张币卡的编号。

    举例：符号 BTC → 答 asset-hand-btc。
    符号只由大写字母和数字组成，所以两个符号不会得出同一个编号。
    """
    return f"{_ID_PREFIX}{symbol.lower()}"


def coin_card(coin: Coin) -> dict[str, object]:
    """这个函数返回 coin 的币卡，字段和顺序都照账本的来。"""
    confirmed = coin.origin is CoinOrigin.USER_CONFIRMED
    pair = None if confirmed else coin.binance_pair
    moment = write_moment(COIN_CARD_MOMENT)
    return {
        "id": coin_card_id(coin.symbol),
        "symbol": coin.symbol,
        "name": coin.symbol if confirmed else coin.name,
        "quoteCurrency": QUOTE_CURRENCY,
        "binanceMapping": None if pair is None else _market(coin.symbol, pair),
        "createdAt": moment,
        "updatedAt": moment,
    }


def _market(symbol: str, pair: str) -> dict[str, object]:
    return {
        "provider": "binance",
        "symbol": pair,
        "baseAsset": symbol,
        "quoteAsset": QUOTE_CURRENCY,
    }
