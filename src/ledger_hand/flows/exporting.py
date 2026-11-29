"""这个文件管一件事：把小账里没导出过的买卖，写成一个账本能导入的导出 JSON。

这个文件不管导出 JSON 的内容怎么拼，那是 export.backup 的事。
一个决定：先写文件，写成了才给买卖打「已导出」标记。
文件和小账没法一步一起改。标记失败了，文件在、买卖没标记，下次导出会再写一遍，人看得出来。
反过来，标了记号却没有文件，买卖就丢了。上面的顺序排除了这种可能。

做法依次是四步：
1. 从小账读没导出的买卖，一笔也没有就什么都不写。
2. 用 export.backup.export_backup 拼文件文字，币表带上人确认并保存过的币。
3. 写进 export.file_name 起名、名字里带 incremental 的新文件（export_file）。
4. 文件写成之后，才把这些买卖标成已导出，时刻是导出那一刻。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ledger_hand import __version__
from ledger_hand.core.book import ExportMark, Listing
from ledger_hand.core.coins import BUILT_IN_TABLE, CoinTable
from ledger_hand.core.zones import is_zone_name, zone_named
from ledger_hand.export.backup import ExportIssue, ExportRefused, export_backup
from ledger_hand.export.file_name import backup_file_name
from ledger_hand.flows.coin_book import with_confirmed_coins
from ledger_hand.flows.export_file import NotWritten, WriteProblem, write_new_file
from ledger_hand.ports import StorageError, StoragePort

# 导出 JSON 里记下的程序名，旁边是版本号。
APP_NAME = "ledger-hand"


class ExportResult(enum.Enum):
    """一次导出怎么收场，枚举的值就是那句话。"""

    EXPORTED = "the file was written and its trades are marked as exported"
    NOTHING_NEW = "there is nothing new to export; no file was written"
    REFUSED = "the trades cannot be exported as they are; no file was written"
    NOT_WRITTEN = "the file could not be written; nothing was marked"
    NOT_MARKED = (
        "the file was written, but its trades could not be marked as exported; "
        "the next export will write them again"
    )


@dataclass(frozen=True)
class ExportOutcome:
    """一次导出怎么收场，以及随之带出的东西。

    path 是写出的文件（EXPORTED、NOT_MARKED 时有），identifiers 是文件里的买卖编号。
    issues 是被拒绝的每一条原因。problem 和 detail 说明文件为什么没写成。
    error 是打标记失败时小账的失败。
    """

    result: ExportResult
    path: Path | None = None
    identifiers: tuple[str, ...] = ()
    issues: tuple[ExportIssue, ...] = ()
    problem: WriteProblem | None = None
    detail: str | None = None
    error: StorageError | None = None


def export(
    book: StoragePort,
    folder: Path,
    *,
    now: datetime,
    zone: str,
    coins: CoinTable = BUILT_IN_TABLE,
    app_name: str = APP_NAME,
    app_version: str = __version__,
) -> ExportOutcome:
    """这个函数把 book 里没导出过的买卖写成 folder 里的一个新文件。

    导出时刻就是 now。「今天」是 now 在 zone 这个时区的日期，也就是要交给账本的那个今天。
    举例：now 是 2026-11-28 23:30（UTC），zone 是 Asia/Tokyo，今天就是 2026-11-29。
    同名文件已经在，不会被盖掉，这时不打标记，答 NOT_WRITTEN。
    导出被拒绝，把每条原因都交回去，什么也不写。

    什么时候出错：now 不带时区偏移，或 zone 不是时区名，抛 ValueError。
    读小账失败，抛小账的 StorageError。这两种情况什么也没写、没标记。
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    if not is_zone_name(zone):
        raise ValueError(f"not a time zone name: {zone!r}")
    pending = book.trades(Listing.NOT_EXPORTED)
    if not pending:
        return ExportOutcome(ExportResult.NOTHING_NEW)
    trades = tuple(listed.trade for listed in pending)
    text = export_backup(
        trades,
        with_confirmed_coins(coins, book.confirmed_coins()),
        exported_at=now,
        today=now.astimezone(zone_named(zone)).date(),
        app_name=app_name,
        app_version=app_version,
    )
    if isinstance(text, ExportRefused):
        return ExportOutcome(ExportResult.REFUSED, issues=text.issues)
    identifiers = tuple(trade.id for trade in trades)
    written = write_new_file(folder, backup_file_name(now), text)
    if isinstance(written, NotWritten):
        return ExportOutcome(
            ExportResult.NOT_WRITTEN, problem=written.problem, detail=written.detail
        )
    try:
        book.mark_exported(ExportMark(identifiers=identifiers, exported_at=now))
    except StorageError as error:
        return ExportOutcome(
            ExportResult.NOT_MARKED, path=written, identifiers=identifiers, error=error
        )
    return ExportOutcome(ExportResult.EXPORTED, path=written, identifiers=identifiers)
