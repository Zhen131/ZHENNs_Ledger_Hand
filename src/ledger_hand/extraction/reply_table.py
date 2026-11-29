"""这个文件管一件事：模型要填的那张表，一笔买卖一行，每格是从原话抄的片段。

表故意做平：一个行的列表，每行每个字段一格，每格都是一段文字。
小模型在套得更深的表里容易迷路，字段名朴素比聪明更帮得上它们。
除了 side，每格是从原话抄的片段，原话没说就留空。
side 是选的不是抄的，只能是 buy、sell 或空。

REPLY_TABLE 是这张表写成的 JSON schema，随每次调用发给模型，让模型服务器把回答限在里面。
reply_parser.py 按同一批字段读回答。
没有特别的决定。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping

from ledger_hand.core.trade import Side


class Field(enum.Enum):
    """这个类列出一行里的各个格子，值就是这个字段在表里的名字。"""

    SIDE = "side"
    COIN = "coin"
    QUANTITY = "quantity"
    PRICE = "price"
    TOTAL = "total"
    PRICE_CURRENCY = "price_currency"
    FEE = "fee"
    FEE_CURRENCY = "fee_currency"
    TIME = "time"
    PLATFORM = "platform"
    OPINION = "opinion"


# 格子里是从原话抄的片段的那些字段，按表里的顺序。
COPIED_FIELDS: tuple[Field, ...] = tuple(field for field in Field if field is not Field.SIDE)

# side 格里能写什么，每个词是什么意思。空字符串表示原话没说。
SIDE_WORDS: Mapping[str, Side | None] = {"buy": Side.BUY, "sell": Side.SELL, "": None}

# 回答对象里唯一的键，它的值是行的列表。
TRADES_KEY = "trades"


def _row_schema() -> dict[str, object]:
    properties: dict[str, object] = {
        field.value: {"type": "string"} for field in Field if field is not Field.SIDE
    }
    properties[Field.SIDE.value] = {"type": "string", "enum": list(SIDE_WORDS)}
    ordered = {field.value: properties[field.value] for field in Field}
    return {
        "type": "object",
        "properties": ordered,
        "required": [field.value for field in Field],
        "additionalProperties": False,
    }


REPLY_TABLE: Mapping[str, object] = {
    "type": "object",
    "properties": {TRADES_KEY: {"type": "array", "items": _row_schema()}},
    "required": [TRADES_KEY],
    "additionalProperties": False,
}
