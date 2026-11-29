"""这个文件造一笔存下的买卖在文件里的条目：账本里一笔买卖的各个字段。

只写这里列出的字段，账本不认的字段它会拒。
它认识却从不写的有三个：两个排序键和一条手续费规则，那是账本自己记录的东西。

- 数字用 core.numbers.write_number 写：精确、是文字、不带指数。
- 买卖的时间用 core.timeparse.write_time 写：日期，或带秒和偏移的时刻，
  再配上时区名和精度。
- 建立和修改的时刻写成 UTC，精确到秒。买卖一律用 USDT 标价。
- 平台和备注没有或为空时整个不写：账本会拒空的平台，空备注也说明不了什么。

买卖对不对，在它变成记录之前就定了，这里不再检查。
"""

from __future__ import annotations

from ledger_hand.core.ledger_limits import QUOTE_CURRENCY
from ledger_hand.core.numbers import write_number
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.timeparse import write_time
from ledger_hand.export.moments import write_moment


def trade_entry(trade: StoredTrade) -> dict[str, object]:
    """这个函数返回 trade 的账本字段，字段和顺序都照账本的来。"""
    record = trade.record
    entry: dict[str, object] = {
        "id": trade.id,
        "occurredAt": write_time(record.occurred),
        "occurredTimeZone": record.occurred.time_zone,
        "timePrecision": record.occurred.precision.value,
        "type": record.side.value,
        "assetSymbol": record.coin,
        "quantity": write_number(record.quantity),
        "price": write_number(record.price),
        "totalValue": write_number(record.total),
        "currency": QUOTE_CURRENCY,
        "fee": write_number(record.fee),
        "feeCurrency": record.fee_coin,
    }
    if record.platform:
        entry["platform"] = record.platform
    if record.note:
        entry["note"] = record.note
    entry["rawText"] = record.raw_text
    entry["createdAt"] = write_moment(trade.created_at)
    entry["updatedAt"] = write_moment(trade.updated_at)
    return entry
