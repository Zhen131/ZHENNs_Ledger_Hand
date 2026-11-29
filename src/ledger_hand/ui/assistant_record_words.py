"""这个文件管页面上关于助手记录的固定说法。

助手记录是存在这台机器上的文本，在数据文件夹里的一个纯文本文件（``flows.assistant_record``）。
助手页在某条回答没存进去时，在回答下面说为什么。
设置页说这个文件在哪、里面是什么、有几条；读不了时说为什么。

- ``PROBLEMS``：每种 ``RecordProblem`` 一句话；有测试把枚举走一遍，新问题不会漏。
- ``not_kept_words``：回答下面没存进去时说的话。
- ``PLAIN_TEXT``：设置页上说文件里存了什么。
- ``count_words``：有几条，或者为什么读不了。

这个文件不管记录怎么存，那是 ``flows.assistant_record`` 的事。
没有特别的决定。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ledger_hand.flows.assistant_record import (
    KEPT_AT_MOST,
    NotKept,
    RecordProblem,
    RecordRead,
    Unreadable,
)

PROBLEMS: Mapping[RecordProblem, str] = MappingProxyType(
    {
        RecordProblem.NEWER_VERSION: (
            "the record file was written by a newer version of this program, so this one "
            "leaves it as it is"
        ),
        RecordProblem.LINE_NOT_READ: (
            "a line of the record file cannot be read, so the file is left as it is"
        ),
        RecordProblem.CANNOT_READ: "the record file cannot be read",
        RecordProblem.CANNOT_WRITE: "the record file cannot be written",
        RecordProblem.NO_DATA_FOLDER: "these parts were handed in without a data folder",
    }
)

PLAIN_TEXT = (
    "Plain text, not encrypted: it holds what you said to the assistant, word for word, "
    "with its numbers, and what came of it. It stays on this computer; it is not in Git "
    "and not in the book of the Record page."
)

NO_RECORD = "No record this time: these parts have no data folder, so nothing was kept."


def not_kept_words(not_kept: NotKept) -> str:
    """这个函数给出回答没存进助手记录时，助手页在回答下面说的话。

    没有数据文件夹时，只说「这次没有记录」。
    别的原因都说：这件事照样做了，只是没存进记录，并说去哪看。
    """
    if not_kept.problem is RecordProblem.NO_DATA_FOLDER:
        return NO_RECORD
    detail = f" ({not_kept.detail})" if not_kept.detail else ""
    return (
        "This was done, but it was not kept in the assistant's record: "
        f"{PROBLEMS[not_kept.problem]}{detail}. The Settings page shows the file and can "
        "clear it."
    )


def unreadable_words(unreadable: Unreadable) -> str:
    """这个函数用一行话说助手记录为什么读不了。"""
    return f"{PROBLEMS[unreadable.problem]} ({unreadable.detail})"


def count_words(read: RecordRead | Unreadable) -> str:
    """这个函数说助手记录里有几条；读不了就说读不了和原因。

    举例：记录里有 3 条 → 答 "Entries: 3 entries. ..."，后面接最多保留的条数。
    """
    if isinstance(read, Unreadable):
        return f"Entries: cannot be read: {unreadable_words(read)}."
    count = len(read.entries)
    if count == 0:
        return f"Entries: none yet. The most recent {KEPT_AT_MOST:,} are kept."
    plural = "entry" if count == 1 else "entries"
    return f"Entries: {count:,} {plural}. The most recent {KEPT_AT_MOST:,} are kept."
