"""这个文件管打开小账：先认它是哪个文件、哪个版本，再升到当前版本。

小账是一个 SQLite 文件。文件头有两个数，先用一个不能写的连接读出来。
一个是应用标识（application identifier），标明这是本程序的小账。
一个是版本号（user_version），说明它由第几号升级脚本造成。然后按下面处理：
- 文件不存在，或是空的（0 字节，里面没东西可丢），就造一本当前版本的新小账。
- SQLite 根本读不成数据库的，拒绝，归 NOT_A_DATABASE。
- 没有本程序的记号，或表和这个版本该有的不完全一样，拒绝，归 NOT_THIS_PROGRAMS。
- 版本比本程序认识的新，拒绝，归 NEWER_VERSION。
- SQLite 检查出小账坏了，拒绝，归 DAMAGED。
被拒绝的文件一个字节也不写，只有一个例外（见 _check_file 的说明）。
旧版本的小账，由还没跑过的升级脚本逐个升上来。每个脚本各占一次事务。
所以哪一步失败，小账就停在那一步之前的样子。
这个文件不管一笔买卖怎么变成一行，那是 rows.py 的事。
"""

from __future__ import annotations

import enum
import functools
import sqlite3
from contextlib import closing, suppress
from pathlib import Path

from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage.failures import from_os, from_sqlite
from ledger_hand.storage.upgrades import UPGRADES, Upgrade

# 本程序写的小账的版本号。要加它，就得带一个新升级脚本和新版本的黄金样例。
BOOK_VERSION = 1
# 文件头里说「这是本程序的小账」的记号：字母 "LHND" 当成一个数。
APPLICATION_ID = 0x4C48_4E44

type Schema = tuple[tuple[object, ...], ...]

# 每个 SQLite 文件的开头，以及文件头里那两个数的位置。
# 它们各 4 字节、大端、有符号，SQLite 问不了的时候靠它们读。
_SQLITE_HEADER = b"SQLite format 3\x00"
_HEADER_SIZE = 100
_USER_VERSION_AT = 60
_APPLICATION_ID_AT = 68


class _Left(enum.Enum):
    """这个枚举记着拒绝一个文件前对它做过什么，拒绝信息的末尾会说出来。"""

    AS_IT_IS = "It was left as it is."
    ROLLED_BACK = (
        "SQLite first rolled back a write to it that had been cut off part way; "
        "nothing else was written to it."
    )


class _FirstLook(enum.Enum):
    """这个枚举记着只读的第一次查看文件，在没拒绝它时发现了什么。"""

    SOUND = enum.auto()
    CUT_OFF_WRITE = enum.auto()


def open_book(path: Path, busy_timeout_seconds: float) -> sqlite3.Connection:
    """这个函数打开 path 处的小账，返回检查过、已升到当前版本的连接。

    别人正在用小账时，最多等 busy_timeout_seconds 秒。连接由调用方去关。

    什么时候出错：小账用不了，抛 StorageError（类别见这个文件头的说明）。
    """
    try:
        left = _check_file(path, busy_timeout_seconds)
    except OSError as error:
        raise from_os(error, path) from None
    try:
        connection = sqlite3.connect(path, timeout=busy_timeout_seconds, isolation_level=None)
    except sqlite3.Error as error:
        raise from_sqlite(error, path) from None
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        _bring_up_to_date(connection, path, left)
    except sqlite3.Error as error:
        connection.close()
        raise from_sqlite(error, path) from None
    except BaseException:
        connection.close()
        raise
    connection.row_factory = sqlite3.Row
    return connection


@functools.cache
def expected_schema(version: int) -> Schema:
    """这个函数返回某个 version 的小账该有的表和索引：把升级脚本在内存里跑一遍得到。"""
    connection = sqlite3.connect(":memory:", isolation_level=None)
    try:
        for upgrade in UPGRADES[:version]:
            for statement in upgrade.statements:
                connection.execute(statement)
        return _schema(connection)
    finally:
        connection.close()


def _holds_something(path: Path) -> bool:
    try:
        return path.stat().st_size > 0
    except FileNotFoundError:
        return False


def _check_file(path: Path, busy_timeout_seconds: float) -> _Left:
    """这个函数检查 path 处的文件，不是好的小账就拒绝；是新小账就先建它的文件夹。

    返回的是一路上 SQLite 有没有回滚过被打断的写入。
    为什么：写入做到一半被打断（进程被杀、断电）。这时
    日志文件（小账名加 -journal）留在旁边，记着写之前小账的样子。
    SQLite 要先回滚才能再读，不能写的连接做不到。
    所以第一次查看只因此失败时，才直接读文件头的前 100 字节。
    确认是本程序的小账，才让能写的连接打开它，由 SQLite 回滚并删掉日志。
    本程序自己从不删、不改名、不动这个日志。
    之后从头再看一次：又变空了就当新小账，否则照常检查。
    这时 SQLite 还找到日志就算失败，不再回滚第二次。
    """
    if not _holds_something(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        return _Left.AS_IT_IS
    if _inspect(path, busy_timeout_seconds, _Left.AS_IT_IS) is _FirstLook.SOUND:
        return _Left.AS_IT_IS
    _judge_header(path)
    _roll_back_cut_off_write(path, busy_timeout_seconds)
    if not _holds_something(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        return _Left.ROLLED_BACK
    _inspect(path, busy_timeout_seconds, _Left.ROLLED_BACK)
    return _Left.ROLLED_BACK


def _inspect(path: Path, busy_timeout_seconds: float, left: _Left) -> _FirstLook:
    """这个函数检查 path 处的文件，不是本程序读得了的好小账就拒绝。

    第一次查看时（left 是 AS_IT_IS），如果是 SQLite 要先回滚的被打断写入，就报告而不拒绝。
    回滚之后的第二次查看，它和别的失败一样被拒绝。
    """
    uri = f"{path.absolute().as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=busy_timeout_seconds)) as reader:
            identity = reader.execute("PRAGMA application_id").fetchone()[0]
            version = reader.execute("PRAGMA user_version").fetchone()[0]
            _judge(path, identity, version, left)
            if _schema(reader) != expected_schema(version):
                why = f"its tables are not those of version {version}"
                raise _not_this_programs(path, why, left)
            found = reader.execute("PRAGMA quick_check").fetchall()
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", None)
        if left is _Left.AS_IT_IS and code == sqlite3.SQLITE_READONLY_ROLLBACK:
            return _FirstLook.CUT_OFF_WRITE
        raise _saying(from_sqlite(error, path), left) from None
    if [tuple(row) for row in found] != [("ok",)]:
        problems = "; ".join(str(row[0]) for row in found[:3])
        damaged = StorageError(
            StorageErrorKind.DAMAGED, f"the book is damaged ({path}): {problems}"
        )
        raise _saying(damaged, left)
    return _FirstLook.SOUND


def _judge_header(path: Path) -> None:
    """这个函数在写任何东西之前，拒绝文件头不是本程序读得了的小账的文件。

    文件头直接从文件里读：在被打断的写入回滚之前，SQLite 什么也读不了。

    什么时候出错：文件头不是 SQLite 的，抛 NOT_A_DATABASE，文件和日志都原样留着。
    """
    with path.open("rb") as file:
        header = file.read(_HEADER_SIZE)
    if len(header) < _HEADER_SIZE or not header.startswith(_SQLITE_HEADER):
        raise StorageError(
            StorageErrorKind.NOT_A_DATABASE,
            f"the file is not a database ({path}): it does not start with SQLite's header, "
            "so the journal beside it was not played back. Both were left as they are.",
        )
    version = _header_number(header, _USER_VERSION_AT)
    _judge(path, _header_number(header, _APPLICATION_ID_AT), version, _Left.AS_IT_IS)


def _header_number(header: bytes, at: int) -> int:
    return int.from_bytes(header[at : at + 4], "big", signed=True)


def _roll_back_cut_off_write(path: Path, busy_timeout_seconds: float) -> None:
    """这个函数让 SQLite 回滚被打断的写入，并删掉它的日志。

    能写的连接第一次读文件时，自己就把这两件事都做了，不需要再问它别的。
    """
    uri = f"{path.absolute().as_uri()}?mode=rw"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=busy_timeout_seconds)) as writer:
            writer.execute("PRAGMA user_version").fetchone()
    except sqlite3.Error as error:
        raise from_sqlite(error, path) from None


def _judge(path: Path, identity: int, version: int, left: _Left) -> None:
    if identity != APPLICATION_ID:
        raise _not_this_programs(path, "it does not carry this program's mark", left)
    if version > BOOK_VERSION:
        raise StorageError(
            StorageErrorKind.NEWER_VERSION,
            f"the book ({path}) is version {version}, written by a newer version of this "
            f"program; this one reads up to version {BOOK_VERSION}. {left.value}",
        )
    if version < 1:
        raise _not_this_programs(path, f"it carries the mark but no version ({version})", left)


def _not_this_programs(path: Path, why: str, left: _Left) -> StorageError:
    return StorageError(
        StorageErrorKind.NOT_THIS_PROGRAMS,
        f"the file ({path}) is not this program's book: {why}. {left.value}",
    )


def _saying(error: StorageError, left: _Left) -> StorageError:
    """这个函数返回 error，如果 SQLite 先回滚过写入，就在末尾说一声。"""
    if left is _Left.AS_IT_IS:
        return error
    return StorageError(error.kind, f"{error.message} {left.value}")


def _bring_up_to_date(connection: sqlite3.Connection, path: Path, left: _Left) -> None:
    version = _version(connection)
    for upgrade in UPGRADES[version:]:
        _run(connection, upgrade, path, left)
    if _schema(connection) != expected_schema(BOOK_VERSION):
        why = f"its tables are not those of version {BOOK_VERSION}"
        raise _not_this_programs(path, why, left)


def _run(connection: sqlite3.Connection, upgrade: Upgrade, path: Path, left: _Left) -> None:
    """这个函数在自己的一次事务里跑一个升级脚本；别人刚刚跑过它，就跳过。"""
    connection.execute("BEGIN IMMEDIATE")
    try:
        before = _version(connection)
        if before < upgrade.number:
            if before != upgrade.number - 1 or (before == 0 and _schema(connection)):
                why = "it changed while it was being made a book"
                raise _not_this_programs(path, why, left)
            if before == 0:
                connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            for statement in upgrade.statements:
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {upgrade.number}")
        connection.execute("COMMIT")
    except BaseException:
        roll_back(connection)
        raise


def roll_back(connection: sqlite3.Connection) -> None:
    """这个函数结束当前打开的事务（如果有），什么也不改。"""
    if connection.in_transaction:
        # 回滚本身也失败时，事务已随那个失败结束了。
        with suppress(sqlite3.Error):
            connection.execute("ROLLBACK")


def _version(connection: sqlite3.Connection) -> int:
    version: int = connection.execute("PRAGMA user_version").fetchone()[0]
    return version


def _schema(connection: sqlite3.Connection) -> Schema:
    rows = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    ).fetchall()
    return tuple(tuple(row) for row in rows)
