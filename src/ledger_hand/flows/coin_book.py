"""这个文件管一件事：人确认过的币，在小账和币表之间怎么来回。

记账时人确认的币，本次运行内算已知（在 recording 里）。
只有和一笔保存的买卖一起，它才被长期留下。买的币或付手续费的币都算。
为一笔后来被去掉的买卖确认的币，不留。
之后记账和导出都用内置币表，再加上留下的币。

这个文件不管币表本身，那是 core.coins 的事。
没有特别的决定。
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from ledger_hand.core.book import ConfirmedCoin
from ledger_hand.core.coins import CoinOrigin, CoinTable
from ledger_hand.core.ledger_limits import QUOTE_CURRENCY
from ledger_hand.core.trade import TradeRecord


def with_confirmed_coins(coins: CoinTable, confirmed: Iterable[ConfirmedCoin]) -> CoinTable:
    """这个函数返回一张币表：在 coins 之上，再认识 confirmed 里的每个币。

    已经认识的币不会被改。
    """
    for coin in confirmed:
        coins = coins.with_confirmed(coin.symbol)
    return coins


def coins_to_keep(
    records: Iterable[TradeRecord], coins: CoinTable, at: datetime
) -> tuple[ConfirmedCoin, ...]:
    """这个函数找出 records 用到的、人确认过的币，按代号排好，确认时间都记成 at。

    买的币和手续费用的币都算，手续费用计价货币的不算。
    """
    used = set()
    for record in records:
        used.add(record.coin)
        if record.fee_coin != QUOTE_CURRENCY:
            used.add(record.fee_coin)
    kept = []
    for symbol in sorted(used):
        coin = coins.find(symbol)
        if coin is not None and coin.symbol == symbol and coin.origin is CoinOrigin.USER_CONFIRMED:
            kept.append(ConfirmedCoin(symbol=symbol, confirmed_at=at))
    return tuple(kept)
