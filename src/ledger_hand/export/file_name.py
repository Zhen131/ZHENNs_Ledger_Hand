"""这个文件管导出 JSON 的文件名。

名字说三件事：哪个程序写的，它只装一部分买卖（incremental），什么时候导出的。
导出时刻用 UTC，精确到秒。
形状学账本自己的备份文件名，备份格式版本号也一样。所以两种文件排在一起也分得出来。

incremental 这个词很要紧。账本现在的导入会用文件里的内容替换整本账。
只含几笔新买卖的文件，绝不能被当成完整备份。
"""

from __future__ import annotations

from datetime import datetime, timezone

from ledger_hand.export.backup import BACKUP_FORMAT_VERSION


def backup_file_name(exported_at: datetime) -> str:
    """这个函数返回导出时刻 exported_at 对应的文件名。

    举例：2026-10-04 10:00:00+02:00 → 答 ledger-hand-incremental-backup-v3-20261004-080000Z.json。

    什么时候出错：exported_at 没有时区偏移，或换成 UTC 后超出年份范围，抛 ValueError。
    """
    if exported_at.utcoffset() is None:
        raise ValueError("the export moment needs a time zone offset")
    try:
        at = exported_at.astimezone(timezone.utc)
    except OverflowError as error:
        raise ValueError(f"{exported_at.isoformat()} cannot be written in UTC") from error
    stamp = f"{at.year:04}{at.month:02}{at.day:02}-{at.hour:02}{at.minute:02}{at.second:02}Z"
    return f"ledger-hand-incremental-backup-v{BACKUP_FORMAT_VERSION}-{stamp}.json"
