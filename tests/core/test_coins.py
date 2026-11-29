"""这个文件测币表：内置的币、查币的规则，和用户确认的新币。
它存在是为了防止币表自相矛盾。
例如两个币共用一种叫法，或 USDT 混进币里。
也防查币时被大小写、全角半角、空格弄错。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.coins import (
    BUILT_IN_COINS,
    BUILT_IN_TABLE,
    USDT_WORDS,
    Coin,
    CoinOrigin,
    CoinTable,
    means_usdt,
    spoken_key,
)
from ledger_hand.core.ledger_limits import (
    COIN_NAME_MAX_LENGTH,
    MARKET_PAIR_MAX_LENGTH,
    is_symbol,
    text_length,
)


def spoken_forms(coin: Coin) -> list[str]:
    """这个函数给出一个币所有的叫法：符号、全名和别名。"""
    return [coin.symbol, coin.name, *coin.aliases]


# --- 内置的币 ---


def test_built_in_table_is_not_empty_and_knows_the_two_largest_coins() -> None:
    """内置币表至少收了 20 个币，其中有 BTC 和 ETH。"""
    assert len(BUILT_IN_COINS) >= 20
    assert {"BTC", "ETH"} <= {coin.symbol for coin in BUILT_IN_COINS}


def test_every_built_in_symbol_is_written_the_way_the_ledger_requires() -> None:
    """内置币的符号都符合账本对符号的写法要求。"""
    assert [coin.symbol for coin in BUILT_IN_COINS if not is_symbol(coin.symbol)] == []


def test_built_in_symbols_are_unique() -> None:
    """内置币的符号没有重复的。"""
    symbols = [coin.symbol for coin in BUILT_IN_COINS]

    assert len(symbols) == len(set(symbols))


def test_usdt_is_not_in_the_built_in_table() -> None:
    """USDT 不算币，不在内置币表里，查它查不到。"""
    assert "USDT" not in {coin.symbol for coin in BUILT_IN_COINS}
    assert BUILT_IN_TABLE.find("USDT") is None


def test_every_spoken_form_points_to_exactly_one_coin() -> None:
    """每个币的符号、全名、别名（比如「大饼」）各自只指一个币。
    两个币不会共用同一种叫法。
    """
    owners: dict[str, set[str]] = {}
    for coin in BUILT_IN_COINS:
        for form in spoken_forms(coin):
            owners.setdefault(spoken_key(form), set()).add(coin.symbol)

    assert {key: symbols for key, symbols in owners.items() if len(symbols) > 1} == {}


def test_every_spoken_form_finds_its_own_coin() -> None:
    """用一个币的任何一种叫法去查，都能查到它自己。"""
    for coin in BUILT_IN_COINS:
        for form in spoken_forms(coin):
            assert BUILT_IN_TABLE.find(form) is coin, form


def test_no_usdt_word_is_also_a_way_to_say_a_coin() -> None:
    """指 USDT 的说法（如「U」「美元」）不会同时是某个币的叫法。
    用它们查币表，查不到任何币。
    """
    coin_keys = {spoken_key(form) for coin in BUILT_IN_COINS for form in spoken_forms(coin)}

    assert coin_keys & USDT_WORDS == set()
    assert [word for word in USDT_WORDS if BUILT_IN_TABLE.find(word) is not None] == []


def test_every_built_in_name_fits_the_ledger() -> None:
    """内置币的全名不为空，长度没有超过账本允许的最大值。"""
    for coin in BUILT_IN_COINS:
        assert coin.name, coin.symbol
        assert text_length(coin.name) <= COIN_NAME_MAX_LENGTH, coin.symbol


def test_every_built_in_market_pair_is_the_symbol_quoted_in_usdt() -> None:
    """有交易对的内置币，交易对都是「符号加 USDT」，例：BTC 对 BTCUSDT。
    长度不超过账本允许的最大值。
    """
    for coin in BUILT_IN_COINS:
        if coin.binance_pair is not None:
            assert coin.binance_pair == f"{coin.symbol}USDT"
            assert text_length(coin.binance_pair) <= MARKET_PAIR_MAX_LENGTH


def test_some_built_in_coins_have_no_market_pair() -> None:
    """内置币里有一些没有币安的交易对。"""
    assert [coin.symbol for coin in BUILT_IN_COINS if coin.binance_pair is None] != []


def test_every_built_in_coin_is_marked_built_in() -> None:
    """内置币表里的币，来源都标成「内置」。"""
    assert {coin.origin for coin in BUILT_IN_COINS} == {CoinOrigin.BUILT_IN}


def test_usdt_words_are_stored_in_their_lookup_form() -> None:
    """指 USDT 的说法在清单里，已经是查表时用的写法（半角、大写）。
    清单里有 USDT。
    """
    assert {spoken_key(word) for word in USDT_WORDS} == USDT_WORDS
    assert "USDT" in USDT_WORDS


# --- 查币 ---


@pytest.mark.parametrize(
    ("spoken", "symbol"),
    [
        ("BTC", "BTC"),
        ("btc", "BTC"),
        ("Btc", "BTC"),
        ("  BTC\t", "BTC"),
        ("ＢＴＣ", "BTC"),
        ("ｂｔｃ", "BTC"),
        ("\N{IDEOGRAPHIC SPACE}比特币\N{IDEOGRAPHIC SPACE}", "BTC"),
        ("Bitcoin", "BTC"),
        ("bitcoin", "BTC"),
        ("比特币", "BTC"),
        ("大饼", "BTC"),
        ("以太坊", "ETH"),
        ("以太", "ETH"),
        ("ETHEREUM", "ETH"),
        ("以太经典", "ETC"),
        ("bitcoin cash", "BCH"),
        ("Bitcoin   Cash", "BCH"),
        ("狗狗币", "DOGE"),
        ("usdc", "USDC"),
    ],
)
def test_lookup_ignores_case_width_and_surrounding_whitespace(spoken: str, symbol: str) -> None:
    """查币不分大小写、全角半角，也不管首尾空白，并且要整段对上。
    例：「ＢＴＣ」「 比特币 」「bitcoin cash」都能查到对应的币。
    """
    found = BUILT_IN_TABLE.find(spoken)

    assert found is not None
    assert found.symbol == symbol


@pytest.mark.parametrize("spoken", ["PEPE2", "NOSUCHCOIN", "不存在币", "", "   ", "BT", "比特"])
def test_unknown_text_finds_nothing(spoken: str) -> None:
    """表里没有的叫法，只对上一部分的也不算，空的也不算，都查不到币。
    例：「BT」不是 BTC，「比特」不是比特币。
    """
    assert BUILT_IN_TABLE.find(spoken) is None


@pytest.mark.parametrize(
    "spoken",
    [
        "USDT",
        "usdt",
        "U",
        "u",
        "ＵＳＤＴ",
        " USDT ",
        "USD",
        "$",
        "＄",
        "刀",
        "美刀",
        "美元",
        "美金",
    ],
)
def test_word_for_usdt_is_recognised(spoken: str) -> None:
    """「U」「美元」「$」「刀」这些说法，不管大小写、全角半角，都认成指 USDT。"""
    assert means_usdt(spoken)


@pytest.mark.parametrize("spoken", ["BTC", "USDC", "CNY", "EUR", "元", "块", "人民币", "", "US"])
def test_other_word_does_not_mean_usdt(spoken: str) -> None:
    """BTC、USDC、「元」「人民币」、空的、「US」这些，不当成指 USDT。"""
    assert not means_usdt(spoken)


# --- 用户确认的新币 ---


def test_confirmed_coin_joins_a_new_table() -> None:
    """用户确认新币 pepe2 后，得到一张新币表。
    新表里能查到它，来源标成「用户确认」，原来的币都还在。
    """
    table = BUILT_IN_TABLE.with_confirmed("pepe2")

    coin = table.find("PEPE2")
    assert coin == Coin(
        symbol="PEPE2",
        name="PEPE2",
        binance_pair=None,
        aliases=(),
        origin=CoinOrigin.USER_CONFIRMED,
    )
    assert table.find(" pepe2 ") is coin
    assert table.coins[:-1] == BUILT_IN_TABLE.coins


def test_confirming_a_coin_leaves_the_original_table_alone() -> None:
    """确认新币不改动原来的那张币表。
    原表里仍然查不到它。
    """
    BUILT_IN_TABLE.with_confirmed("PEPE2")

    assert BUILT_IN_TABLE.find("PEPE2") is None
    assert BUILT_IN_TABLE.coins == BUILT_IN_COINS


def test_confirming_a_coin_that_is_already_known_changes_nothing() -> None:
    """确认一个表里已有的币（如「比特币」），原表原样返回。"""
    assert BUILT_IN_TABLE.with_confirmed("比特币") is BUILT_IN_TABLE


def test_several_coins_can_be_confirmed_one_after_another() -> None:
    """接连确认 PEPE2 和 WIF 两个新币，按确认的先后都留在表里。"""
    table = BUILT_IN_TABLE.with_confirmed("PEPE2").with_confirmed("WIF")

    confirmed = [coin.symbol for coin in table.coins if coin.origin is CoinOrigin.USER_CONFIRMED]
    assert confirmed == ["PEPE2", "WIF"]


@pytest.mark.parametrize("spoken", ["", "狗狗币2号", "BT-C", "X" * 33, "USDT", "刀", "U"])
def test_text_that_cannot_be_a_coin_symbol_cannot_be_confirmed(spoken: str) -> None:
    """不能当币符号的文字不能被确认成币，会报错。
    例：空的、中文、带横杠、33 位长，或指 USDT 的说法。
    """
    with pytest.raises(ValueError, match="cannot be a coin symbol"):
        BUILT_IN_TABLE.with_confirmed(spoken)


# --- 自相矛盾的币和币表会被拒绝 ---


@pytest.mark.parametrize("symbol", ["btc", "", "BT-C", "USDT", "X" * 33])
def test_coin_with_a_malformed_symbol_is_refused(symbol: str) -> None:
    """符号写错（小写、空的、带横杠、是 USDT、33 位长）的币，建不出来，会报错。"""
    with pytest.raises(ValueError, match="symbol"):
        Coin(symbol=symbol, name="Some Coin")


@pytest.mark.parametrize("name", ["", "N" * 129])
def test_coin_with_a_name_the_ledger_would_refuse_is_refused(name: str) -> None:
    """全名是空的，或长到 129 个字符，账本不收，这样的币建不出来。"""
    with pytest.raises(ValueError, match="name"):
        Coin(symbol="ABC", name=name)


@pytest.mark.parametrize("pair", ["", " ABCUSDT", "ABCUSDT ", "P" * 33])
def test_coin_with_a_market_pair_the_ledger_would_refuse_is_refused(pair: str) -> None:
    """交易对是空的、带首尾空格、或长到 33 个字符，账本不收。
    这样的币建不出来，会报错。
    """
    with pytest.raises(ValueError, match="market pair"):
        Coin(symbol="ABC", name="Some Coin", binance_pair=pair)


def test_table_with_one_spoken_form_for_two_coins_is_refused() -> None:
    """两个币共用同一种叫法（大小写不同也算同一种），币表建不出来，会报错。"""
    first = Coin(symbol="ABC", name="First Coin", aliases=("shared",))
    second = Coin(symbol="XYZ", name="Second Coin", aliases=("Shared",))

    with pytest.raises(ValueError, match="SHARED"):
        CoinTable((first, second))


def test_table_with_the_same_symbol_twice_is_refused() -> None:
    """同一个符号出现两次，币表建不出来，会报错。"""
    with pytest.raises(ValueError, match="ABC"):
        CoinTable((Coin(symbol="ABC", name="First"), Coin(symbol="ABC", name="Second")))


@pytest.mark.parametrize("alias", ["刀", "usd", "U"])
def test_table_with_a_usdt_word_as_a_coin_alias_is_refused(alias: str) -> None:
    """币的别名是指 USDT 的说法（「刀」「usd」「U」），币表建不出来，会报错。"""
    with pytest.raises(ValueError, match="USDT"):
        CoinTable((Coin(symbol="ABC", name="Some Coin", aliases=(alias,)),))


def test_empty_table_knows_no_coin() -> None:
    """一张空的币表，什么币都查不到。"""
    assert CoinTable(()).find("BTC") is None
