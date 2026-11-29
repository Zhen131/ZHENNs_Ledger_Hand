"""这个文件管一件事：账本算成本时，会不会把这笔买卖的手续费算进去。

账本只在两种情况下把手续费算进成本。
一种是用成交价所用的钱付（到目前都是 USDT），一种是用所买的币付。
用第三种币付（比如买 ETH、手续费付 BNB），账本照常收下这笔买卖。
但这笔手续费不算进成本。这个程序照原话记下这样的买卖，只给一条提醒，不拦着。

手续费是 0 就没有东西被漏掉，所以不会触发提醒。

这个文件不管提醒怎么说，那是别处的事。
没有特别的决定。
"""

from __future__ import annotations

from ledger_hand.core.trade import TradeRecord


def fee_left_out_of_cost(record: TradeRecord) -> bool:
    """这个函数回答：账本算成本时，会不会漏掉 ``record`` 的手续费。

    举例：买 ETH、手续费 0.001 个 BNB → 答 True。
    举例：手续费 0.5 USDT，或者手续费 0 → 答 False。

    手续费大于 0，并且不是用成交价的钱、也不是用所买的币付的，才答 True。
    """
    return record.fee != 0 and record.fee_coin not in (record.quote, record.coin)
