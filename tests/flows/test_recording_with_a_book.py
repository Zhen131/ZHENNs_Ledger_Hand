"""这个文件测给了小账时记一段话：提醒以前存过，以及确认过的币。
小账是手自己存在本机的那份买卖记录。
给了小账，就查这段话以前存过没有。空格变多、全角半角不同的同一段话，也算存过。
去掉原有的空格就不算。
提醒里写着存的日期和笔数，不拦着不让记。用户确认过并存下的币，这次认得。
没给小账时，记账和以前一样，什么都不查。它存在是为了防提醒错了、漏了，或币的记忆没跟着小账走。
话是编的。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ledger_hand.core.book import EarlierSave, Listing
from ledger_hand.core.followup import ConfirmCoin
from ledger_hand.flows.exporting import ExportResult, export
from ledger_hand.flows.progress import Stage
from ledger_hand.flows.recording import finish, remove, start
from ledger_hand.flows.saving import save
from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, begin, row, screened, table, walk

SPOT = screened(("spot_trade", "买了 0.5 ETH"))
PASSAGE = "昨天买了 0.5 ETH，价格 3,420，手续费 0；卖了 2 SOL，价格 150，手续费 0.2 USDT"
ROWS = table(
    row(side="buy", coin="ETH", quantity="0.5 ETH", price="3,420", fee="0", time="昨天"),
    row(side="sell", coin="SOL", quantity="2 SOL", price="150", fee="0.2 USDT", time="昨天"),
)
SAVED_AT = NOW - timedelta(hours=2)


def model() -> RoutedModel:
    """这个函数造一个假模型，把那段话读成买 0.5 ETH、卖 2 SOL 两笔，都记全了。"""
    return RoutedModel(screen=[SPOT], extraction=[ROWS])


def book_with_the_passage_saved() -> MemoryStore:
    """这个函数造一个内存小账，里面存着那段话的两笔，存的时间是「现在」往前 2 小时。"""
    book = MemoryStore()
    save(finish(begin(PASSAGE, model())), book, now=SAVED_AT)
    book.calls.clear()
    return book


# --- 提醒 ------------------------------------------------------------------


@pytest.mark.parametrize(
    "again",
    [
        PASSAGE,
        f"  {PASSAGE}  ",
        PASSAGE.replace(" ", "   "),
        PASSAGE.replace("，", ",").replace("0.5", "０.５"),
        PASSAGE.replace(" ", "　", 1),
    ],
)
def test_the_same_passage_again_is_reminded_with_the_day_and_count_and_not_held_back(
    again: str,
) -> None:
    """同一段话再记一次，下面五种写法都提醒存过。
    原样；前后加空格；空格变三个；0.5 写成全角数字、逗号变英文的；一个空格换成全角空格。
    提醒写着 2026-10-07、2 笔，照样记出 2 笔，判断和读买卖各只叫了 1 次。
    """
    book = book_with_the_passage_saved()
    fake = model()

    progress = start(again, fake, now=NOW, zone=ZONE, book=book)

    assert progress.seen_before == (EarlierSave(saved_at=SAVED_AT, trades=2),)
    assert progress.seen_before[0].saved_at.astimezone(timezone.utc).date().isoformat() == (
        "2026-10-07"
    )
    assert progress.stage is Stage.REVIEWING
    assert len(progress.records) == 2
    assert len(fake.screen.calls) == 1
    assert len(fake.extraction.calls) == 1


@pytest.mark.parametrize(
    "other",
    [
        PASSAGE.replace("0.5", "0.6"),
        PASSAGE.replace("ETH", "eth"),
        PASSAGE.replace("买了 0.5", "买了0.5"),
        "前天" + PASSAGE.removeprefix("昨天"),
    ],
)
def test_another_passage_is_not_reminded(other: str) -> None:
    """改了数量（0.5 变 0.6）、把 ETH 写成小写、去掉一个空格、把「昨天」换成「前天」，就不提醒。"""
    book = book_with_the_passage_saved()

    progress = start(other, model(), now=NOW, zone=ZONE, book=book)

    assert progress.seen_before == ()


def test_every_earlier_save_is_reminded_oldest_first() -> None:
    """同一段话存过两次（第一次 2 笔，一小时后第二次 1 笔）时，两次都提醒，旧的排前面。"""
    book = book_with_the_passage_saved()
    save(finish(remove(begin(PASSAGE, model()), 1)), book, now=SAVED_AT + timedelta(hours=1))

    progress = start(PASSAGE, model(), now=NOW, zone=ZONE, book=book)

    assert progress.seen_before == (
        EarlierSave(saved_at=SAVED_AT, trades=2),
        EarlierSave(saved_at=SAVED_AT + timedelta(hours=1), trades=1),
    )


def test_the_book_is_looked_up_before_the_model_is_asked_anything() -> None:
    """开始记账时，小账被查了两样，先后是：以前存过没有，确认过哪些币。"""
    book = MemoryStore()
    fake = model()

    start(PASSAGE, fake, now=NOW, zone=ZONE, book=book)

    assert book.calls == ["earlier_saves", "confirmed_coins"]


def test_a_failing_book_is_raised_before_the_model_is_asked_anything() -> None:
    """小账查「以前存过没有」时说文件版本太新，就直接报错，错误种类照小账给的。
    判断那一步的模型一次都没叫。
    """
    book = MemoryStore()
    book.fail_next("earlier_saves", StorageErrorKind.NEWER_VERSION)
    fake = model()

    with pytest.raises(StorageError) as raised:
        start(PASSAGE, fake, now=NOW, zone=ZONE, book=book)

    assert raised.value.kind is StorageErrorKind.NEWER_VERSION
    assert fake.screen.calls == []


def test_without_a_book_nothing_is_looked_up_and_nothing_is_reminded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """没给小账时，不提醒任何事，照常进入复核，工作目录里也没有写出文件。"""
    monkeypatch.chdir(tmp_path)

    progress = start(PASSAGE, model(), now=NOW, zone=ZONE)

    assert progress.seen_before == ()
    assert progress.stage is Stage.REVIEWING
    assert list(tmp_path.iterdir()) == []


# --- 确认过并存下的币 ------------------------------------------------------

NEW_COIN = "昨天买了 100 PIKA，价格 0.5，手续费 0；又买了 2 ZORK，价格 3，手续费 0"
NEW_COIN_ROWS = table(
    row(side="buy", coin="PIKA", quantity="100 PIKA", price="0.5", fee="0", time="昨天"),
    row(side="buy", coin="ZORK", quantity="2 ZORK", price="3", fee="0", time="昨天"),
)
PIKA_AGAIN = "今天又买了 50 PIKA，价格 0.6，手续费 0"
PIKA_ROW = table(
    row(side="buy", coin="PIKA", quantity="50 PIKA", price="0.6", fee="0", time="今天")
)
ZORK_AGAIN = "今天又买了 1 ZORK，价格 3，手续费 0"
ZORK_ROW = table(row(side="buy", coin="ZORK", quantity="1 ZORK", price="3", fee="0", time="今天"))


def saved_pika_but_not_zork(book: SqliteStore) -> None:
    """这个函数先确认 PIKA 和 ZORK 两个新币，再去掉 ZORK 那一笔，只把 PIKA 那一笔存进 `book`。"""
    fake = RoutedModel(screen=[SPOT], extraction=[NEW_COIN_ROWS])
    *_, settled = walk(begin(NEW_COIN, fake), fake, "yes", "yes")
    assert [record.coin for record in settled.records] == ["PIKA", "ZORK"]
    save(finish(remove(settled, 2)), book, now=SAVED_AT)


def test_a_coin_confirmed_and_saved_is_known_after_the_book_is_opened_again(
    tmp_path: Path,
) -> None:
    """PIKA 确认过也存下了，小账重新打开后再买 PIKA，不再问是不是币，直接记下。"""
    saved_pika_but_not_zork(SqliteStore(tmp_path / "book.sqlite3"))
    reopened = SqliteStore(tmp_path / "book.sqlite3")
    fake = RoutedModel(screen=[SPOT], extraction=[PIKA_ROW])

    progress = start(PIKA_AGAIN, fake, now=NOW, zone=ZONE, book=reopened)

    assert progress.stage is Stage.REVIEWING
    assert [record.coin for record in progress.records] == ["PIKA"]


def test_a_coin_confirmed_but_not_saved_is_not_known_after_the_book_is_opened_again(
    tmp_path: Path,
) -> None:
    """ZORK 确认过但那一笔没存，小账重新打开后再买 ZORK，助手还要再问是不是币。
    小账里确认过的币只有 PIKA。
    """
    saved_pika_but_not_zork(SqliteStore(tmp_path / "book.sqlite3"))
    reopened = SqliteStore(tmp_path / "book.sqlite3")
    fake = RoutedModel(screen=[SPOT], extraction=[ZORK_ROW])

    progress = start(ZORK_AGAIN, fake, now=NOW, zone=ZONE, book=reopened)

    assert progress.question is not None
    assert isinstance(progress.question.asked, ConfirmCoin)
    assert [coin.symbol for coin in reopened.confirmed_coins()] == ["PIKA"]


def test_the_export_after_the_book_is_opened_again_carries_the_saved_coins_card(
    tmp_path: Path,
) -> None:
    """小账重新打开后导出：文件里的资产只有 PIKA，买卖也只有 PIKA 那一笔。
    导出以后，没导出过的买卖清单是空的。
    """
    saved_pika_but_not_zork(SqliteStore(tmp_path / "book.sqlite3"))
    reopened = SqliteStore(tmp_path / "book.sqlite3")
    when = datetime(2026, 10, 8, 6, 0, tzinfo=timezone.utc)

    outcome = export(reopened, tmp_path / "exports", now=when, zone=ZONE)

    assert outcome.result is ExportResult.EXPORTED
    assert outcome.path is not None
    data = json.loads(outcome.path.read_text(encoding="utf-8"))["ledgerData"]
    assert [card["symbol"] for card in data["assets"]] == ["PIKA"]
    assert [trade["assetSymbol"] for trade in data["trades"]] == ["PIKA"]
    assert reopened.trades(Listing.NOT_EXPORTED) == ()
