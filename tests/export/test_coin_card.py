"""这个文件测导出文件里的币卡：币的符号、全名、币安市场，全取自币表。
它存在是为了防币卡的字段、顺序写错，也防同一个币每次导出写得不一样。
用户确认过的币不知道名字和市场，不能把别处的名字或市场带进卡里。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.coins import BUILT_IN_TABLE, Coin, CoinOrigin
from ledger_hand.export.coin_card import COIN_CARD_MOMENT, coin_card, coin_card_id

# 账本里一张币卡的字段，按账本的顺序，不含本程序从不写的 `decimals`。
LEDGER_ASSET_FIELDS = [
    "id",
    "symbol",
    "name",
    "quoteCurrency",
    "binanceMapping",
    "createdAt",
    "updatedAt",
]


def built_in(symbol: str) -> Coin:
    """这个函数从内置币表里取出符号为 `symbol` 的币，找不到就让测试失败。"""
    coin = BUILT_IN_TABLE.find(symbol)
    assert coin is not None
    return coin


def test_a_coin_with_a_binance_market_gets_a_full_card() -> None:
    """BTC 有币安市场，币卡写全七个字段：编号 asset-hand-btc、全名 Bitcoin、
    市场 BTCUSDT，创建和修改时刻都是 2026-10-04T00:00:00Z。
    """
    assert coin_card(built_in("BTC")) == {
        "id": "asset-hand-btc",
        "symbol": "BTC",
        "name": "Bitcoin",
        "quoteCurrency": "USDT",
        "binanceMapping": {
            "provider": "binance",
            "symbol": "BTCUSDT",
            "baseAsset": "BTC",
            "quoteAsset": "USDT",
        },
        "createdAt": "2026-10-04T00:00:00Z",
        "updatedAt": "2026-10-04T00:00:00Z",
    }


def test_the_fields_come_in_the_ledger_s_order() -> None:
    """ETH 的币卡，字段的先后顺序和账本的一样。"""
    assert list(coin_card(built_in("ETH"))) == LEDGER_ASSET_FIELDS


def test_a_built_in_coin_without_a_known_market_has_its_market_empty() -> None:
    """内置的 XMR（门罗）没有币安市场：全名照写 Monero，市场留空。"""
    card = coin_card(built_in("XMR"))

    assert card["name"] == "Monero"
    assert card["binanceMapping"] is None


def test_a_confirmed_coin_is_named_by_its_symbol_and_has_no_market() -> None:
    """用户确认的新币 newcoin，符号和全名都是大写的 NEWCOIN。
    编号是 asset-hand-newcoin，市场留空。
    """
    table = BUILT_IN_TABLE.with_confirmed("newcoin")
    coin = table.find("NEWCOIN")
    assert coin is not None

    card = coin_card(coin)

    assert card["id"] == "asset-hand-newcoin"
    assert card["symbol"] == "NEWCOIN"
    assert card["name"] == "NEWCOIN"
    assert card["binanceMapping"] is None


def test_a_confirmed_coin_never_carries_a_name_or_market_from_elsewhere() -> None:
    """用户确认的币，即使对象里带着全名 Some Name 和市场 ZZZUSDT，
    币卡上也只写符号 ZZZ，市场留空。
    """
    coin = Coin("ZZZ", "Some Name", "ZZZUSDT", origin=CoinOrigin.USER_CONFIRMED)

    card = coin_card(coin)

    assert card["name"] == "ZZZ"
    assert card["binanceMapping"] is None


@pytest.mark.parametrize("coin", BUILT_IN_TABLE.coins, ids=lambda coin: coin.symbol)
def test_every_built_in_coin_gets_the_same_card_every_time(coin: Coin) -> None:
    """内置币表里的每个币，连造两次币卡结果相同，编号由符号算出，
    创建和修改时刻相同；有市场的，市场里的 baseAsset 就是它的符号。
    """
    first = coin_card(coin)

    assert coin_card(coin) == first
    assert first["id"] == coin_card_id(coin.symbol)
    assert first["createdAt"] == first["updatedAt"] == "2026-10-04T00:00:00Z"
    mapping = first["binanceMapping"]
    if mapping is not None:
        assert isinstance(mapping, dict)
        assert mapping["baseAsset"] == coin.symbol


def test_the_card_moment_is_fixed() -> None:
    """币卡用的固定时刻是 2026-10-04 零点，UTC。"""
    assert COIN_CARD_MOMENT.isoformat() == "2026-10-04T00:00:00+00:00"


def test_different_symbols_give_different_identifiers() -> None:
    """内置的每个币，再加上 A1、A、1，各自得到不同的编号，没有两个撞在一起。"""
    symbols = [coin.symbol for coin in BUILT_IN_TABLE.coins] + ["A1", "A", "1"]

    identifiers = {coin_card_id(symbol) for symbol in symbols}

    assert len(identifiers) == len(symbols)
