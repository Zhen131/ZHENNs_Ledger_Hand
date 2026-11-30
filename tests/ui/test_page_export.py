"""这个文件测 Record 页上的 Export：写出的文件、页面说的话、标记，和按钮旁的红字警告。

点「Export」把还没导出的已保存买卖写进导出文件夹的新文件。页面说文件在哪、几笔，并标上已导出。
再点一次就说没有新东西。导出被拒或文件写不出来时，页面说清原因，什么都不标。
按钮旁的红字警告（先别把这个文件导入账本）不管发生什么都在。
小账是手自己存在本机的那份买卖记录。
它存在是为了防导出漏标、错标，或警告不见了。话和回复都是编的。
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from streamlit.testing.v1 import AppTest

from ledger_hand.core.book import Listing
from ledger_hand.export.backup import ExportProblem
from ledger_hand.ports import StorageErrorKind, StoragePort
from ledger_hand.settings import DataPlaces
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.ui.export_panel import EXPORT_KEY, WARNING
from ledger_hand.ui.session import PARTS_KEY
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import SAVE_KEY, button, open_page, press, send
from tests.ui.page_harness import note, open_with, warning

SPOT = screened(("spot_trade", "Bought 0.02 BTC"))
COMPLETE = (
    "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT; sold 1.5 ETH at 3,180 yesterday, fee 2 USDT"
)
COMPLETE_ROWS = table(
    row(
        side="buy", coin="BTC", quantity="0.02 BTC", price="94,900", fee="1 USDT", time="yesterday"
    ),
    row(side="sell", coin="ETH", quantity="1.5 ETH", price="3,180", fee="2 USDT", time="yesterday"),
)
# 比平时的「现在」（10 月 7 日 21:00）早两天，这样买卖那天（10 月 6 日）算在今天之后。
EARLIER = datetime(2026, 10, 5, 21, 0, tzinfo=ZoneInfo("Europe/Budapest"))


def two_complete() -> RoutedModel:
    """这个函数造一个假模型：把 `COMPLETE` 那段话读成齐全的两笔买卖。"""
    return RoutedModel(screen=[SPOT], extraction=[COMPLETE_ROWS])


def saved_two(book: StoragePort, data: Path) -> AppTest:
    """这个函数造出一个页面：两笔买卖已存进小账，一笔也没导出。"""
    page = press(send(open_with(two_complete(), book, data), COMPLETE), SAVE_KEY)
    assert len(book.trades(Listing.NOT_EXPORTED)) == 2
    return page


def pending(book: StoragePort) -> int:
    """这个函数数出小账里还没导出的买卖有几笔。"""
    return len(book.trades(Listing.NOT_EXPORTED))


def exports(data: Path) -> list[Path]:
    """这个函数列出导出文件夹里的文件；文件夹还没建出来就是空的。"""
    folder = DataPlaces(data).exports
    return sorted(folder.iterdir()) if folder.is_dir() else []


def with_clock(page: AppTest, moment: datetime) -> AppTest:
    """这个函数把页面里的时钟拨到 `moment`，其余零件不变。"""
    parts = page.session_state[PARTS_KEY]
    page.session_state[PARTS_KEY] = dataclasses.replace(parts, clock=lambda: moment)
    return page


# --- 导出两笔，再点就没有新的 --------------------------------------------------


def test_export_writes_the_two_saved_trades_says_where_and_marks_them(tmp_path: Path) -> None:
    """已存两笔买卖（BTC、ETH）时点「Export」，导出文件夹里多出一个文件，两笔都标上已导出。

    页面说导出了 2 笔和文件位置，文件里是这两笔的编号。再点一次，说没有新东西，也没有新文件。
    """
    data = tmp_path / "data"
    book = SqliteStore(DataPlaces(data).book)
    page = saved_two(book, data)
    identifiers = [listed.trade.id for listed in book.trades(Listing.ALL)]

    page = press(page, EXPORT_KEY)

    assert not page.exception
    (written,) = exports(data)
    assert written.parent == DataPlaces(data).exports
    assert "incremental" in written.name
    assert note(page) == (
        "success",
        f"Exported 2 trade(s) to {written}. They are marked as exported, so the next export "
        "leaves them out.",
    )
    assert pending(book) == 0
    assert all(listed.exported for listed in book.trades(Listing.ALL))
    held = json.loads(written.read_text(encoding="utf-8"))
    assert sorted(trade["id"] for trade in held["ledgerData"]["trades"]) == sorted(identifiers)
    assert warning(page) == f":red[{WARNING}]"

    page = press(page, EXPORT_KEY)

    assert not page.exception
    tone, words = note(page) or ("", "")
    assert tone == "info"
    assert words.startswith("Nothing new to export")
    assert exports(data) == [written]
    assert warning(page) == f":red[{WARNING}]"


def test_with_nothing_saved_export_says_there_is_nothing_new(tmp_path: Path) -> None:
    """小账里什么都没存时点「Export」，页面说「Nothing new to export」，没有写出文件。"""
    data = tmp_path / "data"
    page = press(open_with(RoutedModel(), SqliteStore(DataPlaces(data).book), data), EXPORT_KEY)

    assert not page.exception
    assert note(page) == (
        "info",
        "Nothing new to export: every saved trade has been exported already, so no file was "
        "written.",
    )
    assert exports(data) == []


# --- 不管发生什么，警告都在按钮旁边 ----------------------------------------------


def test_the_warning_says_not_to_import_the_file_and_why() -> None:
    """警告原文以「Do not import this file into the ledger yet」开头，并说导入会换掉整本账本。"""
    assert WARNING.startswith("Do not import this file into the ledger yet")
    assert "replaces the whole ledger" in WARNING


def test_the_warning_stands_beside_export_before_during_and_after(tmp_path: Path) -> None:
    """刚打开、发了一段还在追问的话、点了「Export」、再点一次，这四个时刻红字警告都一样。"""
    data = tmp_path / "data"
    book = SqliteStore(DataPlaces(data).book)
    asking = "Sold 1.5 ETH at 3,180 yesterday"
    reply = table(row(side="sell", coin="ETH", quantity="1.5 ETH", price="3,180", time="yesterday"))
    page = open_with(RoutedModel(screen=[SPOT], extraction=[reply]), book, data)
    seen = [warning(page)]

    page = send(page, asking)
    seen.append(warning(page))
    page = press(page, EXPORT_KEY)
    seen.append(warning(page))
    (data / "exports").mkdir(parents=True, exist_ok=True)
    seen.append(warning(press(page, EXPORT_KEY)))

    assert seen == [f":red[{WARNING}]"] * 4


def test_without_a_data_folder_export_cannot_be_pressed(tmp_path: Path) -> None:
    """页面没有数据文件夹时，「Export」按钮是灰的，红字警告还在。"""
    page = open_page(RoutedModel(), SqliteStore(tmp_path / "book.sqlite3"))

    assert button(page, EXPORT_KEY).disabled
    assert warning(page) == f":red[{WARNING}]"


# --- 被拒或没写出来：每条原因都说，什么都不标 ---------------------------------------


def test_an_export_refused_gives_every_reason_and_marks_nothing(tmp_path: Path) -> None:
    """时钟拨到买卖那天之前，点「Export」被拒：红字先说什么都没导出、没标记。

    再每笔买卖一行说原因（两笔，两行）。两笔都还没导出，也没有文件。
    """
    data = tmp_path / "data"
    book = SqliteStore(DataPlaces(data).book)
    page = with_clock(saved_two(book, data), EARLIER)
    identifiers = sorted(listed.trade.id for listed in book.trades(Listing.ALL))

    page = press(page, EXPORT_KEY)

    assert not page.exception
    tone, words = note(page) or ("", "")
    assert tone == "error"
    first, *reasons = words.split("\n")
    assert first.startswith("Nothing was exported and nothing was marked as exported")
    assert sorted(reasons) == sorted(
        f"• {ExportProblem.DATED_AFTER_TODAY.value}: {identifier}" for identifier in identifiers
    )
    assert pending(book) == 2
    assert exports(data) == []


def test_an_export_file_that_cannot_be_written_marks_nothing(tmp_path: Path) -> None:
    """导出文件夹的位置上已有一个同名文件时，点「Export」写不出文件，红字说原因。

    两笔都还没标已导出，那个挡路的文件原样没动。
    """
    data = tmp_path / "data"
    book = SqliteStore(DataPlaces(data).book)
    page = saved_two(book, data)
    in_the_way = DataPlaces(data).exports
    in_the_way.write_text("a file where the exports folder belongs", encoding="utf-8")

    page = press(page, EXPORT_KEY)

    assert not page.exception
    tone, words = note(page) or ("", "")
    assert tone == "error"
    assert words.startswith(
        "Nothing was exported and nothing was marked as exported. The file could not be written."
    )
    assert pending(book) == 2
    assert in_the_way.read_text(encoding="utf-8") == "a file where the exports folder belongs"


def test_a_file_written_but_not_marked_says_where_it_is_and_that_it_comes_again(
    tmp_path: Path,
) -> None:
    """文件写出来了，但小账被锁住没能标已导出。红字说文件在哪、下次导出会再写这两笔。

    话里还说小账被另一个程序占着；小账里两笔仍是没导出。
    """
    data = tmp_path / "data"
    book = MemoryStore()
    page = saved_two(book, data)
    book.fail_next("mark_exported", StorageErrorKind.LOCKED)

    page = press(page, EXPORT_KEY)

    assert not page.exception
    (written,) = exports(data)
    tone, words = note(page) or ("", "")
    assert tone == "error"
    assert words.startswith(f"The file was written to {written}, but its trades could not be")
    assert "next export writes them again" in words
    assert "in use by another program" in words
    assert pending(book) == 2


def test_a_book_that_cannot_be_read_exports_nothing(tmp_path: Path) -> None:
    """小账被锁住读不出买卖时点「Export」，红字说什么都没导出、小账被另一个程序占着。

    没有写出文件，两笔仍是没导出。
    """
    data = tmp_path / "data"
    book = MemoryStore()
    page = saved_two(book, data)
    book.fail_next("trades", StorageErrorKind.LOCKED)

    page = press(page, EXPORT_KEY)

    assert not page.exception
    tone, words = note(page) or ("", "")
    assert tone == "error"
    assert words.startswith(
        "Nothing was exported: the book could not be used. The book is in use by another program"
    )
    assert exports(data) == []
    assert pending(book) == 2
