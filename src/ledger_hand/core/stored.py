"""这个文件管一件事：一笔存下来的买卖，是记录加上编号和两个时刻。

``StoredTrade`` 就是存过的 ``TradeRecord``。存的时候多出三样东西：
编号、创建的时刻、最后改动的时刻。三样都由存的人传进来。
这里不编编号，也不读时钟。

两个时刻都必须带时区偏移，换成 UTC 后要落在公元 1 年到 9999 年之间。
改动时刻不能早于创建时刻。比较时按绝对时刻比，不管它们各用哪个时区。

编号合不合账本的要求，这个文件不管。
要求是长度、首尾有没有空白、同一个文件里有没有重号。
由写文件的地方判断，因为账本的规矩和文件里所有编号都在那里。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from ledger_hand.core.trade import TradeRecord


@dataclass(frozen=True, kw_only=True)
class StoredTrade:
    """存下来的一笔买卖：编号、记录、创建时刻和最后改动时刻。

    什么时候出错：编号不是文字、record 不是 TradeRecord，抛 TypeError。
    时刻缺时区偏移、超出 UTC 能表示的年份，或者改动早于创建，抛 ValueError。
    """

    id: str
    record: TradeRecord
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.id, str):
            raise TypeError(f"an identifier is text, not {type(self.id).__name__}")
        if not isinstance(self.record, TradeRecord):
            raise TypeError(f"a stored trade holds a TradeRecord, not {type(self.record).__name__}")
        created = _in_utc("created_at", self.created_at)
        updated = _in_utc("updated_at", self.updated_at)
        # 换成 UTC 再比。同一个时区对象的两个时刻会按墙上时间比，
        # 拨回时钟那一小时重复出现，会比错。
        if updated < created:
            raise ValueError("a trade cannot have been changed before it was created")


def _in_utc(name: str, moment: object) -> datetime:
    """这个函数把 ``moment`` 换成 UTC 时刻。

    什么时候出错：不是 datetime，抛 TypeError。没有时区偏移，
    或者换成 UTC 后超出 UTC 能表示的年份，抛 ValueError。
    """
    if not isinstance(moment, datetime):
        raise TypeError(f"{name} must be a datetime, not {type(moment).__name__}")
    if moment.utcoffset() is None:
        raise ValueError(f"{name} must carry a time zone offset")
    try:
        return moment.astimezone(timezone.utc)
    except OverflowError as error:
        # 出错的是 UTC 以东的第 1 年头几小时，或者 UTC 以西的第 9999 年最后几小时。
        raise ValueError(f"{name} falls outside the years UTC can hold") from error
