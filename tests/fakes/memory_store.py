"""这个文件造一个放在内存里的假存储，给别处的测试用，假装成存进 SQLite 的那本账。

`MemoryStore` 照存储接口的承诺办事，做法和 SQLite 那一份一样。
存一段话要么全存、要么全不存；编号已存过算冲突，用 USDT 以外的钱标价的买卖也算冲突。
标记已导出同样全有或全无；币记下第一次确认的时刻；时刻一律换成 UTC。
它和真的那份过同一套接口测试（`tests/storage/test_storage_port.py`）。
测试可以让某个操作的下一次调用失败（`fail_next`），也能按顺序看调过哪些操作（`calls`）。
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ledger_hand.core.book import (
    ConfirmedCoin,
    EarlierSave,
    ExportMark,
    ListedTrade,
    Listing,
    PassageSave,
)
from ledger_hand.core.ledger_limits import QUOTE_CURRENCY
from ledger_hand.core.stored import StoredTrade
from ledger_hand.ports import StorageError, StorageErrorKind


def in_utc(moment: datetime) -> datetime:
    """这个函数把一个时刻换成 UTC 时间，时刻本身不变。"""
    return moment.astimezone(timezone.utc)


def trade_in_utc(trade: StoredTrade) -> StoredTrade:
    """这个函数返回一笔买卖的副本，创建时刻和更新时刻都换成 UTC。"""
    return dataclasses.replace(
        trade, created_at=in_utc(trade.created_at), updated_at=in_utc(trade.updated_at)
    )


@dataclass
class MemoryStore:
    """这个类把存下的买卖、话和确认过的币放在内存里，只活到这条测试结束。"""

    listed: list[ListedTrade] = field(default_factory=list)
    passages: list[tuple[str, datetime, int]] = field(default_factory=list)
    coins: dict[str, ConfirmedCoin] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    failures: dict[str, StorageError] = field(default_factory=dict)

    def fail_next(self, operation: str, kind: StorageErrorKind = StorageErrorKind.LOCKED) -> None:
        """这个方法让 `operation`（某个方法的名字）的下一次调用抛出 `StorageError`。"""
        self.failures[operation] = StorageError(kind, f"{operation} was made to fail")

    def _called(self, operation: str) -> None:
        self.calls.append(operation)
        failure = self.failures.pop(operation, None)
        if failure is not None:
            raise failure

    def save(self, passage: PassageSave) -> tuple[StoredTrade, ...]:
        """这个方法存下一段话和它的买卖、新确认的币，返回存下的买卖。

        有买卖不是用 USDT 标价，或编号已存过，就整段都不存，抛冲突。
        """
        self._called("save")
        otherwise = [trade.id for trade in passage.trades if trade.record.quote != QUOTE_CURRENCY]
        if otherwise:
            raise StorageError(
                StorageErrorKind.CONFLICT, f"priced in another money: {', '.join(otherwise)}"
            )
        held = {listed.trade.id for listed in self.listed}
        taken = sorted(trade.id for trade in passage.trades if trade.id in held)
        if taken:
            raise StorageError(StorageErrorKind.CONFLICT, f"already saved: {', '.join(taken)}")
        saved = tuple(trade_in_utc(trade) for trade in passage.trades)
        self.listed.extend(ListedTrade(trade=trade) for trade in saved)
        self.passages.append((passage.fingerprint, in_utc(passage.saved_at), len(saved)))
        for coin in passage.coins:
            if coin.symbol not in self.coins:
                self.coins[coin.symbol] = dataclasses.replace(
                    coin, confirmed_at=in_utc(coin.confirmed_at)
                )
        return saved

    def earlier_saves(self, fingerprint: str) -> tuple[EarlierSave, ...]:
        """这个方法列出同一段话以前存过的记录：存的时刻，和当时存了几笔。"""
        self._called("earlier_saves")
        return tuple(
            EarlierSave(saved_at=saved_at, trades=count)
            for kept, saved_at, count in self.passages
            if kept == fingerprint
        )

    def trades(self, listing: Listing) -> tuple[ListedTrade, ...]:
        """这个方法列出存下的买卖；只要「没导出过的」时，就跳过已导出的。"""
        self._called("trades")
        if listing is Listing.NOT_EXPORTED:
            return tuple(listed for listed in self.listed if listed.exported_at is None)
        return tuple(self.listed)

    def mark_exported(self, mark: ExportMark) -> None:
        """这个方法给一批买卖标上导出时刻。

        有一笔不在账里或已导出过，就整批都不标，抛冲突。
        """
        self._called("mark_exported")
        places = {listed.trade.id: place for place, listed in enumerate(self.listed)}
        for identifier in mark.identifiers:
            place = places.get(identifier)
            if place is None or self.listed[place].exported_at is not None:
                raise StorageError(
                    StorageErrorKind.CONFLICT,
                    f"{identifier} is not in the book, or was exported already",
                )
        for identifier in mark.identifiers:
            place = places[identifier]
            self.listed[place] = dataclasses.replace(
                self.listed[place], exported_at=in_utc(mark.exported_at)
            )

    def confirmed_coins(self) -> tuple[ConfirmedCoin, ...]:
        """这个方法按币符号的顺序，列出用户确认过的币。"""
        self._called("confirmed_coins")
        return tuple(self.coins[symbol] for symbol in sorted(self.coins))
