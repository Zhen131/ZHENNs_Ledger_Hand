"""这个文件管 SQLite 或它底下的文件系统失败时，怎样变成存储接口规定的那几种错。

SQLite 用结果码报失败，低 8 位是主码，其余只是细分。
对用小账的人有意义的每个主码，在这里归到一种错；别的都归为 UNEXPECTED，并带上 SQLite 自己的话。
还没碰到 SQLite 就出的文件系统错误（比如建小账的文件夹失败）归为 INACCESSIBLE。

文件比本程序新、不是数据库、不是本程序的这三种，在打开小账时就判，不等 SQLite 去读。
SQLite 根本读不成数据库的文件，归到 NOT_A_DATABASE。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ledger_hand.ports import StorageError, StorageErrorKind

# SQLite 的主结果码，取自它的文档。
_PERM = 3
_BUSY = 5
_LOCKED = 6
_READONLY = 8
_IOERR = 10
_CORRUPT = 11
_FULL = 13
_CANTOPEN = 14
_CONSTRAINT = 19
_AUTH = 23
_NOTADB = 26

_KIND_OF_CODE = {
    _BUSY: StorageErrorKind.LOCKED,
    _LOCKED: StorageErrorKind.LOCKED,
    _CORRUPT: StorageErrorKind.DAMAGED,
    _NOTADB: StorageErrorKind.NOT_A_DATABASE,
    _CONSTRAINT: StorageErrorKind.CONFLICT,
    _PERM: StorageErrorKind.INACCESSIBLE,
    _READONLY: StorageErrorKind.INACCESSIBLE,
    _IOERR: StorageErrorKind.INACCESSIBLE,
    _FULL: StorageErrorKind.INACCESSIBLE,
    _CANTOPEN: StorageErrorKind.INACCESSIBLE,
    _AUTH: StorageErrorKind.INACCESSIBLE,
}

# 每种错先说的几个字，后面再接 SQLite 自己的话。
_WHAT = {
    StorageErrorKind.LOCKED: "the book is in use elsewhere and stayed busy",
    StorageErrorKind.DAMAGED: "the book is damaged",
    StorageErrorKind.NOT_A_DATABASE: "the file is not a database",
    StorageErrorKind.CONFLICT: "the book refused a value that clashes with what it holds",
    StorageErrorKind.INACCESSIBLE: "the book or its folder cannot be made, read or written",
    StorageErrorKind.UNEXPECTED: "the book failed",
}


def from_sqlite(error: sqlite3.Error, book: Path) -> StorageError:
    """这个函数把 SQLite 的 error 换成存储接口的错，error 是处理 book 这本小账时出的。

    举例：结果码 5（BUSY）→ 答 LOCKED；结果码 11 → 答 DAMAGED。
    扩展码只看低 8 位，所以 261（5 加 256）也答 LOCKED。
    """
    code = getattr(error, "sqlite_errorcode", None)
    kind = StorageErrorKind.UNEXPECTED
    if isinstance(code, int):
        kind = _KIND_OF_CODE.get(code & 0xFF, StorageErrorKind.UNEXPECTED)
    name = getattr(error, "sqlite_errorname", None) or type(error).__name__
    return StorageError(kind, f"{_WHAT[kind]} ({book}): {error} [{name}]")


def from_os(error: OSError, book: Path) -> StorageError:
    """这个函数把小账 book 周围的文件系统错误换成存储接口的 INACCESSIBLE 错。"""
    what = _WHAT[StorageErrorKind.INACCESSIBLE]
    return StorageError(StorageErrorKind.INACCESSIBLE, f"{what} ({book}): {error}")
