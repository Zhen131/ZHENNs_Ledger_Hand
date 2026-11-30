"""这个文件测存储接口，对每一种实现都跑一遍：SQLite 小账，和放在内存里的替身。
小账是手自己存在本机的那份买卖记录。
SQLite 小账和内存替身，存下的买卖都要原样读回来，每个格子都不差。
一次保存、一次标记导出，要么全做成，要么一点不做。用户确认的币，和用到它的买卖一起存。
同一段话以前存过的，凭指纹能找到。每个测试都从空小账开始，买卖全是编的。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ledger_hand.core.book import ConfirmedCoin, EarlierSave, ExportMark, Listing
from ledger_hand.core.numbers import write_number
from ledger_hand.core.stored import StoredTrade
from ledger_hand.ports import StorageError, StorageErrorKind, StoragePort
from ledger_hand.storage.sqlite_store import SqliteStore
from tests.fakes.memory_store import MemoryStore
from tests.storage.invented import SAVED_AT, passage, records, stored

LATER = SAVED_AT + timedelta(minutes=5)
EXPORTED_AT = datetime(2026, 10, 9, 7, 0, 0, 654321, tzinfo=timezone.utc)
PLUGS = ["sqlite", "memory"]


def build(plug: str, where: Path) -> StoragePort:
    """这个函数按名字造一种实现：`memory` 是内存替身，别的是放在 `where` 下的 SQLite 小账。"""
    if plug == "memory":
        return MemoryStore()
    return SqliteStore(where / "book.sqlite3")


@pytest.fixture(params=PLUGS)
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[StoragePort]:
    """这个夹具给每个测试一本空小账，SQLite 的和内存的各跑一遍。"""
    yield build(request.param, tmp_path / "data")


def four_trades() -> list[StoredTrade]:
    """这个函数造四笔编的买卖，编号是 hand-day、hand-minute、hand-second、hand-price。"""
    return [stored(f"hand-{name}", record) for name, record in records().items()]


def test_an_empty_book_holds_nothing(store: StoragePort) -> None:
    """空小账里，列全部和只列没导出的，买卖都是空的。
    确认的币和以前的存也都没有。
    """
    assert store.trades(Listing.ALL) == ()
    assert store.trades(Listing.NOT_EXPORTED) == ()
    assert store.confirmed_coins() == ()
    assert store.earlier_saves("never") == ()


def test_saved_trades_come_back_equal_in_every_cell(store: StoragePort) -> None:
    """存下四笔买卖，读回来每一格都和原来一样。
    精度、时区、时间的类型、数量、成交价、成交金额、手续费、平台、备注、原话都对得上。
    """
    trades = four_trades()

    given_back = store.save(passage("p1", *trades, coins=("PIKA",)))
    listed = store.trades(Listing.ALL)

    assert list(given_back) == trades
    assert [entry.trade for entry in listed] == trades
    for entry, original in zip(listed, trades, strict=True):
        assert entry.exported_at is None
        assert not entry.exported
        kept, record = entry.trade.record, original.record
        assert kept.derived is record.derived
        assert kept.occurred.precision is record.occurred.precision
        assert kept.occurred.time_zone == record.occurred.time_zone
        assert kept.occurred.value == record.occurred.value
        assert type(kept.occurred.value) is type(record.occurred.value)
        for name in ("quantity", "price", "total", "fee"):
            assert write_number(getattr(kept, name)) == write_number(getattr(record, name)), name
        assert (kept.platform, kept.note, kept.raw_text) == (
            record.platform,
            record.note,
            record.raw_text,
        )


def test_moments_come_back_in_utc_as_the_same_instants(store: StoragePort) -> None:
    """用东 2 区的时刻存下，读回来是 UTC，指的是同一刻，零点几秒 123456 也留着。"""
    budapest = SAVED_AT.astimezone(timezone(timedelta(hours=2)))
    trade = stored("hand-1", records()["minute"], at=budapest)

    (kept,) = store.save(passage("p1", trade, at=budapest))

    assert kept.created_at == budapest
    assert kept.created_at.utcoffset() == timedelta(0)
    assert kept.created_at.microsecond == 123456
    assert store.trades(Listing.ALL)[0].trade.updated_at == budapest


def test_trades_are_listed_in_the_order_they_were_saved(store: StoragePort) -> None:
    """先存一次（第二笔、第一笔），再存一次（第四笔、第三笔），列出来就按这个存的先后排。"""
    first, second, third, fourth = four_trades()
    store.save(passage("p1", second, first))
    store.save(passage("p2", fourth, third, at=LATER))

    assert [entry.trade.id for entry in store.trades(Listing.ALL)] == [
        second.id,
        first.id,
        fourth.id,
        third.id,
    ]


def test_marked_trades_carry_their_export_moment_and_leave_the_not_exported_list(
    store: StoragePort,
) -> None:
    """存三笔，标第一、三笔导出后，这两笔带着导出时刻，只列没导出的时就只剩第二笔。"""
    first, second, third, _ = four_trades()
    store.save(passage("p1", first, second, third))

    store.mark_exported(ExportMark(identifiers=(first.id, third.id), exported_at=EXPORTED_AT))

    listed = {entry.trade.id: entry for entry in store.trades(Listing.ALL)}
    assert listed[first.id].exported_at == EXPORTED_AT
    assert listed[third.id].exported_at == EXPORTED_AT
    assert listed[second.id].exported_at is None
    assert [entry.trade.id for entry in store.trades(Listing.NOT_EXPORTED)] == [second.id]


def test_marking_is_all_or_nothing(store: StoragePort) -> None:
    """标记的编号里有一个不在小账里，就报 CONFLICT，已有的那笔也不标。"""
    first, second, _, _ = four_trades()
    store.save(passage("p1", first, second))

    with pytest.raises(StorageError) as raised:
        store.mark_exported(ExportMark(identifiers=(first.id, "hand-none"), exported_at=LATER))

    assert raised.value.kind is StorageErrorKind.CONFLICT
    assert all(entry.exported_at is None for entry in store.trades(Listing.ALL))


def test_a_trade_is_never_marked_twice(store: StoragePort) -> None:
    """已经导出过的买卖再标一次，报 CONFLICT，同一次里没导出过的那笔也不标，导出时刻不变。"""
    first, second, _, _ = four_trades()
    store.save(passage("p1", first, second))
    store.mark_exported(ExportMark(identifiers=(first.id,), exported_at=EXPORTED_AT))

    with pytest.raises(StorageError) as raised:
        store.mark_exported(ExportMark(identifiers=(second.id, first.id), exported_at=LATER))

    assert raised.value.kind is StorageErrorKind.CONFLICT
    listed = {entry.trade.id: entry.exported_at for entry in store.trades(Listing.ALL)}
    assert listed == {first.id: EXPORTED_AT, second.id: None}


def test_an_identifier_already_saved_is_a_conflict_and_nothing_of_that_save_is_kept(
    store: StoragePort,
) -> None:
    """新一次保存里有个编号已经存过，报 CONFLICT。
    这次的另两笔买卖、确认的币 PIKA、这段话的存记录，一样都不留。
    """
    first, second, third, _ = four_trades()
    store.save(passage("p1", first))

    with pytest.raises(StorageError) as raised:
        store.save(passage("p2", third, first, second, at=LATER, coins=("PIKA",)))

    assert raised.value.kind is StorageErrorKind.CONFLICT
    assert [entry.trade.id for entry in store.trades(Listing.ALL)] == [first.id]
    assert store.confirmed_coins() == ()
    assert store.earlier_saves("p2") == ()


def test_a_trade_priced_in_another_money_than_usdt_is_a_conflict_and_nothing_is_kept(
    store: StoragePort,
) -> None:
    """一笔买卖用 USD 标价，不是 USDT，保存时报 CONFLICT，同一次的另一笔也不留。"""
    first, second, _, _ = four_trades()
    in_usd = dataclasses.replace(second, record=dataclasses.replace(second.record, quote="USD"))

    with pytest.raises(StorageError) as raised:
        store.save(passage("p1", first, in_usd, coins=("PIKA",)))

    assert raised.value.kind is StorageErrorKind.CONFLICT
    assert store.trades(Listing.ALL) == ()
    assert store.confirmed_coins() == ()
    assert store.earlier_saves("p1") == ()


def test_confirmed_coins_are_kept_with_the_save_and_keep_their_first_moment(
    store: StoragePort,
) -> None:
    """两次保存都确认了 PIKA，小账里留的是第一次确认的时刻。
    三个币按符号排：ABC1、PIKA、ZORK，时刻都是 UTC。
    """
    first, second, _, _ = four_trades()
    store.save(passage("p1", first, coins=("PIKA", "ZORK")))
    store.save(passage("p2", second, at=LATER, coins=("PIKA", "ABC1")))

    assert store.confirmed_coins() == (
        ConfirmedCoin(symbol="ABC1", confirmed_at=LATER),
        ConfirmedCoin(symbol="PIKA", confirmed_at=SAVED_AT),
        ConfirmedCoin(symbol="ZORK", confirmed_at=SAVED_AT),
    )
    assert all(coin.confirmed_at.utcoffset() == timedelta(0) for coin in store.confirmed_coins())


def test_earlier_saves_are_found_by_fingerprint_with_their_moment_and_count(
    store: StoragePort,
) -> None:
    """同一个指纹存过两次，凭它找到两条：先是两笔，后是一笔，各带存的时刻。别的指纹不混进来。"""
    first, second, third, fourth = four_trades()
    store.save(passage("same", first, second))
    store.save(passage("other", third, at=LATER))
    store.save(passage("same", fourth, at=LATER))

    assert store.earlier_saves("same") == (
        EarlierSave(saved_at=SAVED_AT, trades=2),
        EarlierSave(saved_at=LATER, trades=1),
    )
    assert store.earlier_saves("other") == (EarlierSave(saved_at=LATER, trades=1),)
    assert store.earlier_saves("none") == ()
    assert store.earlier_saves("same")[0].saved_at.utcoffset() == timedelta(0)
