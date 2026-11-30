"""这个文件测版本 1 的黄金小账：现在的程序还读得了它，它的文字版也和它一致。
小账是手自己存在本机的那份买卖记录。
黄金小账是提交过的 SQLite 文件，提交后永不改动，`golden_book` 写明里面有什么。
它存在是为了防程序升级后，读不懂以前存下的小账，或者读的过程里改了它。
凡是要打开小账的测试，都先把它复制进临时文件夹。
它们只打开复制品，已提交的文件一字节不动。
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

from ledger_hand.core.book import EarlierSave, Listing
from ledger_hand.flows.fingerprint import passage_fingerprint
from ledger_hand.storage.book_file import APPLICATION_ID
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.storage import golden_book as golden

BOOK = golden.GOLDEN_DIR / "book-v1.sqlite3"
DUMP = golden.GOLDEN_DIR / "book-v1.sql"
# 这两个文件提交时的 SHA-256 哈希值。黄金样例永远不改。
BOOK_SHA256 = "ceb255aceea48631e0a30f499c400281676029e102d7103427268ef92b6ad7b2"
DUMP_SHA256 = "3eda7b20eebe87a9bb3ea2553023b5ec756f56e70934f627dfee94917d791507"
TABLES = ("passages", "trades", "confirmed_coins")


def copy_of(source: Path, folder: Path) -> Path:
    """这个函数把 `source` 复制进 `folder`，返回复制品的路径。"""
    target = folder / source.name
    shutil.copyfile(source, target)
    return target


def contents(connection: sqlite3.Connection) -> dict[str, object]:
    """这个函数读出一个小账的表结构，和三张表里的全部行，用来比较两个小账。"""
    schema = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    ).fetchall()
    rows = {
        table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
        for table in TABLES
    }
    return {"schema": schema, **rows}


def test_both_files_are_still_the_bytes_that_were_committed() -> None:
    """黄金小账和它的文字版，哈希值都和提交时记下的一致，没被改过。"""
    assert hashlib.sha256(BOOK.read_bytes()).hexdigest() == BOOK_SHA256
    assert hashlib.sha256(DUMP.read_bytes()).hexdigest() == DUMP_SHA256


def test_the_current_code_reads_the_golden_book_as_it_was_written(tmp_path: Path) -> None:
    """现在的程序读复制品，读出的买卖、导出时刻、以前的存、确认的币，都和手写的值一致。
    读完以后复制品一字节没变，文件夹里也没多出别的文件。
    """
    book = copy_of(BOOK, tmp_path)
    store = SqliteStore(book)

    assert store.trades(Listing.ALL) == golden.LISTED
    assert store.trades(Listing.NOT_EXPORTED) == golden.LISTED[1:]
    assert store.confirmed_coins() == golden.COINS
    assert store.earlier_saves(golden.FINGERPRINT_A) == (
        EarlierSave(saved_at=golden.SAVED_A, trades=1),
    )
    assert store.earlier_saves(golden.FINGERPRINT_B) == (
        EarlierSave(saved_at=golden.SAVED_B, trades=2),
    )
    assert book.read_bytes() == BOOK.read_bytes()
    assert sorted(path.name for path in tmp_path.iterdir()) == [BOOK.name]


def test_the_golden_book_is_version_1_with_the_mark(tmp_path: Path) -> None:
    """黄金小账的版本号是 1，带着本程序的记号，没有空闲页。"""
    connection = sqlite3.connect(copy_of(BOOK, tmp_path))
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
        assert connection.execute("PRAGMA freelist_count").fetchone()[0] == 0
    finally:
        connection.close()


def test_the_fingerprints_in_the_golden_book_are_the_ones_the_program_works_out() -> None:
    """那两段原话，程序现在算出的指纹，和黄金小账里记的一致。"""
    assert passage_fingerprint(golden.PASSAGE_A) == golden.FINGERPRINT_A
    assert passage_fingerprint(golden.PASSAGE_B) == golden.FINGERPRINT_B


def test_the_dump_makes_the_same_tables_and_rows_as_the_book(tmp_path: Path) -> None:
    """把文字版在内存里跑一遍，造出的表结构和三张表的行，都和黄金小账一致，买卖共 3 笔。
    不拿文字版的文字去和新导出的文字比，只比造出来的表和行。
    """
    from_dump = sqlite3.connect(":memory:")
    from_file = sqlite3.connect(copy_of(BOOK, tmp_path))
    try:
        from_dump.executescript(DUMP.read_text(encoding="utf-8"))
        assert contents(from_dump) == contents(from_file)
        assert len(contents(from_file)["trades"]) == 3  # type: ignore[arg-type]
    finally:
        from_dump.close()
        from_file.close()


def test_the_golden_book_covers_what_it_says_it_covers() -> None:
    """黄金小账的三笔买卖，要把该覆盖的情形都包进去。
    精度有天、分钟、秒，数量和成交金额各算出一次，手续费有 USDT、BNB、0，只有第一笔导出过。
    平台、备注有写有没写，确认的币只有 PIKA，有一笔买卖用到它。
    """
    records = [entry.trade.record for entry in golden.LISTED]
    precisions = {record.occurred.precision.value for record in records}
    derived = {None if record.derived is None else record.derived.value for record in records}

    assert precisions == {"day", "minute", "second"}
    assert derived == {"quantity", "total", None}
    assert {record.fee_coin for record in records} == {"USDT", "BNB"}
    assert any(record.fee == 0 for record in records)
    assert [entry.exported for entry in golden.LISTED] == [True, False, False]
    assert {record.platform is None for record in records} == {True, False}
    assert {record.note is None for record in records} == {True, False}
    assert [coin.symbol for coin in golden.COINS] == ["PIKA"]
    assert "PIKA" in {record.coin for record in records}
