"""这个文件把记账用的时刻，写成账本写它们的样子。

文件里有三个时刻不是买卖发生的时间：条目建立时、最后修改时、文件导出时。
账本把它们写成 UTC，日期和时间之间一个 T，末尾一个 Z。
本程序只写到整秒，不足一秒的丢掉，这样同一个时刻每次写出来都一样。

买卖发生的时间不在这里写，那是 core.timeparse.write_time 的事。
它保留买卖自己的时区偏移，也可以只有日期。
"""

from __future__ import annotations

from datetime import datetime, timezone


def write_moment(moment: datetime) -> str:
    """这个函数把 moment 写成 UTC 文字，精确到秒。

    举例：2026-10-04 09:41:00.789+02:00 → 答 2026-10-04T07:41:00Z。

    什么时候出错：moment 没有时区偏移，抛 ValueError，因为它指哪一刻会随机器而变。
    换成 UTC 后落在 1 到 9999 年以外，也抛 ValueError。
    """
    if moment.utcoffset() is None:
        raise ValueError("a moment needs a time zone offset")
    try:
        in_utc = moment.astimezone(timezone.utc)
    except OverflowError as error:
        raise ValueError(f"{moment.isoformat()} cannot be written in UTC") from error
    return f"{in_utc.replace(microsecond=0, tzinfo=None).isoformat()}Z"
