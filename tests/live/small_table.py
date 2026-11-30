"""这个文件放真模型那一档递给模型的虚构问题，和要它照着答的小表。

问题说一个虚构水果摊今天卖了 3 个苹果、2 个梨，问卖得多的是哪种、卖了几个。
"""

from __future__ import annotations

from ledger_hand.ports import Message, Role

# 递给模型的两句话：先是系统设定，再是用户问的。
QUESTION = (
    Message(Role.SYSTEM, "You answer questions about an invented fruit stall, in JSON."),
    Message(
        Role.USER,
        "Today the invented stall sold 3 apples and 2 pears. "
        "Which fruit sold more, and how many of it were sold?",
    ),
)

# 要模型照着答的小表：只许有 `fruit`（文字）和 `count`（整数）两项，两项都必须有。
SMALL_TABLE: dict[str, object] = {
    "type": "object",
    "properties": {
        "fruit": {"type": "string"},
        "count": {"type": "integer"},
    },
    "required": ["fruit", "count"],
    "additionalProperties": False,
}
