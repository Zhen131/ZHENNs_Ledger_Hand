"""这个文件测一条规矩：一笔买卖时刻和 UTC 的差（偏移）必须是整数分钟。
1970 年代以前，有些时区的偏移带秒，1890 年的布达佩斯是 +01:16:20。
账本写时间的格式放不下带秒的偏移，所以检查草稿时拒绝这样的时刻，并说明原因。
只记到天的时间不带偏移，不受影响。所有买卖都是编的。
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import DraftProblems, Missing, Violation, check_draft

BUDAPEST = "Europe/Budapest"
NOW = datetime(2026, 10, 7, 9, 30, tzinfo=ZoneInfo(BUDAPEST))


def draft(occurred: OccurredTime, **changes: object) -> TradeDraft:
    """这个函数造一份草稿：买入 0.02 个 BTC，成交价 94900，手续费 0。`changes` 里的项再覆盖。"""
    made = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        fee=Decimal("0"),
        occurred=occurred,
        raw_text="bought 0.02 BTC at 94900, no fee",
    )
    return dataclasses.replace(made, **changes)  # type: ignore[arg-type]


def old(zone: str, year: int, precision: TimePrecision = TimePrecision.MINUTE) -> OccurredTime:
    """这个函数造一个很老的时刻：`year` 年 6 月 1 日中午，在 `zone` 时区，精度是 `precision`。"""
    moment = datetime(year, 6, 1, 12, 0, 1 if precision is TimePrecision.SECOND else 0)
    return OccurredTime(moment.replace(tzinfo=ZoneInfo(zone)), precision, zone)


@pytest.mark.parametrize(
    ("zone", "year", "offset"),
    [
        (BUDAPEST, 1890, "+01:16:20"),
        ("Asia/Shanghai", 1900, "+08:05:43"),
        ("America/New_York", 1880, "-04:56:02"),
    ],
)
@pytest.mark.parametrize("precision", [TimePrecision.MINUTE, TimePrecision.SECOND])
def test_a_moment_whose_offset_has_seconds_is_refused_with_its_reason(
    zone: str, year: int, offset: str, precision: TimePrecision
) -> None:
    """偏移带秒的时刻（1890 年布达佩斯、1900 年上海、1880 年纽约），精度是分钟或秒，
    检查草稿都拒绝。
    只给出「偏移带秒」这一个原因。
    """
    occurred = old(zone, year, precision)
    assert occurred.value.isoformat().endswith(offset)

    result = check_draft(draft(occurred), BUILT_IN_ASSETS, NOW)

    assert result == DraftProblems(missing=(), violations=(Violation.OFFSET_HAS_SECONDS,))


def test_an_old_day_has_no_offset_and_is_accepted() -> None:
    """1890 年 6 月 1 日这样只记到天的时间不带偏移，通过检查，得到买卖记录，时间原样保留。"""
    day = OccurredTime(date(1890, 6, 1), TimePrecision.DAY, BUDAPEST)

    result = check_draft(draft(day), BUILT_IN_ASSETS, NOW)

    assert isinstance(result, TradeRecord)
    assert result.occurred == day


@pytest.mark.parametrize(("zone", "year"), [(BUDAPEST, 1950), ("Asia/Kolkata", 1950)])
def test_an_old_moment_with_a_whole_minute_offset_is_accepted(zone: str, year: int) -> None:
    """1950 年布达佩斯和加尔各答的偏移是整数分钟，通过检查，得到买卖记录。"""
    occurred = old(zone, year)
    offset = occurred.value.utcoffset()
    assert offset is not None
    assert not offset % timedelta(minutes=1)

    assert isinstance(check_draft(draft(occurred), BUILT_IN_ASSETS, NOW), TradeRecord)


def test_the_offset_is_reported_with_every_other_problem() -> None:
    """偏移带秒的时刻，同时缺买卖方向、手续费又是负数时，三个问题一起报。
    缺的是买卖方向，违规的先是手续费为负，再是偏移带秒。
    """
    broken = draft(old(BUDAPEST, 1890), side=None, fee=Decimal("-1"))

    result = check_draft(broken, BUILT_IN_ASSETS, NOW)

    assert result == DraftProblems(
        missing=(Missing.SIDE,),
        violations=(Violation.FEE_NEGATIVE, Violation.OFFSET_HAS_SECONDS),
    )
