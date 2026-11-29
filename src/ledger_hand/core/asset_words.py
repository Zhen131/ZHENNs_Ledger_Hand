"""这个文件管一件事：资产表取自账本时，程序用哪个词称呼一笔买卖的资产。

内置的币表里只有币，所以追问和原因都说「币」（coin）。
账本自己的清单里还有股票，用户要读助手页上的每个追问。
所以用 ``AssetTable.from_ledger`` 做出的表，``word_for`` 按资产的种类挑词：

- 表里的资产种类是 "stock"：股票（``AssetWord.SHARE``）；
- 种类是 "crypto"：币，和以前一样（``AssetWord.COIN``）；
- 还认不出的资产，或者别的种类：资产（``AssetWord.ASSET``）。

手续费可能付钱，也可能付资产，所以叫「手续费资产」。
账本的表另配一套说法（``LEDGER_PROBLEM_WORDS``），由 ``problem_words`` 给出。
用内置表时，``word_for`` 答 ``None``，``problem_words`` 原样返回。

这个文件不管追问的先后，那是 followup.py 的事。没有特别的决定。
"""

from __future__ import annotations

import enum
from collections.abc import Mapping

from ledger_hand.core.assets import AssetTable
from ledger_hand.core.followup import Cell
from ledger_hand.core.validation import Missing, Violation

_STOCK = "stock"
_CRYPTO = "crypto"


class AssetWord(enum.Enum):
    """程序称呼一笔买卖的资产用的词，枚举的值就是那个词本身。"""

    SHARE = "share"
    COIN = "coin"
    ASSET = "asset"


# 每个值里说「coin」的原因，换成账本自己的表用的说法。
LEDGER_PROBLEM_WORDS: Mapping[Missing | Violation, str] = {
    Missing.COIN: "the asset",
    Missing.COIN_CONFIRMATION: "confirmation of an asset not seen before",
    Missing.FEE_COIN: "the asset or currency the fee was paid in",
    Missing.FEE_COIN_CONFIRMATION: "confirmation of a fee asset not seen before",
    Violation.COIN_IS_USDT: "the asset traded is USDT, the pricing currency itself",
    Violation.COIN_NOT_A_SYMBOL: (
        "the ledger lists no asset by that name, and it cannot be written as a ledger symbol"
    ),
    Violation.FEE_COIN_NOT_A_SYMBOL: (
        "the ledger lists no fee asset by that name, and it cannot be written as a ledger symbol"
    ),
    Violation.FEE_NOT_BELOW_QUANTITY: (
        "a buy fee paid in the asset bought is not below the quantity"
    ),
}

# 名字里说「coin」的格子，换成账本自己的表用的名字。
LEDGER_CELL_NAMES: Mapping[Cell, str] = {Cell.COIN: "asset", Cell.FEE_COIN: "fee asset"}


def word_for(assets: AssetTable, coin: str | None) -> AssetWord | None:
    """这个函数回答：``coin`` 指的资产该怎么称呼。用内置表时答 ``None``。

    举例：用账本的表时，"MSFT"（股票）答 SHARE，"BTC"（加密币）答 COIN，
    "微软"（认不出）答 ASSET。
    """
    if not assets.from_ledger:
        return None
    found = assets.find(coin) if coin is not None else None
    kind = assets.kind_of(found.symbol) if found is not None else None
    if kind == _STOCK:
        return AssetWord.SHARE
    if kind == _CRYPTO:
        return AssetWord.COIN
    return AssetWord.ASSET


def cell_name(cell: Cell, *, ledger: bool) -> str:
    """这个函数给出 ``cell`` 说出口的名字：账本的表把资产那两个格子改了名字。"""
    if ledger:
        return LEDGER_CELL_NAMES.get(cell, cell.value)
    return cell.value


def problem_words(problem: Missing | Violation, *, ledger: bool) -> str:
    """这个函数把 ``problem`` 说成话：说「coin」的原因，改用账本自己的说法。"""
    if ledger:
        return LEDGER_PROBLEM_WORDS.get(problem, str(problem.value))
    return str(problem.value)
