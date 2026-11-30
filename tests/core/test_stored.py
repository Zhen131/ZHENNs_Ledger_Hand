"""这个文件测 `StoredTrade`：存进小账的一笔买卖，带编号、记录、创建时刻和最后改动时刻。
小账是手自己存在本机的那份买卖记录。
测它记下什么、不能被改、哪些时刻会被拒绝。
它存在是为了防时刻出错：缺时区、改动比创建还早，或者拨回时钟那一小时被比错。
所有数额都是编的。
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeRecord

BUDAPEST_ZONE = ZoneInfo("Europe/Budapest")

RECORD = TradeRecord(
    side=Side.BUY,
    coin="BTC",
    quantity=Decimal("0.02"),
    price=Decimal("94900"),
    total=Decimal("1898"),
    quote="USDT",
    derived=None,
    fee=Decimal("2"),
    fee_coin="USDT",
    occurred=OccurredTime(date(2026, 10, 3), TimePrecision.DAY, "Europe/Budapest"),
    raw_text="昨天买了 0.02 BTC，94900，手续费 2 USDT",
)

CREATED = datetime(2026, 10, 4, 7, 41, tzinfo=timezone.utc)


def stored(**changes: Any) -> StoredTrade:
    """这个函数造一笔存下来的买卖：先填好编号、记录和两个时刻，再用 `changes` 里的值覆盖。"""
    values: dict[str, Any] = {
        "id": "trade-0001",
        "record": RECORD,
        "created_at": CREATED,
        "updated_at": CREATED,
    }
    values.update(changes)
    return StoredTrade(**values)


def test_a_stored_trade_keeps_what_it_was_given() -> None:
    """改动时刻比创建时刻晚 5 分钟。
    取出来的编号、记录、两个时刻，都和造的时候给的一样。"""
    later = CREATED + timedelta(minutes=5)

    trade = stored(updated_at=later)

    assert trade.id == "trade-0001"
    assert trade.record is RECORD
    assert trade.created_at == CREATED
    assert trade.updated_at == later


def test_a_stored_trade_cannot_be_changed() -> None:
    """存下来的买卖造好后不能再改：改它的编号会报 `FrozenInstanceError`。"""
    with pytest.raises(dataclasses.FrozenInstanceError):
        stored().id = "other"  # type: ignore[misc]


def test_creation_and_change_may_be_the_same_moment() -> None:
    """创建时刻和最后改动时刻可以是同一时刻。"""
    assert stored(updated_at=CREATED).updated_at == CREATED


def test_moments_in_different_zones_are_compared_as_instants() -> None:
    """两个时刻按它们真正的先后比，不管写在哪个时区：布达佩斯 09:41 等于 UTC 07:41，可以收下。
    早一秒就算改动早于创建，报 `ValueError`。
    """
    # 布达佩斯的 09:41 就是 UTC 的 07:41，是同一个时刻，不是晚了两小时。
    same_instant = datetime(2026, 10, 4, 9, 41, tzinfo=BUDAPEST_ZONE)

    assert stored(updated_at=same_instant).updated_at == same_instant
    with pytest.raises(ValueError, match="changed before it was created"):
        stored(updated_at=same_instant - timedelta(seconds=1))


def test_a_change_before_the_creation_is_refused() -> None:
    """改动时刻比创建时刻早 1 微秒，报 `ValueError`。"""
    with pytest.raises(ValueError, match="changed before it was created"):
        stored(updated_at=CREATED - timedelta(microseconds=1))


def test_the_hour_shown_twice_is_told_apart_by_its_instant() -> None:
    """拨回时钟那天，02:30 出现两次。先出现的当创建、后出现的当改动，收下；
    反过来就是改动早于创建，
    报 `ValueError`。"""
    # 2025-10-26 的 02:30 在布达佩斯出现两次：先是 +02:00，一小时后是 +01:00。
    # 只比墙上钟点的话，这两次是相等的。
    first = datetime(2025, 10, 26, 2, 30, tzinfo=BUDAPEST_ZONE, fold=0)
    second = datetime(2025, 10, 26, 2, 30, tzinfo=BUDAPEST_ZONE, fold=1)

    assert stored(created_at=first, updated_at=second).updated_at == second
    with pytest.raises(ValueError, match="changed before it was created"):
        stored(created_at=second, updated_at=first)


@pytest.mark.parametrize("name", ["created_at", "updated_at"])
def test_a_moment_without_an_offset_is_refused(name: str) -> None:
    """创建时刻或改动时刻不带时区偏移，报 `ValueError`。两个字段各测一次。"""
    naive = datetime(2026, 10, 4, 7, 41)

    with pytest.raises(ValueError, match=f"{name} must carry a time zone offset"):
        stored(**{name: naive})


@pytest.mark.parametrize(
    ("changes", "complaint"),
    [
        ({"id": 1}, "an identifier is text"),
        ({"record": None}, "holds a TradeRecord"),
        ({"created_at": "2026-10-04T07:41:00Z"}, "created_at must be a datetime"),
        ({"updated_at": date(2026, 10, 4)}, "updated_at must be a datetime"),
    ],
)
def test_values_of_the_wrong_kind_are_refused(changes: dict[str, Any], complaint: str) -> None:
    """给的值种类不对，报 `TypeError`。
    四组各不相同：编号不是文字、记录不是 `TradeRecord`、创建时刻是字符串、改动时刻是日期。
    """
    with pytest.raises(TypeError, match=complaint):
        stored(**changes)
