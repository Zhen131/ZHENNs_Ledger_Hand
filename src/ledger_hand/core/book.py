"""这个文件管一件事：小账在每笔存下的买卖旁边还记什么，以及这些东西的形状。

小账是这个程序自己存买卖的小仓库，能问它什么由 ports 文件规定。
每笔 ``StoredTrade`` 旁边，小账还记三样。
一是这笔导出过没有、什么时候导出的。
二是它来自哪一段话，用这段话的指纹来认。
三是用户确认过哪些币。

这些形状带时刻，所以放在 core 里，ports 只引用名字。
每个时刻都要带时区偏移，并且落在 UTC 能表示的年份里。
这里不读时钟，也不编编号和指纹，由存或导出的人传进来。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime, timezone

from ledger_hand.core.coins import USDT_WORDS
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.stored import StoredTrade


class Listing(enum.Enum):
    """列出哪些存下的买卖：全部，或者只列还没导出过的。"""

    ALL = "every saved trade"
    NOT_EXPORTED = "the saved trades that have not been exported yet"


@dataclass(frozen=True, kw_only=True)
class ListedTrade:
    """一笔存下的买卖，加上它导出的时刻；还没导出过就是 ``None``。

    什么时候出错：trade 不是 StoredTrade 抛 TypeError。时刻不合要求抛 TypeError 或 ValueError。
    """

    trade: StoredTrade
    exported_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.trade, StoredTrade):
            raise TypeError(f"a listed trade holds a StoredTrade, not {type(self.trade).__name__}")
        if self.exported_at is not None:
            _require_moment("exported_at", self.exported_at)

    @property
    def exported(self) -> bool:
        """这个方法回答：这笔买卖导出过没有。"""
        return self.exported_at is not None


@dataclass(frozen=True, kw_only=True)
class ConfirmedCoin:
    """用户确认过「这是个币」的一个符号，以及确认的时刻。

    ``symbol`` 是账本符号，写法和币表里已确认的一样：大写字母和数字，
    不能是任何表示 USDT 的说法。

    什么时候出错：符号不合账本规矩，或者是 USDT 的说法，抛 ValueError。
    """

    symbol: str
    confirmed_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not is_symbol(self.symbol):
            raise ValueError(f"not a ledger coin symbol: {self.symbol!r}")
        if self.symbol in USDT_WORDS:
            raise ValueError(f"{self.symbol!r} means USDT and is never a coin")
        _require_moment("confirmed_at", self.confirmed_at)


@dataclass(frozen=True, kw_only=True)
class PassageSave:
    """从一段话记下的几笔买卖，要放在一起存。

    ``fingerprint`` 是这段话的指纹，用来和以前存过的话比。
    ``saved_at`` 是存的时刻。``coins`` 是用户为这几笔确认过的币，只和买卖一起存。
    一次存至少有一笔买卖，买卖的编号不能重，币的符号也不能重。

    什么时候出错：指纹为空、一笔买卖都没有，或者有重号，抛 ValueError。类型不对抛 TypeError。
    """

    fingerprint: str
    saved_at: datetime
    trades: tuple[StoredTrade, ...]
    coins: tuple[ConfirmedCoin, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.fingerprint, str) or not self.fingerprint:
            raise ValueError("a passage's fingerprint is text that is not empty")
        _require_moment("saved_at", self.saved_at)
        if not isinstance(self.trades, tuple) or not self.trades:
            raise ValueError("a save holds a tuple of at least one trade")
        if not all(isinstance(trade, StoredTrade) for trade in self.trades):
            raise TypeError("a save holds StoredTrade values only")
        if len({trade.id for trade in self.trades}) != len(self.trades):
            raise ValueError("two trades in one save share an identifier")
        if not isinstance(self.coins, tuple):
            raise TypeError("the confirmed coins of a save are a tuple")
        if not all(isinstance(coin, ConfirmedCoin) for coin in self.coins):
            raise TypeError("the confirmed coins of a save are ConfirmedCoin values")
        if len({coin.symbol for coin in self.coins}) != len(self.coins):
            raise ValueError("a coin is listed twice among the confirmed coins of a save")


@dataclass(frozen=True, kw_only=True)
class EarlierSave:
    """一段话以前存过的一次：什么时候存的，存了几笔。"""

    saved_at: datetime
    trades: int

    def __post_init__(self) -> None:
        _require_moment("saved_at", self.saved_at)
        if isinstance(self.trades, bool) or not isinstance(self.trades, int) or self.trades < 1:
            raise ValueError("an earlier save saved a whole number of trades, at least one")


@dataclass(frozen=True, kw_only=True)
class ExportMark:
    """一次导出写出了哪几笔买卖（用编号认），以及导出的时刻。"""

    identifiers: tuple[str, ...]
    exported_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.identifiers, tuple) or not self.identifiers:
            raise ValueError("an export mark names a tuple of at least one trade")
        if not all(isinstance(identifier, str) for identifier in self.identifiers):
            raise TypeError("an export mark names its trades by their identifiers, as text")
        if len(set(self.identifiers)) != len(self.identifiers):
            raise ValueError("an export mark names a trade twice")
        _require_moment("exported_at", self.exported_at)


def _require_moment(name: str, moment: object) -> None:
    """这个函数检查 ``moment`` 必须是带时区偏移、UTC 能表示的 datetime。

    什么时候出错：不是 datetime 抛 TypeError。没有偏移或超出年份抛 ValueError。
    """
    if not isinstance(moment, datetime):
        raise TypeError(f"{name} must be a datetime, not {type(moment).__name__}")
    if moment.utcoffset() is None:
        raise ValueError(f"{name} must carry a time zone offset")
    try:
        moment.astimezone(timezone.utc)
    except OverflowError as error:
        raise ValueError(f"{name} falls outside the years UTC can hold") from error
