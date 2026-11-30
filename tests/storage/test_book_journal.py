"""这个文件测一种小账：上次写到一半被打断，旁边留着 SQLite 的日志文件。
小账是手自己存在本机的那份买卖记录。
它存在是为了防两件事。
一是本程序的小账被打断后读不回，二是别的文件被误当成本程序的小账去回滚。
测试里有个子进程，开始写小账，写到 SQLite 把改过的页落进文件，再在提交前被杀死。
文件头证明是本程序读得了的小账，就让 SQLite 回滚一次，之后照常使用。
版本比本程序新的、别的程序的、不是数据库的文件，旁边有日志也被拒。
两个文件的字节都不变。
"""

from __future__ import annotations

import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from ledger_hand.core.book import ExportMark, Listing
from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage import book_file
from ledger_hand.storage.book_file import APPLICATION_ID, BOOK_VERSION, expected_schema
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.folder_lock import allow_writing_on_windows, refuse_writing_on_windows
from tests.storage.invented import SAVED_AT, passage, records, stored
from tests.storage.test_sqlite_store import (
    another_programs_database,
    book_at,
    header,
    marked_but_tables_changed,
    newer_book,
    not_a_database,
    saved_book,
    schema,
)

# 这是子进程要跑的程序。
# 它开始一次写入，把页缓存调到只有 2 页，一直写到 SQLite 把改过的页落进文件。
# 然后它在提交前被杀死。
# 路径后面给的语句，先在同一次写入里执行。
CUT_OFF_WRITE = """
import os, signal, sqlite3, sys
connection = sqlite3.connect(sys.argv[1], isolation_level=None)
connection.execute("PRAGMA cache_size = 2")
connection.execute("BEGIN IMMEDIATE")
for statement in sys.argv[2:]:
    connection.execute(statement)
connection.execute("CREATE TABLE cut_off (text TEXT)")
for _ in range(100):
    connection.execute("INSERT INTO cut_off VALUES (?)", ("x" * 2000,))
os.kill(os.getpid(), signal.SIGKILL)
"""
# 被这样杀死的子进程的退出状态。
if sys.platform == "win32":
    # Windows 没有 SIGKILL，所以改用 SIGTERM。
    # 在 Windows 上它让进程立刻结束、不做收尾，退出状态就是信号的编号。
    # macOS 和 Linux 仍然用 SIGKILL，退出状态是 -9。
    CUT_OFF_WRITE = CUT_OFF_WRITE.replace("signal.SIGKILL", "signal.SIGTERM")
    KILLED = signal.SIGTERM
else:
    KILLED = -signal.SIGKILL

# 被打断的写入，在子进程被杀死前对小账做的改动。
# 给每笔买卖的原话末尾加文字并清掉导出标记，删掉确认的币，把指纹改成 changed。
BOOK_CHANGES = (
    "UPDATE trades SET raw_text = raw_text || ' (changed)', exported_at = NULL",
    "DELETE FROM confirmed_coins",
    "UPDATE passages SET fingerprint = 'changed'",
)

# SQLite 的 SQLITE_READONLY_ROLLBACK，意思是「只读连接读不了，要先回滚」，这里手写成数字。
READONLY_ROLLBACK = 776


def journal_of(book: Path) -> Path:
    """这个函数返回 `book` 旁边的日志文件的路径，名字是小账名加 -journal。"""
    return book.with_name(f"{book.name}-journal")


def read_only_failure(book: Path) -> int | None:
    """这个函数用一个不能写的连接去读 `book`，返回 SQLite 报的扩展错误码；读成功就返回 `None`。"""
    reader = sqlite3.connect(f"{book.absolute().as_uri()}?mode=ro", uri=True)
    try:
        reader.execute("PRAGMA application_id").fetchone()
    except sqlite3.Error as error:
        return error.sqlite_errorcode
    finally:
        reader.close()
    return None


def header_on_disk(book: Path) -> tuple[int, int]:
    """这个函数直接读文件的字节，返回 `book` 的记号和版本号。

    不用 SQLite 去读，因为它一读就会把被打断的写入回滚。
    """
    head = book.read_bytes()[:100]
    return int.from_bytes(head[68:72], "big"), int.from_bytes(head[60:64], "big")


def cut_off_a_write(book: Path, *statements: str) -> None:
    """这个函数在写 `book` 写到一半时杀死子进程，并确认留下了要回滚的日志。

    `statements` 是子进程先在同一次写入里执行的语句。
    """
    before = book.read_bytes()

    done = subprocess.run([sys.executable, "-c", CUT_OFF_WRITE, str(book), *statements])

    assert done.returncode == KILLED
    assert book.read_bytes() != before, "the write changed nothing in the book itself"
    assert journal_of(book).is_file()
    assert read_only_failure(book) == READONLY_ROLLBACK


def everything_in(store: SqliteStore) -> tuple[object, ...]:
    """这个函数读出小账里的全部买卖、确认的币，和指纹 p1 以前的存。"""
    return store.trades(Listing.ALL), store.confirmed_coins(), store.earlier_saves("p1")


def quick_check(book: Path) -> list[tuple[object, ...]]:
    """这个函数让 SQLite 快速检查 `book`，返回检查的结果行；好的小账是 `[("ok",)]`。"""
    connection = sqlite3.connect(book)
    try:
        return [tuple(row) for row in connection.execute("PRAGMA quick_check").fetchall()]
    finally:
        connection.close()


OPERATIONS: dict[str, Callable[[SqliteStore], object]] = {
    "save": lambda store: store.save(passage("p9", stored("hand-new", records()["minute"]))),
    "earlier_saves": lambda store: store.earlier_saves("p1"),
    "trades": lambda store: store.trades(Listing.ALL),
    "mark_exported": lambda store: store.mark_exported(
        ExportMark(identifiers=("hand-minute",), exported_at=SAVED_AT)
    ),
    "confirmed_coins": lambda store: store.confirmed_coins(),
}


def each_operation(book: Path) -> Iterator[tuple[str, object]]:
    """这个函数把五个操作各在 `book` 上试一次，逐个给出操作名，和它的返回值或它抛的存储错。"""
    for name, operation in OPERATIONS.items():
        try:
            yield name, operation(book_at(book))
        except StorageError as error:
            yield name, error


# --- 本程序的小账：先回滚，再照常使用 -----------------------------------------


@pytest.mark.parametrize("name", list(OPERATIONS))
def test_a_cut_off_write_is_rolled_back_by_the_first_operation(tmp_path: Path, name: str) -> None:
    """写到一半被打断的小账，不管第一个操作是五个里的哪个，都先回滚再做。
    结果和一本没被打断的同样的小账一样。
    日志被清掉，小账检查无误，文件夹里只剩小账。
    """
    book = tmp_path / "book" / "book.sqlite3"
    untouched = tmp_path / "untouched" / "book.sqlite3"
    book.parent.mkdir()
    untouched.parent.mkdir()
    saved_book(book)
    shutil.copyfile(book, untouched)
    cut_off_a_write(book, *BOOK_CHANGES)

    outcome = OPERATIONS[name](book_at(book))

    assert outcome == OPERATIONS[name](book_at(untouched))
    assert everything_in(book_at(book)) == everything_in(book_at(untouched))
    assert not journal_of(book).exists()
    assert quick_check(book) == [("ok",)]
    assert sorted(path.name for path in book.parent.iterdir()) == ["book.sqlite3"]


def test_the_book_rolled_back_holds_what_it_held_before_the_write(tmp_path: Path) -> None:
    """回滚以后，小账里的东西和写入开始前完全一样，四笔买卖都在。"""
    book = tmp_path / "book.sqlite3"
    before = everything_in(saved_book(book))
    cut_off_a_write(book, *BOOK_CHANGES)

    after = everything_in(book_at(book))

    assert after == before
    assert len(after[0]) == 4  # type: ignore[arg-type]


def test_a_book_rolled_back_takes_another_save(tmp_path: Path) -> None:
    """回滚以后还能再存一次，买卖变成 5 笔，小账检查无误，日志也没有了。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    cut_off_a_write(book, *BOOK_CHANGES)
    book_at(book).trades(Listing.ALL)

    book_at(book).save(passage("p9", stored("hand-new", records()["minute"])))

    assert len(book_at(book).trades(Listing.ALL)) == 5
    assert quick_check(book) == [("ok",)]
    assert not journal_of(book).exists()


def new_book_cut_off_while_it_was_being_made(book: Path) -> None:
    """这个函数造一种情形：新小账刚写成，日志还没删，程序就崩了。

    子进程往空数据库里写，写到日志的头已经落盘（那时数据库有 0 页），然后被杀死。
    再把这份日志放到本程序刚建好的小账旁边。
    """
    scratch = book.parent / "scratch"
    scratch.mkdir()
    empty = scratch / "empty.sqlite3"
    empty.write_bytes(b"")
    done = subprocess.run([sys.executable, "-c", CUT_OFF_WRITE, str(empty)])
    assert done.returncode == KILLED
    book_at(book).trades(Listing.ALL)
    shutil.copyfile(journal_of(empty), journal_of(book))
    shutil.rmtree(scratch)
    journal = journal_of(book).read_bytes()
    assert journal[:8] == bytes.fromhex("d9d505f920a163d7"), "the journal's header is not written"
    assert int.from_bytes(journal[16:20], "big") == 0, "the journal does not start from 0 pages"
    assert header_on_disk(book) == (APPLICATION_ID, BOOK_VERSION)
    assert read_only_failure(book) == READONLY_ROLLBACK


@pytest.mark.parametrize("name", ["save", "earlier_saves", "trades", "confirmed_coins"])
def test_a_new_book_cut_off_while_being_made_is_made_new_again(tmp_path: Path, name: str) -> None:
    """新建小账时被打断，旁边留着日志，保存、查以前的存、列买卖、列确认的币，都能照常做。
    小账重新成为带记号和版本的新小账，日志没了，文件夹里只剩小账。
    """
    book = tmp_path / "book.sqlite3"
    new_book_cut_off_while_it_was_being_made(book)

    OPERATIONS[name](book_at(book))

    assert header(book) == (APPLICATION_ID, BOOK_VERSION)
    assert schema(book) == expected_schema(BOOK_VERSION)
    assert not journal_of(book).exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["book.sqlite3"]


def test_a_new_book_made_new_again_is_empty(tmp_path: Path) -> None:
    """重新建成的新小账里什么也没有，这时标记一个不存在的买卖导出，报 CONFLICT。"""
    book = tmp_path / "book.sqlite3"
    new_book_cut_off_while_it_was_being_made(book)

    assert everything_in(book_at(book)) == ((), (), ())
    with pytest.raises(StorageError) as raised:
        OPERATIONS["mark_exported"](book_at(book))
    assert raised.value.kind is StorageErrorKind.CONFLICT


# --- 别的文件：拒绝，两个文件都不写 -------------------------------------------


def two_files(book: Path) -> tuple[bytes, int, bytes, int]:
    """这个函数返回小账和它旁边日志的字节与修改时间，用来比较前后有没有变。"""
    journal = journal_of(book)
    return (
        book.read_bytes(),
        book.stat().st_mtime_ns,
        journal.read_bytes(),
        journal.stat().st_mtime_ns,
    )


def with_a_journal_from_elsewhere(book: Path) -> None:
    """这个函数造一个不是数据库的文件，旁边放一份真的、等着回滚的日志。"""
    elsewhere = book.parent / "elsewhere"
    elsewhere.mkdir()
    other = elsewhere / "book.sqlite3"
    saved_book(other)
    cut_off_a_write(other, *BOOK_CHANGES)
    not_a_database(book)
    shutil.copyfile(journal_of(other), journal_of(book))
    shutil.rmtree(elsewhere)
    assert read_only_failure(book) == READONLY_ROLLBACK


def cut_off(make: Callable[[Path], None]) -> Callable[[Path], None]:
    """这个函数把造小账的 `make` 包一层：造好之后，再对它来一次写到一半被杀死。"""

    def made_and_cut_off(book: Path) -> None:
        make(book)
        cut_off_a_write(book)

    return made_and_cut_off


@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (cut_off(newer_book), StorageErrorKind.NEWER_VERSION),
        (cut_off(another_programs_database), StorageErrorKind.NOT_THIS_PROGRAMS),
        (with_a_journal_from_elsewhere, StorageErrorKind.NOT_A_DATABASE),
    ],
    ids=["newer-version", "another-programs-database", "not-a-database"],
)
def test_a_file_this_program_does_not_read_is_not_rolled_back(
    tmp_path: Path, make: Callable[[Path], None], kind: StorageErrorKind
) -> None:
    """版本比本程序新的、别的程序的、不是数据库的三种文件，旁边都带着日志。
    五个操作都被拒，报对应的错，说明里说文件原样留着。
    小账和日志的字节、修改时间都没变，日志还在等着回滚。
    """
    book = tmp_path / "book.sqlite3"
    make(book)
    before = two_files(book)

    for name, outcome in each_operation(book):
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is kind, (name, outcome)
        assert "It was left as it is" in outcome.message or "left as they are" in outcome.message

    assert two_files(book) == before
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "book.sqlite3",
        "book.sqlite3-journal",
    ]
    assert read_only_failure(book) == READONLY_ROLLBACK


def test_a_book_refused_after_the_rollback_says_it_was_rolled_back(tmp_path: Path) -> None:
    """表被改过的小账，被打断后回滚了，之后仍因表对不上被拒，报 NOT_THIS_PROGRAMS。
    说明里要说出回滚过，不能说「原样留着」，日志已没有了。
    """
    book = tmp_path / "book.sqlite3"
    marked_but_tables_changed(book)
    cut_off_a_write(book, *BOOK_CHANGES)

    with pytest.raises(StorageError) as raised:
        book_at(book).trades(Listing.ALL)

    assert raised.value.kind is StorageErrorKind.NOT_THIS_PROGRAMS
    assert "It was left as it is" not in raised.value.message
    assert "rolled back a write to it that had been cut off" in raised.value.message
    assert not journal_of(book).exists()


def test_a_rollback_that_leaves_the_journal_is_not_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """把回滚换成什么也不做的假函数，日志就留下了。
    程序只试一次回滚，不再试第二次，报 INACCESSIBLE，说明里带 SQLITE_READONLY_ROLLBACK，文件没变。
    """
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    cut_off_a_write(book, *BOOK_CHANGES)
    before = two_files(book)
    tries: list[Path] = []
    monkeypatch.setattr(book_file, "_roll_back_cut_off_write", lambda path, _: tries.append(path))

    with pytest.raises(StorageError) as raised:
        book_at(book).trades(Listing.ALL)

    assert tries == [book]
    assert raised.value.kind is StorageErrorKind.INACCESSIBLE
    assert "SQLITE_READONLY_ROLLBACK" in raised.value.message
    assert two_files(book) == before


@pytest.fixture
def read_only_folder(tmp_path: Path) -> Iterator[Path]:
    """这个夹具造一个空文件夹，测完把它的写权限还回去，临时文件夹才删得掉。"""
    folder = tmp_path / "read-only"
    folder.mkdir()
    yield folder
    allow_writing_on_windows(folder)
    folder.chmod(stat.S_IRWXU)


def test_a_rollback_in_a_folder_that_cannot_be_written_fails_as_the_ports_error(
    read_only_folder: Path,
) -> None:
    """文件夹写不进去，回滚做不成，五个操作报的都是存储接口的错，不是 sqlite3 自己的异常。"""
    book = read_only_folder / "book.sqlite3"
    saved_book(book)
    cut_off_a_write(book, *BOOK_CHANGES)
    read_only_folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    # Windows 上文件夹的写权限位不管用，所以另外加一条拒绝写入的规则。
    refuse_writing_on_windows(read_only_folder)

    for name, outcome in each_operation(book):
        assert isinstance(outcome, StorageError), name
        assert not isinstance(outcome.__cause__, sqlite3.Error), name
