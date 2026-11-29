"""这个文件管两件事：说哪些格是空的，以及一个数字和货币怎么连着说。

回复里、助手页每笔买卖的牌上、已送出买卖的表里、试跑脚本里都要说这两件事。
以前每处自己拼，现在都从这里取，不会各说各的。
账本自己的格名（occurredDate、fee、feeAssetId 等）仍然是数据里的名字。
只有对人说的话才经过这里。

这个文件只读传进来的参数，也不画任何东西。数字进来时已经是调用方写好的样子。
这是 2026-11-27 产品负责人走查时发现的：账本的格名和「none none」直接露给了人。
每个格怎么说，由 2026-11-28 那次修正的合同定下。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

# 空格的说法，一处只说一次。
EMPTY_CELL = "none"

# 每个格按账本的格名，换成牌上那一行用的词。
# 比如「the fee's money」就是牌上手续费那一行的货币。
CELL_WORDS: Mapping[str, str] = MappingProxyType(
    {
        "occurredDate": "the day",
        "occurredTime": "the time of day",
        "occurredTimeZone": "the time zone",
        "type": "the side",
        "assetId": "the asset",
        "quantity": "the quantity",
        "price": "the price",
        "totalValue": "the total",
        "quoteAssetId": "the money used",
        "fee": "the fee",
        "feeAssetId": "the fee's money",
        "costRate": "the rate",
        "platform": "the platform",
        "note": "the note",
    }
)


def cell_names(names: Sequence[str]) -> str:
    """这个函数把账本的一串格名说成一句话，最后一个前面连「and」。

    举例：("fee", "feeAssetId") → 答 "the fee and the fee's money"。
    举例：("occurredDate", "quantity", "fee") → 答 "the day, the quantity and the fee"。

    不在 CELL_WORDS 里的格名（账本以后可能加的）原样说出来。
    """
    said = [CELL_WORDS.get(name, name) for name in names]
    if len(said) < 2:
        return "".join(said)
    return f"{', '.join(said[:-1])} and {said[-1]}"


def with_money(figure: str | None, money: str | None) -> str:
    """这个函数把一个数字和它的货币连起来说，两个都可以是空的。

    举例："2,650" 和 "USDT" → 答 "2,650 USDT"。
    举例：两个都空 → 答 "none"，所以不会说成 "none none"。
    举例："1" 配空货币 → 答 "1 (money: none)"。空数字配 "USD" → 答 "none (USD)"。
    """
    if figure is None and not money:
        return EMPTY_CELL
    if figure is None:
        return f"{EMPTY_CELL} ({money})"
    if not money:
        return f"{figure} (money: {EMPTY_CELL})"
    return f"{figure} {money}"
