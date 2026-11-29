"""这个文件是存储接口的 SQLite 插头：把存下的买卖放进一个文件，也就是小账。

SqliteStore 做 ports.StoragePort 承诺的每一件事。
每个操作都先打开小账（book_file.open_book：检查过，也升到当前版本），
做完事再关上。所以连接从不在线程之间共用，也不在操作之间留着。
一次保存、一次标记导出，各在自己的一次事务里：要么全存上，要么一点都不存。

出错都是带存储接口那几种类别的 StorageError，sqlite3 自己的异常不会漏出这个文件。
读不回小账写的那种样子的行，小账算 DAMAGED。

这个文件不管小账怎么升级、怎么认文件，那是 book_file.py 的事。
一条不显然的决定：用别的钱标价的买卖，在打开小账之前就拒绝。这算 CONFLICT，
这次保存一笔都不留。因为小账只存 USDT 标价的买卖。
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from decimal import InvalidOperation
from pathlib import Path

from ledger_hand.core.book import (
    ConfirmedCoin,
    EarlierSave,
    ExportMark,
    ListedTrade,
    Listing,
    PassageSave,
)
from ledger_hand.core.stored import StoredTrade
from ledger_hand.ports import StorageError, StorageErrorKind
from ledger_hand.storage.book_file import open_book, roll_back
from ledger_hand.storage.failures import from_sqlite
from ledger_hand.storage.rows import (
    TRADE_COLUMNS,
    moment_from,
    moment_text,
    priced_otherwise,
    trade_from,
    trade_values,
)

# 一个操作最多等多久，别人正在用小账时。
DEFAULT_BUSY_TIMEOUT_SECONDS = 5.0

_SELECT_TRADES = f"SELECT {', '.join(TRADE_COLUMNS)}, exported_at FROM trades"
_INSERT_TRADE = (
    f"INSERT INTO trades ({', '.join(TRADE_COLUMNS)}, passage) "
    f"VALUES ({', '.join(':' + column for column in TRADE_COLUMNS)}, :passage)"
)
_EARLIER_SAVES = """SELECT passages.saved_at AS saved_at, count(trades.place) AS trades
FROM passages JOIN trades ON trades.passage = passages.place
WHERE passages.fingerprint = ?
GROUP BY passages.place
ORDER BY passages.place"""
# 小账里已有的币，保留它第一次确认的时刻。
_KEEP_COIN = """INSERT INTO confirmed_coins (symbol, confirmed_at) VALUES (?, ?)
ON CONFLICT (symbol) DO NOTHING"""
# 读不回的行会抛的几种错。
_UNREADABLE = (ValueError, TypeError, KeyError, InvalidOperation)


class SqliteStore:
    """这个类把存下的买卖放在 path 处的 SQLite 文件里。

    小账文件所在的文件夹不存在就一起建。

    什么时候出错：busy_timeout_seconds 不是数，抛 TypeError；是负数或无穷，抛 ValueError。
    """

    def __init__(
        self, path: Path, *, busy_timeout_seconds: float = DEFAULT_BUSY_TIMEOUT_SECONDS
    ) -> None:
        if not isinstance(busy_timeout_seconds, int | float) or isinstance(
            busy_timeout_seconds, bool
        ):
            raise TypeError("the wait for a busy book is a number of seconds")
        if not math.isfinite(busy_timeout_seconds) or busy_timeout_seconds < 0:
            raise ValueError("the wait for a busy book is 0 seconds or more")
        self.path = Path(path)
        self.busy_timeout_seconds = float(busy_timeout_seconds)

    def save(self, passage: PassageSave) -> tuple[StoredTrade, ...]:
        """这个方法把一段话的买卖和它确认过的币，在一次事务里存进小账，返回存下的买卖。

        什么时候出错：有买卖不是用 USDT 标价的，抛 CONFLICT，什么都不存。
        买卖里有账本写法装不下的数或时间，抛 ValueError（草稿检查本不该放它们过来）。
        """
        refused = priced_otherwise(passage.trades)
        if refused:
            raise StorageError(
                StorageErrorKind.CONFLICT,
                f"priced in a money the book does not keep: {', '.join(refused)}; "
                "nothing was saved",
            )
        rows = [trade_values(trade) for trade in passage.trades]
        coins = [(coin.symbol, moment_text(coin.confirmed_at)) for coin in passage.coins]
        with self._book() as book, _transaction(book):
            place = book.execute(
                "INSERT INTO passages (fingerprint, saved_at) VALUES (?, ?)",
                (passage.fingerprint, moment_text(passage.saved_at)),
            ).lastrowid
            book.executemany(_INSERT_TRADE, [{**row, "passage": place} for row in rows])
            book.executemany(_KEEP_COIN, coins)
            kept = book.execute(f"{_SELECT_TRADES} WHERE passage = ? ORDER BY place", (place,))
            saved = tuple(self._read(_listed, row).trade for row in kept.fetchall())
        return saved

    def earlier_saves(self, fingerprint: str) -> tuple[EarlierSave, ...]:
        """这个方法返回同一个指纹的这段话以前存过的几次，每次一个时刻和存了几笔。"""
        with self._book() as book:
            rows = book.execute(_EARLIER_SAVES, (fingerprint,)).fetchall()
        return tuple(self._read(_earlier_save, row) for row in rows)

    def trades(self, listing: Listing) -> tuple[ListedTrade, ...]:
        """这个方法按 listing 列出小账里的买卖，按存的先后排；NOT_EXPORTED 只要还没导出的。"""
        where = " WHERE exported_at IS NULL" if listing is Listing.NOT_EXPORTED else ""
        with self._book() as book:
            rows = book.execute(f"{_SELECT_TRADES}{where} ORDER BY place").fetchall()
        return tuple(self._read(_listed, row) for row in rows)

    def mark_exported(self, mark: ExportMark) -> None:
        """这个方法在一次事务里，把 mark 里每个编号的买卖标成在 mark.exported_at 导出。

        什么时候出错：有编号不在小账里，或早就导出过，抛 CONFLICT，一笔都不标。
        """
        at = moment_text(mark.exported_at)
        with self._book() as book, _transaction(book):
            for identifier in mark.identifiers:
                changed = book.execute(
                    "UPDATE trades SET exported_at = ? WHERE id = ? AND exported_at IS NULL",
                    (at, identifier),
                ).rowcount
                if changed != 1:
                    raise StorageError(
                        StorageErrorKind.CONFLICT,
                        f"{identifier!r} is not in the book, or was exported already; "
                        "nothing was marked",
                    )

    def confirmed_coins(self) -> tuple[ConfirmedCoin, ...]:
        """这个方法返回用户确认过的所有币，按符号排。"""
        with self._book() as book:
            rows = book.execute(
                "SELECT symbol, confirmed_at FROM confirmed_coins ORDER BY symbol"
            ).fetchall()
        return tuple(self._read(_confirmed_coin, row) for row in rows)

    @contextmanager
    def _book(self) -> Iterator[sqlite3.Connection]:
        """这个方法给一次操作打开小账，用完关上；SQLite 的失败换成接口的错。"""
        connection = open_book(self.path, self.busy_timeout_seconds)
        try:
            yield connection
        except sqlite3.Error as error:
            raise from_sqlite(error, self.path) from None
        finally:
            connection.close()

    def _read[T](self, read: Callable[[Mapping[str, object]], T], row: sqlite3.Row) -> T:
        """这个方法用 read 读一行；读不了就说小账坏了。"""
        try:
            return read(row)
        except _UNREADABLE as error:
            raise StorageError(
                StorageErrorKind.DAMAGED,
                f"the book is damaged ({self.path}): a row cannot be read back: {error}",
            ) from None


def _listed(row: Mapping[str, object]) -> ListedTrade:
    exported = row["exported_at"]
    return ListedTrade(
        trade=trade_from(row),
        exported_at=None if exported is None else moment_from(exported),
    )


def _earlier_save(row: Mapping[str, object]) -> EarlierSave:
    count = row["trades"]
    if not isinstance(count, int):
        raise TypeError(f"a count is not a whole number: {count!r}")
    return EarlierSave(saved_at=moment_from(row["saved_at"]), trades=count)


def _confirmed_coin(row: Mapping[str, object]) -> ConfirmedCoin:
    symbol = row["symbol"]
    if not isinstance(symbol, str):
        raise TypeError(f"a symbol is not text: {symbol!r}")
    return ConfirmedCoin(symbol=symbol, confirmed_at=moment_from(row["confirmed_at"]))


@contextmanager
def _transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """这个函数让块里的事要么全留下，要么全不留；跑的时候别人要等。"""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.execute("COMMIT")
    except BaseException:
        roll_back(connection)
        raise
