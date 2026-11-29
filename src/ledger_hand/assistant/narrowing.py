"""这个文件管一件事：模型给读工具的资产和买卖方向，是不是用户要的。

模型自己填查询的 asset 和 side。要它原样抄，常被拒。
比如用户说「比特币」，模型写的是 "BTC"。
照单全收，又可能收窄用户从没要收窄的查询。
所以 list_trades 和 get_period_summary 的这两项，程序拿用户的话来对。
用户说过才用；没说过就不收窄，并在表头里说明。这两种都不算错步。
2026-11-24 定。

这个文件不管模型调用合不合规矩，那是 judging.py 的事。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ledger_hand.core.ledger_records import Asset
from ledger_hand.core.ledger_table import names_of
from ledger_hand.core.trade import Side
from ledger_hand.extraction.answer_words import SIDE_WORDS


@dataclass(frozen=True)
class AssetUsed:
    """查询收窄到这个代码的资产。"""

    code: str


@dataclass(frozen=True)
class AssetDropped:
    """模型给的资产词没被用，以及为什么，一句话，放进表头。"""

    given: str
    why: str


@dataclass(frozen=True)
class NoSuchAsset:
    """用户点了账本里没有的资产，这里存他说的那个词。"""

    word: str


@dataclass(frozen=True)
class SideUsed:
    """查询收窄到这个买卖方向。"""

    side: Side


@dataclass(frozen=True)
class SideDropped:
    """模型给的买卖方向没被用，以及为什么，一句话，放进表头。"""

    given: str
    why: str


# 泛指币或资产的词，永远不是代码，尽管有些长得像代码。
_GENERAL_WORDS = frozenset(
    {
        "coin",
        "coins",
        "crypto",
        "cryptos",
        "token",
        "tokens",
        "asset",
        "assets",
        "stock",
        "stocks",
        "money",
        "currency",
        "all",
    }
)
_MASK = "\x00"
_LATIN = re.compile(r"[a-z0-9 .\-]+")
_LIKE_A_CODE = re.compile(r"[A-Za-z0-9]{2,10}")


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _forms(assets: Sequence[Asset]) -> Mapping[str, str]:
    """这个函数把每个已知资产或币的每个名字（理平后的写法）对到它的代码。

    名字来自 ledger_table.names_of。
    账本自己的代码和名字排在最后，两边抢同一个名字时，账本的赢。
    """
    forms: dict[str, str] = {}
    for form, code in names_of(assets).in_lookup_order():
        forms[_plain(form)] = code
    return forms


def _found_codes(text: str, forms: Mapping[str, str]) -> list[str]:
    """这个函数找出 text 里点到的代码：长名字先找，它盖住里面包含的短名字。"""
    left = _plain(text)
    found: list[str] = []
    for form in sorted(forms, key=len, reverse=True):
        pattern = re.escape(form)
        if _LATIN.fullmatch(form):
            pattern = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        hits = list(re.finditer(pattern, left))
        if hits:
            found.append(forms[form])
            for hit in hits:
                left = left[: hit.start()] + _MASK * len(hit.group()) + left[hit.end() :]
    return found


def assets_named(text: str, assets: Sequence[Asset]) -> frozenset[str]:
    """这个函数给出 text 点到的、账本里有的资产代码。"""
    codes = {asset.code for asset in assets}
    return frozenset(code for code in _found_codes(text, _forms(assets)) if code in codes)


def _ledger_code(given: str, assets: Sequence[Asset]) -> str | None:
    """这个函数给出模型的词指的账本资产的代码；不指任何账本资产就返回 None。"""
    codes = {asset.code for asset in assets}
    code = _forms(assets).get(_plain(given))
    return code if code in codes else None


def check_asset(
    given: str, assets: Sequence[Asset], said_now: str, said_before: str | None
) -> AssetUsed | AssetDropped | NoSuchAsset:
    """这个函数问要不要把查询收窄到模型给的资产 given，返回三种结果之一。

    AssetUsed：模型的词指账本里的一个资产，而且用户刚说的话点了它。
    用户刚说的话没点任何资产，而上一句话点了它，也用（「那上个月呢」）。
    NoSuchAsset：模型的词不是账本的资产，却像代码，而且用户刚说的话里整词出现过。
    像代码是指 2 到 10 个字母或数字，至少有一个字母。
    这时程序直接告诉用户账本没有这个资产，不问账本。
    AssetDropped：其余情况，模型的词不用，如 "币"、"coin"、用户从没说过的词。

    只有账本里有的代码，才认币表给的别名。
    """
    code = _ledger_code(given, assets)
    if code is None:
        word = given.strip()
        like_a_code = (
            bool(_LIKE_A_CODE.fullmatch(word))
            and any(c.isalpha() for c in word)
            and _plain(word) not in _GENERAL_WORDS
        )
        if like_a_code and word.casefold() in _whole_words(said_now):
            return NoSuchAsset(word=word)
        return AssetDropped(given=given, why=f"Not narrowed to {given!r}: it names no asset.")
    if code in assets_named(said_now, assets):
        return AssetUsed(code=code)
    named_now = _found_codes(said_now, _forms(assets))
    if not named_now and said_before is not None and code in assets_named(said_before, assets):
        return AssetUsed(code=code)
    return AssetDropped(given=given, why=f"Not narrowed to {code}: you did not name it.")


def _whole_words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", _plain(text)))


# 同时说两边的词；找方向之前先拿掉。
_BOTH_SIDES = (
    "买入卖出",
    "买进卖出",
    "卖出买入",
    "买卖",
    "buying and selling",
    "buys and sells",
    "bought and sold",
    "buy and sell",
    "sell and buy",
)


def _sides_said(text: str, words: Iterable[tuple[str, Side]]) -> frozenset[Side]:
    left = _plain(text)
    for both in _BOTH_SIDES:
        left = left.replace(both, _MASK)
    sides: set[Side] = set()
    for word, side in words:
        pattern = re.escape(word)
        if word.isascii():
            pattern = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        if re.search(pattern, left):
            sides.add(side)
    return frozenset(sides)


def check_side(given: str, said_now: str, said_before: str | None = None) -> SideUsed | SideDropped:
    """这个函数问要不要把买卖清单收窄到模型选的方向 given。

    只认 extraction.answer_words 里买和卖的固定词。
    同时说两边的词（「买卖」、buy and sell）先拿掉，英文词要整词匹配。
    只剩下 given 这一边，就用它。
    said_before 是用户上一句话。刚说的话没点方向，而上一句只点了这一边，也用它：
    「那ETH呢」接在「10月我卖了哪些BTC」后面。

    其余情况返回 SideDropped，不收窄。
    """
    side = Side(given)
    said = _sides_said(said_now, SIDE_WORDS.items())
    if said == {side}:
        return SideUsed(side=side)
    said_then = _sides_said(said_before, SIDE_WORDS.items()) if said_before else frozenset()
    if not said and said_then == {side}:
        return SideUsed(side=side)
    return SideDropped(
        given=given,
        why=f"Not narrowed to {side.value}s: what you said does not name {side.value}s alone.",
    )
