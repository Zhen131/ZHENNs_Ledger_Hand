"""这个文件管一件事：币表，也就是程序认识哪些币、人们怎么叫它们、哪些词指 USDT。

一笔买卖里说到的币，要么在这张表里，要么由用户确认过，有两个原因。
一是账本要求文件里每个币都有符号、全名和交易对，这三样都不能编。
二是语言模型可能听错币、或者凭空造一个币，要能拦下来。

查币时不分大小写、全角半角，也不管首尾空白，并且要整段文字都对上。
所以「以太」查到 ETH，「以太经典」查到 ETC。中文外号只收只可能指一个币的。

账本里每笔买卖都用 USDT 定价，所以这里 USDT 不算币。
人们指它的说法（「U」「刀」「美元」等）单独放在一份清单里。

这个文件只放数据和查找。一份草稿里的币行不行，由 validation.py 判断。
"""

from __future__ import annotations

import enum
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field

from ledger_hand.core.ledger_limits import (
    COIN_NAME_MAX_LENGTH,
    MARKET_PAIR_MAX_LENGTH,
    QUOTE_CURRENCY,
    is_symbol,
    text_length,
    trim,
)


class CoinOrigin(enum.Enum):
    """表里一个币是从哪儿来的：内置的，或者用户确认的。"""

    BUILT_IN = "built-in"
    USER_CONFIRMED = "user-confirmed"


def spoken_key(spoken: str) -> str:
    """这个函数给出口头说的名字拿去查表时用的形式。

    全角字符变成普通字符，连续空白变成一个空格，首尾空白去掉，字母变大写。
    举例：" ｅｔｈ " → 答 "ETH"。
    """
    return " ".join(unicodedata.normalize("NFKC", spoken).split()).upper()


@dataclass(frozen=True)
class Coin:
    """一个币：账本符号、全名、币安的交易对，和它的其他叫法。

    ``binance_pair`` 在不能确定币安有这个市场时是 ``None``。
    用户确认的币，全名就用符号，没有交易对。

    什么时候出错：符号不合账本规矩，全名是空的或太长，交易对不合规矩，抛 ValueError。
    """

    symbol: str
    name: str
    binance_pair: str | None = None
    aliases: tuple[str, ...] = ()
    origin: CoinOrigin = CoinOrigin.BUILT_IN

    def __post_init__(self) -> None:
        if not is_symbol(self.symbol):
            raise ValueError(f"not a ledger coin symbol: {self.symbol!r}")
        if not self.name or text_length(self.name) > COIN_NAME_MAX_LENGTH:
            raise ValueError(f"{self.symbol}: the ledger would refuse the name {self.name!r}")
        pair = self.binance_pair
        if pair is not None and not _is_market_pair(pair):
            raise ValueError(f"{self.symbol}: the ledger would refuse the market pair {pair!r}")

    def spoken_keys(self) -> frozenset[str]:
        """这个方法给出这个币所有能拿来查的形式：符号、全名和各个别名。"""
        return frozenset(spoken_key(form) for form in (self.symbol, self.name, *self.aliases))


def _is_market_pair(pair: str) -> bool:
    return bool(pair) and trim(pair) == pair and text_length(pair) <= MARKET_PAIR_MAX_LENGTH


# 全都表示 USDT 的词，用查表的形式写。这些词都不许同时是某个币的名字。
USDT_WORDS = frozenset(
    {
        QUOTE_CURRENCY,
        "U",
        "USD",
        "$",
        "DOLLAR",
        "DOLLARS",
        "TETHER",
        "刀",
        "美刀",
        "美元",
        "美金",
        "泰达币",
    }
)


def means_usdt(spoken: str) -> bool:
    """这个函数回答：``spoken`` 是不是指 USDT 的说法之一。

    举例："美刀" → 答 True。"BTC" → 答 False。
    """
    return spoken_key(spoken) in USDT_WORDS


@dataclass(frozen=True)
class CoinTable:
    """一组币，用它们任何一个叫法都能查到。

    表建好就不再变。确认一个新币，是得到一张新表。

    什么时候出错：有一个叫法是 USDT 的说法，或者两个币抢同一个叫法，抛 ValueError。
    """

    coins: tuple[Coin, ...]
    _by_key: Mapping[str, Coin] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_key: dict[str, Coin] = {}
        for coin in self.coins:
            for key in sorted(coin.spoken_keys()):
                if key in USDT_WORDS:
                    raise ValueError(f"{coin.symbol}: {key!r} means USDT and cannot name a coin")
                if key in by_key:
                    other = by_key[key].symbol
                    raise ValueError(f"{key!r} is claimed by both {other} and {coin.symbol}")
                by_key[key] = coin
        object.__setattr__(self, "_by_key", by_key)

    def find(self, spoken: str) -> Coin | None:
        """这个方法给出 ``spoken`` 指的币；表里不认识就返回 ``None``。"""
        return self._by_key.get(spoken_key(spoken))

    def with_confirmed(self, spoken: str) -> CoinTable:
        """这个方法给出一张也认识用户确认的这个币的新表。

        表里已经认识的币，什么都不变。
        不可能是账本符号的文字，是调用方用错了。
        因为这样的币直接拒掉，不会拿来让用户确认。

        什么时候出错：``spoken`` 不能当币符号，或者是 USDT 的说法，抛 ValueError。
        """
        if self.find(spoken) is not None:
            return self
        symbol = spoken_key(spoken)
        if not is_symbol(symbol) or symbol in USDT_WORDS:
            raise ValueError(f"{spoken!r} cannot be a coin symbol")
        confirmed = Coin(symbol=symbol, name=symbol, origin=CoinOrigin.USER_CONFIRMED)
        return CoinTable((*self.coins, confirmed))


def _listed(symbol: str, name: str, *aliases: str) -> Coin:
    """这个函数造一个内置币，它的币安市场是「符号加 USDT」。"""
    return Coin(symbol, name, f"{symbol}{QUOTE_CURRENCY}", aliases)


def _unlisted(symbol: str, name: str, *aliases: str) -> Coin:
    """这个函数造一个内置币，它没有确定存在的币安市场。"""
    return Coin(symbol, name, None, aliases)


BUILT_IN_COINS: tuple[Coin, ...] = (
    _listed("BTC", "Bitcoin", "比特币", "大饼", "XBT"),
    _listed("ETH", "Ethereum", "Ether", "以太坊", "以太币", "以太", "二饼", "姨太"),
    _listed("BNB", "BNB", "币安币"),
    _listed("SOL", "Solana", "索拉纳"),
    _listed("XRP", "XRP", "Ripple", "瑞波币", "瑞波"),
    _listed("DOGE", "Dogecoin", "狗狗币"),
    _listed("ADA", "Cardano", "艾达币"),
    _listed("TRX", "TRON", "波场", "波场币"),
    _listed("AVAX", "Avalanche"),
    _listed("LINK", "Chainlink"),
    _listed("DOT", "Polkadot", "波卡"),
    _listed("LTC", "Litecoin", "莱特币"),
    _listed("BCH", "Bitcoin Cash", "比特币现金", "比特现金"),
    _listed("SHIB", "Shiba Inu", "Shiba", "柴犬币"),
    _listed("UNI", "Uniswap"),
    _listed("ATOM", "Cosmos"),
    _listed("XLM", "Stellar", "恒星币"),
    _listed("ETC", "Ethereum Classic", "以太经典"),
    _listed("NEAR", "NEAR Protocol"),
    _listed("APT", "Aptos"),
    _listed("ARB", "Arbitrum"),
    _listed("OP", "Optimism"),
    _listed("SUI", "Sui"),
    _listed("TON", "Toncoin"),
    _listed("FIL", "Filecoin"),
    _listed("AAVE", "Aave"),
    _listed("PEPE", "Pepe"),
    _listed("POL", "Polygon"),
    _listed("USDC", "USD Coin"),
    _unlisted("XMR", "Monero", "门罗币", "门罗"),
    _unlisted("OKB", "OKB"),
)

BUILT_IN_TABLE = CoinTable(BUILT_IN_COINS)
