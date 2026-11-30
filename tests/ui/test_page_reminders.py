"""这个文件测 Record 页的两种提醒，两种都不拦着不让存。

一种是以前存过的话又打了一遍：聊天里说哪天存的、几笔，这段话还能回答、还能再存。
另一种是手续费用第三种币付，既不是 USDT，也不是买卖的那个币。
表里那一行和聊天都说，账本照收这笔买卖，但算成本时不计这笔手续费。
用 USDT 或买卖的那个币付手续费，就不提醒。
它存在是为了防提醒漏了、多了，或者提醒变成了拦路。话和回复都是编的。
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ledger_hand.core.book import Listing
from ledger_hand.settings import DataPlaces
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.ui.preview import FEE_LEFT_OUT_MARK
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import SAVE_KEY, button, press, program_said, send
from tests.ui.app_harness import table as shown_table
from tests.ui.page_harness import open_with

SPOT = screened(("spot_trade", "Bought 0.02 BTC"))
TWO = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT; sold 1.5 ETH at 3,180 yesterday"
TWO_ROWS = table(
    row(
        side="buy", coin="BTC", quantity="0.02 BTC", price="94,900", fee="1 USDT", time="yesterday"
    ),
    row(side="sell", coin="ETH", quantity="1.5 ETH", price="3,180", time="yesterday"),
)
DUPLICATE = "Possible duplicate: this passage, or one that differs from it only in spacing or "


def book_in(tmp_path: Path) -> SqliteStore:
    """这个函数在临时的数据文件夹里造一份小账文件。

    小账是手自己存在本机的那份买卖记录。
    """
    return SqliteStore(DataPlaces(tmp_path / "data").book)


def saved(book: SqliteStore) -> int:
    """这个函数数出小账里已存的买卖有几笔；小账文件还没建出来就是 0。"""
    return len(book.trades(Listing.ALL)) if book.path.exists() else 0


def recorded_twice(tmp_path: Path, again: str) -> tuple[AppTest, SqliteStore]:
    """这个函数造出一个页面：先把 `TWO` 那段话补上手续费存进小账，再打一遍 `again`。"""
    book = book_in(tmp_path)
    model = RoutedModel(screen=[SPOT, SPOT], extraction=[TWO_ROWS, TWO_ROWS])
    page = send(open_with(model, book, tmp_path / "data"), TWO)
    page = press(send(page, "2 USDT"), SAVE_KEY)
    assert saved(book) == 2
    return send(page, again), book


# --- 同一段话再打一遍 -----------------------------------------------------------------


def test_a_passage_saved_before_is_said_with_its_day_and_count_and_can_be_saved_again(
    tmp_path: Path,
) -> None:
    """存过的那段话原样再打一遍，聊天里先提醒「was saved before: on 2026-10-07, 2 trade(s)」。

    接着照常追问第 2 笔的手续费；回答并点「Save」后又存下 2 笔，小账里共 4 笔。
    """
    page, book = recorded_twice(tmp_path, TWO)

    assert not page.exception
    *_, reminder, question = program_said(page)
    assert reminder == (
        f"{DUPLICATE}full-width characters, was saved before: on 2026-10-07, 2 trade(s). "
        "Nothing is held back for it; Save keeps its trades again."
    )
    assert question.startswith("[Trade 2 of 2: fee] ")

    page = press(send(page, "2 USDT"), SAVE_KEY)

    assert program_said(page)[-1].startswith("Saved 2 trade(s)")
    assert saved(book) == 4


def test_the_same_passage_spaced_differently_is_reminded_too(tmp_path: Path) -> None:
    """把存过的那段话里每个空格换成两个空格再打，聊天里照样有「Possible duplicate」提醒。"""
    page, _ = recorded_twice(tmp_path, TWO.replace(" ", "  "))

    assert any(said.startswith(DUPLICATE) for said in program_said(page))


def test_a_passage_never_saved_brings_no_reminder(tmp_path: Path) -> None:
    """小账里没存过这段话时，聊天里没有「Possible duplicate」提醒。"""
    model = RoutedModel(screen=[SPOT], extraction=[TWO_ROWS])

    page = send(open_with(model, book_in(tmp_path), tmp_path / "data"), TWO)

    assert not any(said.startswith(DUPLICATE) for said in program_said(page))


def test_two_earlier_saves_are_both_named(tmp_path: Path) -> None:
    """同一段话已存过两次，第三次再打，最后一条提醒把两次都点名（都是 10 月 7 日、2 笔）。"""
    book = book_in(tmp_path)
    model = RoutedModel(screen=[SPOT] * 3, extraction=[TWO_ROWS] * 3)
    page = open_with(model, book, tmp_path / "data")
    for _ in range(2):
        page = press(send(send(page, TWO), "2 USDT"), SAVE_KEY)

    page = send(page, TWO)

    reminders = [said for said in program_said(page) if said.startswith(DUPLICATE)]
    assert "saved before: on 2026-10-07, 2 trade(s); on 2026-10-07, 2 trade(s)." in reminders[-1]


# --- 手续费用第三种币付 ---------------------------------------------------------------

THREE = (
    "Yesterday bought 0.5 ETH at 3,420, fee 0.001 BNB; bought 0.02 BTC at 94,900, fee 1 USDT; "
    "bought 3 SOL at 150, fee 0.01 SOL"
)
THREE_ROWS = table(
    row(
        side="buy", coin="ETH", quantity="0.5 ETH", price="3,420", fee="0.001 BNB", time="Yesterday"
    ),
    row(
        side="buy", coin="BTC", quantity="0.02 BTC", price="94,900", fee="1 USDT", time="Yesterday"
    ),
    row(side="buy", coin="SOL", quantity="3 SOL", price="150", fee="0.01 SOL", time="Yesterday"),
)
LEFT_OUT = (
    "Trade 1: its fee is paid in BNB, which is neither USDT nor ETH. The ledger takes the trade, "
    "but leaves this fee out when it works out the cost."
)


def three_trades(tmp_path: Path) -> tuple[AppTest, SqliteStore]:
    """这个函数造出一个页面：发了 `THREE` 那段话（ETH 付 BNB 手续费、BTC 付 USDT、SOL 付 SOL）。"""
    book = book_in(tmp_path)
    model = RoutedModel(screen=[SPOT], extraction=[THREE_ROWS])
    return send(open_with(model, book, tmp_path / "data"), THREE), book


def test_only_the_fee_in_a_third_coin_is_marked_in_its_row(tmp_path: Path) -> None:
    """三笔买卖都是「complete」，只有用 BNB 付手续费的 ETH 那行，「Fee coin」带提醒记号。

    用 USDT 付的 BTC 那行和用 SOL 付的 SOL 那行都没有记号。
    """
    page, _ = three_trades(tmp_path)

    assert not page.exception
    rows = shown_table(page)
    assert [r["Status"] for r in rows] == ["complete"] * 3
    assert [r["Fee coin"] for r in rows] == [f"BNB{FEE_LEFT_OUT_MARK}", "USDT", "SOL"]
    assert [r["Fee"] for r in rows] == ["0.001", "1", "0.01"]


def test_the_reminder_is_said_under_the_table_and_in_the_chat_for_that_trade_only(
    tmp_path: Path,
) -> None:
    """表下面的小字和聊天里最后一条话，都只就第 1 笔（ETH，BNB 手续费）提醒一次。

    话说账本照收这笔买卖，但算成本时不计这笔手续费。
    """
    page, _ = three_trades(tmp_path)

    captions = [str(c.value) for c in page.caption]
    assert [c for c in captions if "neither USDT nor" in c] == [LEFT_OUT]
    said = program_said(page)[-1]
    assert LEFT_OUT in said
    assert said.count("neither USDT nor") == 1


def test_the_reminder_holds_nothing_back(tmp_path: Path) -> None:
    """有第三种币的提醒时「Save」仍能点，点了存下 3 笔。

    小账里三笔的手续费币种依次是 BNB（0.001）、USDT（1）、SOL（0.01）。
    """
    page, book = three_trades(tmp_path)
    assert not button(page, SAVE_KEY).disabled

    page = press(page, SAVE_KEY)

    assert program_said(page)[-1].startswith("Saved 3 trade(s)")
    fees = [(t.trade.record.fee_coin, str(t.trade.record.fee)) for t in book.trades(Listing.ALL)]
    assert fees == [("BNB", "0.001"), ("USDT", "1"), ("SOL", "0.01")]
