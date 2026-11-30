"""这个文件测 SQLite 小账本身：它的文件、版本，和各种失败的样子。
小账是手自己存在本机的那份买卖记录。
各种实现共有的行为在 `test_storage_port.py` 测，这里只测小账独有的。
买卖要在多次连接、多个进程之间留得住；读不了的文件要被拒绝，文件一字节不变。
缺失、空的、文件夹不存在的小账会被新建。
被锁、被截断、已损坏、文件夹写不进的小账，要报存储接口的错，不让 sqlite3 自己的异常漏出来。
"""

from __future__ import annotations

import os
import sqlite3
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from ledger_hand.core.book import ExportMark, Listing
from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage.book_file import APPLICATION_ID, BOOK_VERSION, expected_schema
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.folder_lock import allow_writing_on_windows, refuse_writing_on_windows
from tests.storage.invented import SAVED_AT, passage, records, stored

REPO_ROOT = Path(__file__).resolve().parents[2]
QUICK = 0.05


def book_at(path: Path) -> SqliteStore:
    """这个函数在 `path` 处造一个小账程序，遇到别人正用小账时只等 0.05 秒。"""
    return SqliteStore(path, busy_timeout_seconds=QUICK)


def saved_book(path: Path) -> SqliteStore:
    """这个函数造一本在 `path` 的小账：存进四笔编的买卖和币 PIKA，第一笔标成已导出。"""
    store = book_at(path)
    trades = [stored(f"hand-{name}", record) for name, record in records().items()]
    store.save(passage("p1", *trades, coins=("PIKA",)))
    store.mark_exported(ExportMark(identifiers=(trades[0].id,), exported_at=SAVED_AT))
    return store


def header(path: Path) -> tuple[int, int]:
    """这个函数读出 `path` 处小账文件头的两个数：应用标识和版本号。"""
    connection = sqlite3.connect(path)
    try:
        identity = connection.execute("PRAGMA application_id").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()
    return identity, version


def schema(path: Path) -> tuple[tuple[object, ...], ...]:
    """这个函数读出 `path` 处小账里全部的表和索引的定义。"""
    connection = sqlite3.connect(path)
    try:
        rows = connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
        ).fetchall()
    finally:
        connection.close()
    return tuple(tuple(row) for row in rows)


def every_operation(store: SqliteStore) -> Iterator[tuple[str, object]]:
    """这个函数把接口的五个操作各试一次。
    逐个给出操作名，和它的返回值或它抛的存储错。
    """
    trade = stored("hand-new", records()["minute"])
    attempts = {
        "save": lambda: store.save(passage("p9", trade)),
        "earlier_saves": lambda: store.earlier_saves("p1"),
        "trades": lambda: store.trades(Listing.ALL),
        "mark_exported": lambda: store.mark_exported(
            ExportMark(identifiers=("hand-minute",), exported_at=SAVED_AT)
        ),
        "confirmed_coins": store.confirmed_coins,
    }
    for name, attempt in attempts.items():
        try:
            yield name, attempt()
        except StorageError as error:
            yield name, error


# --- 小账留得住存进去的东西 ---------------------------------------------------


def test_a_new_book_carries_the_mark_and_the_current_version(tmp_path: Path) -> None:
    """新建的小账带着本程序的记号和当前版本号，表结构和该版本应有的一致。"""
    book = tmp_path / "book.sqlite3"
    book_at(book).trades(Listing.ALL)

    assert header(book) == (APPLICATION_ID, BOOK_VERSION)
    assert schema(book) == expected_schema(BOOK_VERSION)


def test_trades_outlive_the_connection_and_the_store_that_saved_them(tmp_path: Path) -> None:
    """存下四笔买卖后，换一个新的小账程序来读。
    读出的和原来一样，建立时刻和导出时刻也都在。
    """
    book = tmp_path / "book.sqlite3"
    before = saved_book(book).trades(Listing.ALL)

    after = book_at(book).trades(Listing.ALL)

    assert after == before
    assert [entry.trade.created_at for entry in after] == [SAVED_AT] * 4
    assert after[0].exported_at == SAVED_AT


def test_another_process_reads_the_same_trades(tmp_path: Path) -> None:
    """另起一个 Python 进程读这本小账，打印出的编号、建立时刻、导出时刻和本进程读到的一致。"""
    book = tmp_path / "book.sqlite3"
    before = saved_book(book).trades(Listing.ALL)
    program = (
        "import sys; from pathlib import Path\n"
        "from ledger_hand.core.book import Listing\n"
        "from ledger_hand.storage.sqlite_store import SqliteStore\n"
        "for entry in SqliteStore(Path(sys.argv[1])).trades(Listing.ALL):\n"
        "    print(entry.trade.id, entry.trade.created_at.isoformat(), entry.exported_at)\n"
    )

    done = subprocess.run(
        [sys.executable, "-c", program, str(book)],
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO_ROOT,
    )

    expected = [
        f"{entry.trade.id} {entry.trade.created_at.isoformat()} {entry.exported_at}"
        for entry in before
    ]
    assert done.stdout.splitlines() == expected


def test_nothing_is_left_beside_the_book_between_operations(tmp_path: Path) -> None:
    """存完买卖、标完导出后，文件夹里只有小账这一个文件，没有留下别的临时文件。"""
    saved_book(tmp_path / "book.sqlite3")

    assert sorted(path.name for path in tmp_path.iterdir()) == ["book.sqlite3"]


# --- 打开：被拒的文件原样不动 -------------------------------------------------


def newer_book(path: Path) -> None:
    """这个函数造一本版本号比本程序认识的大 1 的小账。"""
    saved_book(path)
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version = {BOOK_VERSION + 1}")
    connection.close()


def not_a_database(path: Path) -> None:
    """这个函数造一个根本不是数据库的文件，里面是重复的普通文字。"""
    path.write_bytes(b"these are not the bytes of a database\n" * 200)


def another_programs_database(path: Path) -> None:
    """这个函数造一个别的程序的 SQLite 数据库，只有一张 notes 表，没有本程序的记号。"""
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE notes (text TEXT)")
    connection.execute("INSERT INTO notes VALUES ('invented')")
    connection.commit()
    connection.close()


def marked_but_tables_changed(path: Path) -> None:
    """这个函数造一本带本程序记号的小账，但 trades 表被多加了一列，表和该版本的对不上。"""
    saved_book(path)
    connection = sqlite3.connect(path)
    connection.execute("ALTER TABLE trades ADD COLUMN extra TEXT")
    connection.close()


def marked_without_a_version(path: Path) -> None:
    """这个函数造一个带本程序记号、却没有版本号的数据库。"""
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    connection.execute("CREATE TABLE notes (text TEXT)")
    connection.close()


@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (newer_book, StorageErrorKind.NEWER_VERSION),
        (not_a_database, StorageErrorKind.NOT_A_DATABASE),
        (another_programs_database, StorageErrorKind.NOT_THIS_PROGRAMS),
        (marked_but_tables_changed, StorageErrorKind.NOT_THIS_PROGRAMS),
        (marked_without_a_version, StorageErrorKind.NOT_THIS_PROGRAMS),
    ],
)
def test_a_file_that_is_not_a_book_this_program_reads_is_refused_and_left_byte_for_byte(
    tmp_path: Path, make: object, kind: StorageErrorKind
) -> None:
    """五种读不了的文件：版本比本程序新的、不是数据库的、别的程序的。
    还有表被改过的、有记号没版本的。
    接口的五个操作都被拒，报对应的错，文件的字节、修改时间和文件夹都没变。
    """
    book = tmp_path / "book.sqlite3"
    make(book)  # type: ignore[operator]
    before = book.read_bytes()
    modified = book.stat().st_mtime_ns

    for name, outcome in every_operation(book_at(book)):
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is kind, (name, outcome)

    assert book.read_bytes() == before
    assert book.stat().st_mtime_ns == modified
    assert sorted(path.name for path in tmp_path.iterdir()) == ["book.sqlite3"]


def test_a_refusal_names_the_versions(tmp_path: Path) -> None:
    """版本比本程序新的小账被拒时，说明里写出它的版本 2，也写出本程序最高读到版本 1。"""
    book = tmp_path / "book.sqlite3"
    newer_book(book)

    with pytest.raises(StorageError) as raised:
        book_at(book).trades(Listing.ALL)

    assert f"version {BOOK_VERSION + 1}" in raised.value.message
    assert f"up to version {BOOK_VERSION}" in raised.value.message


@pytest.mark.parametrize(
    "where",
    [
        "book.sqlite3",
        "data/book.sqlite3",
        "data/deeper/still/book.sqlite3",
    ],
)
def test_a_missing_book_is_made_new_with_its_folders(tmp_path: Path, where: str) -> None:
    """小账文件不存在时，连同缺的文件夹一起新建。
    三种位置分别是不缺文件夹、缺 1 层、缺 3 层。新建的小账是空的，带记号和版本。
    """
    book = tmp_path / where

    assert book_at(book).trades(Listing.ALL) == ()
    assert header(book) == (APPLICATION_ID, BOOK_VERSION)


def test_an_empty_file_is_made_a_new_book(tmp_path: Path) -> None:
    """0 字节的文件当作新小账，建成带记号、当前版本、表结构正确的小账。"""
    book = tmp_path / "book.sqlite3"
    book.write_bytes(b"")

    assert book_at(book).confirmed_coins() == ()
    assert header(book) == (APPLICATION_ID, BOOK_VERSION)
    assert schema(book) == expected_schema(BOOK_VERSION)


# --- 失败 --------------------------------------------------------------------


def test_a_locked_book_fails_as_locked_for_every_operation(tmp_path: Path) -> None:
    """别的连接独占着小账时，五个操作都报 LOCKED；放开后四笔买卖还在。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    holder = sqlite3.connect(book, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        outcomes = dict(every_operation(book_at(book)))
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    for name, outcome in outcomes.items():
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is StorageErrorKind.LOCKED, (name, outcome)
    assert len(book_at(book).trades(Listing.ALL)) == 4


def test_a_book_being_written_elsewhere_can_be_read_but_not_written(tmp_path: Path) -> None:
    """别的连接正在写小账时，保存和标记导出报 LOCKED，列买卖还读得到四笔。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    holder = sqlite3.connect(book, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        outcomes = dict(every_operation(book_at(book)))
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    for name in ("save", "mark_exported"):
        assert isinstance(outcomes[name], StorageError), name
        assert outcomes[name].kind is StorageErrorKind.LOCKED  # type: ignore[union-attr]
    assert len(outcomes["trades"]) == 4  # type: ignore[arg-type]


@pytest.mark.parametrize("keep", [0.75, 0.5, 0.1])
def test_a_book_cut_short_is_damaged_for_every_operation(tmp_path: Path, keep: float) -> None:
    """小账文件只留下 75%、50%、10% 的字节，五个操作都报 DAMAGED，文件不再被改动。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    size = book.stat().st_size
    with book.open("r+b") as file:
        file.truncate(int(size * keep))
    before = book.read_bytes()

    for name, outcome in every_operation(book_at(book)):
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is StorageErrorKind.DAMAGED, (name, outcome)
    assert book.read_bytes() == before


def test_a_row_that_cannot_be_read_back_makes_the_book_damaged(tmp_path: Path) -> None:
    """一笔买卖的数量被改成文字 two，读不回来，报 DAMAGED，说明里说读不回。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    connection = sqlite3.connect(book)
    connection.execute("UPDATE trades SET quantity = 'two' WHERE id = 'hand-minute'")
    connection.commit()
    connection.close()

    with pytest.raises(StorageError) as raised:
        book_at(book).trades(Listing.ALL)

    assert raised.value.kind is StorageErrorKind.DAMAGED
    assert "cannot be read back" in raised.value.message


@pytest.fixture
def read_only_folder(tmp_path: Path) -> Iterator[Path]:
    """这个夹具造一个空文件夹，测完把它的写权限还回去，临时文件夹才删得掉。"""
    folder = tmp_path / "read-only"
    folder.mkdir()
    yield folder
    allow_writing_on_windows(folder)
    folder.chmod(stat.S_IRWXU)


def test_a_new_book_in_a_folder_that_cannot_be_written_is_inaccessible(
    read_only_folder: Path,
) -> None:
    """文件夹写不进去，又要新建小账，五个操作都报 INACCESSIBLE，文件夹里什么也没留下。"""
    read_only_folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    # Windows 上文件夹的写权限位不管用，所以另外加一条拒绝写入的规则。
    refuse_writing_on_windows(read_only_folder)

    for name, outcome in every_operation(book_at(read_only_folder / "book.sqlite3")):
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is StorageErrorKind.INACCESSIBLE, (name, outcome)
    assert list(read_only_folder.iterdir()) == []


def test_a_book_in_a_folder_that_cannot_be_written_is_read_but_never_written(
    read_only_folder: Path,
) -> None:
    """小账已在，文件夹却写不进去：保存和标记导出报 INACCESSIBLE，列买卖读得到四笔。
    小账文件的字节没变，文件夹里也没多出别的文件。
    """
    book = read_only_folder / "book.sqlite3"
    saved_book(book)
    before = book.read_bytes()
    read_only_folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    # Windows 上文件夹的写权限位不管用，所以另外加一条拒绝写入的规则。
    refuse_writing_on_windows(read_only_folder)

    outcomes = dict(every_operation(book_at(book)))

    for name in ("save", "mark_exported"):
        assert isinstance(outcomes[name], StorageError), name
        assert outcomes[name].kind is StorageErrorKind.INACCESSIBLE  # type: ignore[union-attr]
    assert len(outcomes["trades"]) == 4  # type: ignore[arg-type]
    assert book.read_bytes() == before
    assert sorted(path.name for path in read_only_folder.iterdir()) == ["book.sqlite3"]


def test_a_book_whose_folder_is_a_file_is_inaccessible(tmp_path: Path) -> None:
    """小账该在的文件夹位置上是一个普通文件，五个操作都报 INACCESSIBLE。"""
    (tmp_path / "data").write_text("a file where the folder should be", encoding="utf-8")

    for name, outcome in every_operation(book_at(tmp_path / "data" / "book.sqlite3")):
        assert isinstance(outcome, StorageError), name
        assert outcome.kind is StorageErrorKind.INACCESSIBLE, (name, outcome)


def test_a_read_only_book_is_read_but_never_written(tmp_path: Path) -> None:
    """小账文件本身是只读的：保存报 INACCESSIBLE，列买卖还读得到四笔。"""
    book = tmp_path / "book.sqlite3"
    saved_book(book)
    book.chmod(stat.S_IRUSR)
    try:
        outcomes = dict(every_operation(book_at(book)))
    finally:
        book.chmod(stat.S_IRUSR | stat.S_IWUSR)

    assert outcomes["save"].kind is StorageErrorKind.INACCESSIBLE  # type: ignore[union-attr]
    assert len(outcomes["trades"]) == 4  # type: ignore[arg-type]


def test_the_wait_for_a_busy_book_is_a_number_of_seconds(tmp_path: Path) -> None:
    """等小账的秒数传 -1 或 nan 报 ValueError，传 True 报 TypeError，也没建出小账文件。"""
    for wait, error in ((-1, ValueError), (float("nan"), ValueError), (True, TypeError)):
        with pytest.raises(error):
            SqliteStore(tmp_path / "book.sqlite3", busy_timeout_seconds=wait)
    assert not (tmp_path / "book.sqlite3").exists()


def test_no_exception_of_sqlite3_leaves_the_plug(tmp_path: Path) -> None:
    """小账的路径上其实是个文件夹，五个操作都报存储接口的错，错的成因里没有 sqlite3 的异常。"""
    folder = tmp_path / "folder.sqlite3"
    folder.mkdir()

    for name, outcome in every_operation(book_at(folder)):
        assert isinstance(outcome, StorageError), name
        assert not isinstance(outcome.__cause__, sqlite3.Error)
    assert os.listdir(folder) == []
