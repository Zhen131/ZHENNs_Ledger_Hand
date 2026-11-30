"""这个文件测「一个词指哪种货币，一个单位里指了哪几种货币」。
数后面的单位是用户自己写的，要靠它填计价货币和手续费货币。
它存在是为了防两种错。
一是把指同一种币的几种写法当成不同的币，二是把不是币的词当成币。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.extraction.unit_currency import (
    CurrencyWord,
    currencies_in_unit,
    identity_of,
    word_identity,
)


@pytest.mark.parametrize(
    ("word", "identity"),
    [
        ("USDT", "USDT"),
        ("u", "USDT"),
        ("刀", "USDT"),
        ("美元", "USDT"),
        ("$", "USDT"),
        ("ＵＳＤＴ", "USDT"),
        ("BTC", "BTC"),
        ("btc", "BTC"),
        ("比特币", "BTC"),
        ("大饼", "BTC"),
        ("𝐁𝐓𝐂", "BTC"),
        ("Bitcoin Cash", "BCH"),
        ("以太经典", "ETC"),
    ],
)
def test_words_the_program_knows_name_their_currency(word: str, identity: str) -> None:
    """程序认得的词，指的是对应的币，十三组。
    例如「u」「刀」「美元」「$」和全角的「ＵＳＤＴ」都是 USDT。
    「比特币」「大饼」和粗体的「𝐁𝐓𝐂」都是 BTC，「Bitcoin Cash」是 BCH，「以太经典」是 ETC。
    """
    assert identity_of(word, BUILT_IN_ASSETS) == identity


@pytest.mark.parametrize("word", ["", "个", "coin", "BONK", "sats", "元", "¥", "BTCUSDT"])
def test_other_words_name_nothing(word: str) -> None:
    """别的词什么也不指，八组。
    例如空字符串、量词「个」、「coin」、没传进来的「BONK」、「sats」、「元」、「¥」。
    """
    assert identity_of(word, BUILT_IN_ASSETS) is None


def test_a_word_allowed_for_the_call_names_itself_in_lookup_form() -> None:
    """这次调用允许的词，指它自己，写成查表用的写法（大写、半角）。
    允许 BONK（大写小写都行）时，「bonk」和全角「ＢＯＮＫ」都指 BONK。
    只允许 `PEPE2` 时，`BONK` 什么也不指。
    """
    assert identity_of("bonk", BUILT_IN_ASSETS, ("BONK",)) == "BONK"
    assert identity_of("ＢＯＮＫ", BUILT_IN_ASSETS, ("bonk",)) == "BONK"
    assert identity_of("BONK", BUILT_IN_ASSETS, ("PEPE2",)) is None


def test_the_identity_of_a_users_word_is_itself_when_nothing_else() -> None:
    """用户写的词，认得的指它对应的币，不认得的就指它自己（查表写法）。
    「比特币」是 BTC，「bonk」是 BONK，「U」是 USDT。
    """
    assert word_identity("比特币", BUILT_IN_ASSETS) == "BTC"
    assert word_identity("bonk", BUILT_IN_ASSETS) == "BONK"
    assert word_identity("U", BUILT_IN_ASSETS) == "USDT"


@pytest.mark.parametrize(
    ("unit", "expected"),
    [
        ("刀", [("刀", "USDT")]),
        ("USDT", [("USDT", "USDT")]),
        ("BTC", [("BTC", "BTC")]),
        ("个", []),
        ("coins", []),
        ("个 BTC", [("BTC", "BTC")]),
        ("个比特币", [("比特币", "BTC")]),
        ("枚以太坊", [("以太坊", "ETH")]),
        ("个以太经典", [("以太经典", "ETC")]),
        ("BTC USDT", [("BTC", "BTC"), ("USDT", "USDT")]),
        ("BTC 比特币", [("BTC", "BTC")]),
        ("Bitcoin Cash", [("Bitcoin Cash", "BCH")]),
        ("个BTC", [("BTC", "BTC")]),
    ],
)
def test_a_unit_names_each_of_its_currencies_once(
    unit: str, expected: list[tuple[str, str]]
) -> None:
    """一个单位里每种币只算一次，十三组。
    「个」「coins」不指币，「个比特币」找出「比特币」，「BTC USDT」找出两种。
    「BTC 比特币」指的是同一种币，只算一次。「Bitcoin Cash」整个当一个词。
    """
    found = currencies_in_unit(unit, BUILT_IN_ASSETS)

    assert found == tuple(CurrencyWord(text, identity) for text, identity in expected)


def test_a_unit_may_name_a_coin_allowed_for_the_call() -> None:
    """单位里可以有这次调用允许的币：允许「邦克」，「个邦克」里就找出「邦克」。
    允许 `BONK` 时能找出，没允许时找不出。
    """
    assert currencies_in_unit("个邦克", BUILT_IN_ASSETS, ("邦克",)) == (
        CurrencyWord("邦克", "邦克"),
    )
    assert currencies_in_unit("BONK", BUILT_IN_ASSETS, ("BONK",)) == (CurrencyWord("BONK", "BONK"),)
    assert currencies_in_unit("BONK", BUILT_IN_ASSETS) == ()
