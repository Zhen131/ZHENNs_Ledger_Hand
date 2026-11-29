"""这个文件管一件事：一个词指哪种货币，和一个单位词里指了哪几种货币。

读数的那段会把数后面的单位原样交回（"刀"、"BTC"、"个 ETH"、"个比特币"）。
单位的每一块都认识才交回：USDT 的说法、币表里的币、量词「个」，或这次调用允许的词。
这个文件说这些块里哪些指货币、指哪种，按传进来的资产表来看。

一个词指什么，就是它的 identity。指一种表里能计价的钱，用那种钱的代码，
内置表里「U」「刀」「美元」都是 USDT。指表里不能计价的钱，也用它的代码。
没有代码就用查表写法的词本身，含糊的词也一样。
指账本里没有的钱，用它的代码（没有欧元时「欧元」是 EUR），好让这笔被告知记不了。
表里有名字的资产用资产代码（「比特币」和 "BTC" 都是 BTC）。
这次调用允许的词（这笔买卖自己的币或手续费币，表里没有的），用查表写法的词本身。
表只允许跟在数后面的单位词（「股」）不指任何货币，像量词一样略过。
两个词的 identity 一样，就是同一种货币。
这个文件不读数的值，那是 core 的事。没有特别的决定。
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.coins import spoken_key

# Unicode 里叫「CJK 统一表意文字」的那一块，读数的那段也在这一块的边界上切。
_FIRST_CHINESE_CHARACTER = "一"
_LAST_CHINESE_CHARACTER = "鿿"


@dataclass(frozen=True)
class CurrencyWord:
    """这个类是单位里一个指货币的词：照写的样子，和它指的是什么。"""

    text: str
    identity: str


def identity_of(word: str, assets: AssetTable, allowed: Iterable[str] = ()) -> str | None:
    """这个函数说 word 指什么；不指这个程序认得的任何货币就返回 None。"""
    return _identity(word, assets, frozenset(spoken_key(other) for other in allowed))


def _identity(word: str, assets: AssetTable, allowed_keys: frozenset[str]) -> str | None:
    money = assets.money(word)
    if money.reading is not MoneyReading.NOT_MONEY:
        return money.code or spoken_key(word)
    missing = assets.missing_money(word)
    if missing is not None:
        return missing
    coin = assets.find(word)
    if coin is not None:
        return coin.symbol
    key = spoken_key(word)
    return key if key and key in allowed_keys else None


def word_identity(word: str, assets: AssetTable) -> str:
    """这个函数说用户写的币或货币词指什么；别的都不是时就是它自己。"""
    return identity_of(word, assets) or spoken_key(word)


def currencies_in_unit(
    unit: str, assets: AssetTable, allowed: Iterable[str] = ()
) -> tuple[CurrencyWord, ...]:
    """这个函数列出 unit 指的货币，每种一次，按写的先后。

    先把整个单位当一个词查（"Bitcoin Cash"）；查不到就按空格切开，
    汉字和别的字符相接的地方也切。一串别的字符算一个词。
    一串汉字没有空格，从左往右每处找最长的名字（「个比特币」里有「比特币」）。
    量词和别的不指货币的都略过。
    """
    allowed_keys = frozenset(spoken_key(other) for other in allowed)
    whole = _identity(unit.strip(), assets, allowed_keys)
    if whole is not None:
        return (CurrencyWord(unit.strip(), whole),)
    found: dict[str, CurrencyWord] = {}
    for word in unit.split():
        for is_chinese, run in itertools.groupby(word, key=_is_chinese):
            text = "".join(run)
            named = _names_in_chinese(text, assets, allowed_keys) if is_chinese else [text]
            for name in named:
                identity = _identity(name, assets, allowed_keys)
                if identity is not None and identity not in found:
                    found[identity] = CurrencyWord(name, identity)
    return tuple(found.values())


def _names_in_chinese(run: str, assets: AssetTable, allowed_keys: frozenset[str]) -> list[str]:
    """这个函数找出一串汉字里的名字，每处取最长的，从左往右。

    这一串来自读数的那段认下的单位，最多几十个字，所以每一段都试一遍花不了多少。
    """
    names: list[str] = []
    start = 0
    while start < len(run):
        for end in range(len(run), start, -1):
            if _identity(run[start:end], assets, allowed_keys) is not None:
                names.append(run[start:end])
                start = end
                break
        else:
            start += 1
    return names


def _is_chinese(character: str) -> bool:
    return _FIRST_CHINESE_CHARACTER <= character <= _LAST_CHINESE_CHARACTER
