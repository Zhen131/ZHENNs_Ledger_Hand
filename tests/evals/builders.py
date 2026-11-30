"""这个文件是量分工具测试共用的小帮手。它造出编出来的句子、标准答案里的买卖和买卖草稿。

这里的句子全是编的。标准答案的买卖按考题集文件的写法给出。
所以用到它们的测试，也顺带走了一遍考题集文件的读取程序。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from evals.gold import Sentence, Split, sentences_from_json
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft
from ledger_hand.extraction.reply_table import Field

ZONE = "Europe/Budapest"
NOW = "2026-10-05T21:30:00+02:00"


def sentence(text: str, *trades: dict[str, object], name: str = "t1") -> Sentence:
    """造出调试考题集里一条要判分的句子。标准答案是传进来的几笔买卖，写法同考题集文件。"""
    data = {
        "id": name,
        "text": text,
        "now": NOW,
        "zone": ZONE,
        "language": "zh",
        "group": "scored",
        "trades": list(trades),
    }
    return sentences_from_json([data], Split.DEBUG)[0]


def on_day(day: date) -> OccurredTime:
    """造出只精确到日的成交时间，时区是 `ZONE`。"""
    return OccurredTime(day, TimePrecision.DAY, ZONE)


def at_minute(moment: datetime) -> OccurredTime:
    """造出精确到分钟的成交时间，把传进来的时刻当作 `ZONE` 时区的时刻。"""
    return OccurredTime(moment.replace(tzinfo=ZoneInfo(ZONE)), TimePrecision.MINUTE, ZONE)


def draft(raw_text: str = "", **fields: object) -> TradeDraft:
    """造出一笔买卖草稿，字段名用回话表格的列名；数量、成交价、成交金额、手续费可以写成文字。"""
    names = {
        "side": "side",
        "coin": "coin",
        "quantity": "quantity",
        "price": "price",
        "total": "total",
        "price_currency": "quote",
        "fee": "fee",
        "fee_currency": "fee_coin",
        "time": "occurred",
        "platform": "platform",
        "opinion": "note",
    }
    values: dict[str, object] = {"raw_text": raw_text or None}
    for name, value in fields.items():
        Field(name)
        if name in ("quantity", "price", "total", "fee") and isinstance(value, str):
            value = Decimal(value)
        if name == "side" and isinstance(value, str):
            value = Side(value)
        values[names[name]] = value
    return TradeDraft(**values)  # type: ignore[arg-type]
