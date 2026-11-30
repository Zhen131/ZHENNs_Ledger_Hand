"""这个文件测小账的升级脚本：编号从 1 起不缺号，每一步要么全做成，要么一点不做。
小账是手自己存在本机的那份买卖记录。
脚本文件从文件夹里直接列出来。
所以放在那里却没登记、或登记了却不在，都会被查出。
从空文件一个个跑完脚本，得到的表必须和当前版本的新小账一模一样。
它存在是为了防加了升级脚本却忘了登记，或升级中途失败把小账弄成半新半旧。
"""

from __future__ import annotations

import importlib
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from ledger_hand.core.book import Listing
from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage import book_file
from ledger_hand.storage.book_file import APPLICATION_ID, BOOK_VERSION, expected_schema
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.storage.upgrades import UPGRADES, Upgrade

UPGRADES_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand" / "storage" / "upgrades"
SCRIPT_NAME = re.compile(r"upgrade_(\d{4})\.py")


def script_numbers() -> list[int]:
    """这个函数从升级脚本文件夹里列出脚本的编号，从小到大排好。

    文件夹里出现别的文件（`__init__.py` 和缓存文件夹除外），测试就失败。
    """
    numbers = []
    for path in UPGRADES_DIR.iterdir():
        found = SCRIPT_NAME.fullmatch(path.name)
        if found is not None:
            numbers.append(int(found.group(1)))
        else:
            assert path.name in {"__init__.py", "__pycache__"}, path.name
    return sorted(numbers)


def schema_of(connection: sqlite3.Connection) -> tuple[tuple[object, ...], ...]:
    """这个函数读出一个小账里全部的表和索引的定义。"""
    rows = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    ).fetchall()
    return tuple(tuple(row) for row in rows)


def test_the_scripts_are_numbered_from_one_with_no_gap() -> None:
    """脚本的编号是 1、2、3 这样从 1 起连着排，中间不缺号，至少有第一号脚本。"""
    numbers = script_numbers()

    assert numbers == list(range(1, len(numbers) + 1))
    assert numbers, "there is at least the first script"


def test_every_script_is_registered_in_order_with_its_own_statements() -> None:
    """文件夹里的每个脚本都按编号登记了，登记的编号和语句和脚本文件里的一模一样。"""
    numbers = script_numbers()

    assert [upgrade.number for upgrade in UPGRADES] == numbers
    for upgrade in UPGRADES:
        module = importlib.import_module(
            f"ledger_hand.storage.upgrades.upgrade_{upgrade.number:04d}"
        )
        assert upgrade.number == module.NUMBER
        assert upgrade.statements == module.STATEMENTS


def test_the_book_version_is_the_number_of_the_last_script() -> None:
    """小账的当前版本号，等于最后一个脚本的编号，也等于脚本的个数。"""
    assert BOOK_VERSION == UPGRADES[-1].number == len(UPGRADES)


def test_the_scripts_run_one_by_one_from_an_empty_file_give_a_new_books_tables(
    tmp_path: Path,
) -> None:
    """从空文件起，手工一个个跑完脚本得到的表，等于新建一本小账的表。
    也等于该版本应有的表。
    """
    by_hand = sqlite3.connect(tmp_path / "by-hand.sqlite3", isolation_level=None)
    try:
        for upgrade in UPGRADES:
            by_hand.execute("BEGIN")
            for statement in upgrade.statements:
                by_hand.execute(statement)
            by_hand.execute("COMMIT")
        stepped = schema_of(by_hand)
    finally:
        by_hand.close()
    new = tmp_path / "new.sqlite3"
    SqliteStore(new).trades(Listing.ALL)
    made = sqlite3.connect(new)
    try:
        assert schema_of(made) == stepped == expected_schema(BOOK_VERSION)
    finally:
        made.close()


def test_the_tables_hold_no_floating_point_column() -> None:
    """当前版本的表定义里，没有 REAL、FLOAT、DOUBLE 这些浮点数的列，并且三张表都是 STRICT。"""
    sql = " ".join(str(row[3]) for row in expected_schema(BOOK_VERSION) if row[3] is not None)

    assert "REAL" not in sql.upper()
    assert "FLOAT" not in sql.upper()
    assert "DOUBLE" not in sql.upper()
    assert sql.count("STRICT") == 3


@pytest.fixture
def one_more_upgrade(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """这个夹具造一个多出来的升级：它的最后一条语句会失败，就好像当前版本是 BOOK_VERSION 加 1。"""
    broken = Upgrade(
        BOOK_VERSION + 1,
        ("CREATE TABLE added (value TEXT) STRICT", "INSERT INTO nowhere VALUES (1)"),
    )
    monkeypatch.setattr(book_file, "UPGRADES", (*UPGRADES, broken))
    monkeypatch.setattr(book_file, "BOOK_VERSION", BOOK_VERSION + 1)
    yield
    book_file.expected_schema.cache_clear()


def test_an_upgrade_step_that_fails_leaves_the_book_as_it_was_before_it(
    tmp_path: Path, one_more_upgrade: None
) -> None:
    """小账在当前版本，多出的升级最后一条语句失败，报 UNEXPECTED。
    小账文件的字节没变，版本号还是原来的，那一步里建的 added 表也没留下。
    """
    book = tmp_path / "book.sqlite3"
    connection = sqlite3.connect(book, isolation_level=None)
    for statement in UPGRADES[0].statements:
        connection.execute(statement)
    connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    connection.execute(f"PRAGMA user_version = {BOOK_VERSION}")
    connection.close()
    before = book.read_bytes()

    with pytest.raises(StorageError) as raised:
        SqliteStore(book).trades(Listing.ALL)

    assert raised.value.kind is StorageErrorKind.UNEXPECTED
    assert book.read_bytes() == before
    check = sqlite3.connect(book)
    try:
        assert check.execute("PRAGMA user_version").fetchone()[0] == BOOK_VERSION
        assert "added" not in {row[1] for row in schema_of(check)}
    finally:
        check.close()


def test_an_older_book_is_brought_up_to_the_newer_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧版本的小账，遇上多出一个只建 added 表的新升级，打开时被升到新版本。
    升完版本号加 1，里面多了 added 表，原来的买卖列表仍是空的。
    """
    book = tmp_path / "book.sqlite3"
    SqliteStore(book).trades(Listing.ALL)
    added = Upgrade(BOOK_VERSION + 1, ("CREATE TABLE added (value TEXT) STRICT",))
    monkeypatch.setattr(book_file, "UPGRADES", (*UPGRADES, added))
    monkeypatch.setattr(book_file, "BOOK_VERSION", BOOK_VERSION + 1)
    try:
        assert SqliteStore(book).trades(Listing.ALL) == ()
        check = sqlite3.connect(book)
        try:
            assert check.execute("PRAGMA user_version").fetchone()[0] == BOOK_VERSION + 1
            assert "added" in {row[1] for row in schema_of(check)}
        finally:
            check.close()
    finally:
        book_file.expected_schema.cache_clear()
