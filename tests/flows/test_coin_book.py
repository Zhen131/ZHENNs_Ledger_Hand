"""这个文件测用户确认过的币，在小账和币表之间怎么来回。
记账时确认的币要并进币表；存买卖的时候，只留下这些买卖真用到的、确认过的币。
它存在是为了防确认过的币丢了，或没用到的币被白白留下。
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

from ledger_hand.core.book import ConfirmedCoin
from ledger_hand.core.coins import BUILT_IN_TABLE, CoinOrigin
from ledger_hand.flows.coin_book import coins_to_keep, with_confirmed_coins
from tests.storage.invented import records

AT = datetime(2026, 10, 9, 6, 0, tzinfo=timezone.utc)


def confirmed(*symbols: str) -> list[ConfirmedCoin]:
    return [ConfirmedCoin(symbol=symbol, confirmed_at=AT) for symbol in symbols]


def test_kept_coins_join_the_table_as_coins_the_user_confirmed() -> None:
    """小账里留着 PIKA 和 ZORK 两个币，并进内置币表后都找得到，来源是用户确认的。
    原来的内置币表里仍然找不到 PIKA。
    """
    table = with_confirmed_coins(BUILT_IN_TABLE, confirmed("PIKA", "ZORK"))

    for symbol in ("PIKA", "ZORK"):
        coin = table.find(symbol)
        assert coin is not None
        assert coin.origin is CoinOrigin.USER_CONFIRMED
    assert BUILT_IN_TABLE.find("PIKA") is None


def test_a_kept_coin_the_table_knows_already_changes_nothing() -> None:
    """留着的币是 BTC、XBT（币表本来就认识），或根本没有币时，币表原样不变。"""
    assert with_confirmed_coins(BUILT_IN_TABLE, confirmed("BTC", "XBT")) is BUILT_IN_TABLE
    assert with_confirmed_coins(BUILT_IN_TABLE, []) is BUILT_IN_TABLE


def test_only_the_confirmed_coins_the_records_use_are_kept() -> None:
    """币表里用户确认过 PIKA 和 ZORK。只有买卖「以太」和 BTC 的两笔记录时，一个也不留。
    只给卖 1000 个 PIKA 的那一笔时，只留 PIKA，不留没用到的 ZORK。
    """
    table = BUILT_IN_TABLE.with_confirmed("PIKA").with_confirmed("ZORK")
    every = records()

    assert coins_to_keep([every["minute"], every["day"]], table, AT) == ()
    assert coins_to_keep([every["second"]], table, AT) == tuple(confirmed("PIKA"))


def test_a_confirmed_coin_a_fee_was_paid_in_is_kept() -> None:
    """用户确认过 ZORK，一笔买 BTC 的记录把手续费币改成 ZORK。
    手续费用到了它，也应该留下 ZORK。
    """
    table = BUILT_IN_TABLE.with_confirmed("ZORK")
    fee_in_zork = dataclasses.replace(records()["minute"], fee_coin="ZORK")

    assert coins_to_keep([fee_in_zork], table, AT) == tuple(confirmed("ZORK"))
