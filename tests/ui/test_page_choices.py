"""这个文件测 Record 页上一段话定下来后的几个选择：「Don't save」、「Discard all」、再打新的一段。

表里某笔看着不对，可以只把它留出小账，也可以整段丢掉。
小账是手自己存在本机的那份买卖记录。
上一段还没存也没丢时再打新的一段，页面会拒绝并说明，不会悄悄丢掉或存下。
还测小账出故障时页面不崩。
它存在是为了防这些选择把不该动的买卖存了、丢了。话和回复都是编的。
"""

from __future__ import annotations

from pathlib import Path

from ledger_hand.core.book import Listing
from ledger_hand.ports import StorageErrorKind
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import (
    DISCARD_KEY,
    SAVE_KEY,
    button,
    dont_save_key,
    open_page,
    press,
    program_said,
    send,
)
from tests.ui.app_harness import table as shown_table

SPOT = screened(("spot_trade", "Bought 0.02 BTC"))
# 两笔买卖（买 0.02 BTC、卖 1.5 ETH），要的信息都齐，不用追问。
COMPLETE = (
    "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT; sold 1.5 ETH at 3,180 yesterday, fee 2 USDT"
)
COMPLETE_ROWS = table(
    row(
        side="buy",
        coin="BTC",
        quantity="0.02 BTC",
        price="94,900",
        fee="1 USDT",
        time="yesterday",
    ),
    row(
        side="sell",
        coin="ETH",
        quantity="1.5 ETH",
        price="3,180",
        fee="2 USDT",
        time="yesterday",
    ),
)
ANOTHER = "Sold 3 SOL at 150 today, fee 0.1 USDT"


def complete_two() -> RoutedModel:
    """这个函数造一个假模型：把 `COMPLETE` 那段话读成齐全的两笔买卖。"""
    return RoutedModel(screen=[SPOT], extraction=[COMPLETE_ROWS])


def book_at(tmp_path: Path) -> SqliteStore:
    """这个函数在临时文件夹里造一份小账文件，供测试存买卖。"""
    return SqliteStore(tmp_path / "book.sqlite3")


def saved_coins(book: SqliteStore) -> list[str]:
    """这个函数列出小账里已存的每笔买卖的币种；小账文件还没建出来就是空的。"""
    if not book.path.exists():
        return []
    return [listed.trade.record.coin for listed in book.trades(Listing.ALL)]


def test_two_complete_trades_ask_nothing_and_each_can_be_left_out(tmp_path: Path) -> None:
    """两笔齐全的买卖不追问，表里都是「complete」，两笔各自的「Don't save」和「Save」都能点。

    程序最后一句话以「Every trade is settled; 2 will be saved.」开头。
    """
    model = complete_two()

    page = send(open_page(model, book_at(tmp_path)), COMPLETE)

    assert len(model.questions.calls) == 0
    assert [r["Status"] for r in shown_table(page)] == ["complete", "complete"]
    assert not button(page, dont_save_key(1)).disabled
    assert not button(page, dont_save_key(2)).disabled
    assert not button(page, SAVE_KEY).disabled
    assert program_said(page)[-1].startswith("Every trade is settled; 2 will be saved.")


def test_dont_save_keeps_that_trade_out_of_the_book(tmp_path: Path) -> None:
    """点第 2 笔（ETH）的「Don't save #2」，那笔变成「left out」，它的按钮变灰。

    再点「Save」，程序说存了 1 笔，小账里只有 BTC 那笔。
    """
    book = book_at(tmp_path)
    page = press(send(open_page(complete_two(), book), COMPLETE), dont_save_key(2))

    assert not page.exception
    assert program_said(page)[-1] == "Trade 2 will not be saved."
    assert [r["Status"] for r in shown_table(page)] == ["complete", "left out"]
    assert button(page, dont_save_key(2)).disabled
    assert not button(page, dont_save_key(1)).disabled

    page = press(page, SAVE_KEY)

    assert program_said(page)[-1].startswith("Saved 1 trade(s)")
    assert saved_coins(book) == ["BTC"]


def test_with_every_trade_left_out_nothing_can_be_saved(tmp_path: Path) -> None:
    """两笔都点了「Don't save」后，「Save」变灰，「Discard all」还能点。

    程序最后一句话含「Nothing is left to save」。
    """
    page = send(open_page(complete_two(), book_at(tmp_path)), COMPLETE)

    page = press(press(page, dont_save_key(1)), dont_save_key(2))

    assert button(page, SAVE_KEY).disabled
    assert not button(page, DISCARD_KEY).disabled
    assert "Nothing is left to save" in program_said(page)[-1]


def test_discard_all_drops_the_passage_and_the_book_gets_nothing(tmp_path: Path) -> None:
    """点「Discard all」，两笔买卖全丢，表空了，「Save」变灰，小账里一笔也没有。

    程序说「This passage was not saved: nothing from it is kept.」。
    """
    book = book_at(tmp_path)
    page = press(send(open_page(complete_two(), book), COMPLETE), DISCARD_KEY)

    assert not page.exception
    assert program_said(page)[-1] == "This passage was not saved: nothing from it is kept."
    assert shown_table(page) == []
    assert button(page, SAVE_KEY).disabled
    assert saved_coins(book) == []


def test_discard_all_while_a_question_waits_drops_the_passage(tmp_path: Path) -> None:
    """一段话只有一笔卖 1.5 ETH、没写手续费时，「Discard all」能点。

    点了以后表空了，程序说「This passage was not saved: nothing from it is kept.」。
    """
    passage = "Sold 1.5 ETH at 3,180 yesterday"
    reply = table(row(side="sell", coin="ETH", quantity="1.5 ETH", price="3,180", time="yesterday"))
    page = send(
        open_page(RoutedModel(screen=[SPOT], extraction=[reply]), book_at(tmp_path)), passage
    )
    assert not button(page, DISCARD_KEY).disabled

    page = press(page, DISCARD_KEY)

    assert shown_table(page) == []
    assert program_said(page)[-1] == "This passage was not saved: nothing from it is kept."


def test_a_new_passage_while_the_last_is_not_saved_is_not_taken(tmp_path: Path) -> None:
    """上一段（BTC 和 ETH 两笔）还没存时再打新的一段，页面拒绝，表里还是那两笔。

    程序的话以「The last passage is not saved yet」开头，点名「Save」和「Discard all」。
    """
    model = complete_two()
    book = book_at(tmp_path)
    page = send(open_page(model, book), COMPLETE)

    page = send(page, ANOTHER)

    assert not page.exception
    message = program_said(page)[-1]
    assert message.startswith("The last passage is not saved yet")
    assert "Save" in message and "Discard all" in message
    assert len(model.screen.calls) == 1
    assert [r["Coin"] for r in shown_table(page)] == ["BTC", "ETH"]
    assert not button(page, SAVE_KEY).disabled
    assert not button(page, DISCARD_KEY).disabled
    assert saved_coins(book) == []

    page = press(page, SAVE_KEY)

    assert saved_coins(book) == ["BTC", "ETH"]


def test_a_new_passage_after_discarding_is_taken(tmp_path: Path) -> None:
    """点「Discard all」丢掉上一段后，再打卖 3 SOL 的新一段，表里只有 SOL 这一笔。"""
    another = table(
        row(side="sell", coin="SOL", quantity="3 SOL", price="150", fee="0.1 USDT", time="today")
    )
    model = RoutedModel(screen=[SPOT, SPOT], extraction=[COMPLETE_ROWS, another])
    page = press(send(open_page(model, book_at(tmp_path)), COMPLETE), DISCARD_KEY)

    page = send(page, ANOTHER)

    assert [r["Coin"] for r in shown_table(page)] == ["SOL"]


# --- 小账出故障时 -------------------------------------------------------------


def test_a_book_that_cannot_be_read_stops_the_passage_before_the_model(tmp_path: Path) -> None:
    """小账读不了（先查以前存过没有时被锁住），这段话不被接收，页面不报异常。

    程序的话以「The passage was not taken: the book could not」开头，模型没被问，表是空的。
    """
    book = MemoryStore()
    book.fail_next("earlier_saves", StorageErrorKind.LOCKED)
    model = complete_two()

    page = send(open_page(model, book), COMPLETE)

    assert not page.exception
    assert program_said(page)[-1].startswith("The passage was not taken: the book could not")
    assert len(model.screen.calls) == 0
    assert shown_table(page) == []


def test_a_save_that_fails_keeps_the_passage_so_save_can_be_pressed_again() -> None:
    """点「Save」时小账被锁住，页面不报异常，两笔还在表里，「Save」还能点。

    程序说「Nothing was saved: the book could not be used」。再点一次就存下了 2 笔。
    """
    book = MemoryStore()
    page = send(open_page(complete_two(), book), COMPLETE)
    book.fail_next("save", StorageErrorKind.LOCKED)

    page = press(page, SAVE_KEY)

    assert not page.exception
    assert program_said(page)[-1].startswith("Nothing was saved: the book could not be used")
    assert [r["Coin"] for r in shown_table(page)] == ["BTC", "ETH"]
    assert not button(page, SAVE_KEY).disabled

    page = press(page, SAVE_KEY)

    assert program_said(page)[-1].startswith("Saved 2 trade(s)")
    assert [listed.trade.record.coin for listed in book.trades(Listing.ALL)] == ["BTC", "ETH"]
