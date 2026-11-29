"""这个文件测 `read_time` 怎么读没说年的日期，或没说月的日子，而且那一天还没到。
现在是 10 月 7 日，用户说「10月8号」，可能指去年的 10 月 8 日，也可能是口误。
程序不替用户选，返回「有歧义」；7 号说「8号」也一样。
只有今年（本月）根本没有这一天，才照旧往前找更早的。
现在的时刻总是传进去的，所有说法都是编的。
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.timeparse import (
    Refusal,
    TimeRecognised,
    TimeRefused,
    read_time,
    write_time,
)

BUDAPEST = "Europe/Budapest"
# 布达佩斯的一个早上。
NOW = datetime(2026, 10, 7, 9, 15, tzinfo=ZoneInfo(BUDAPEST))


def day_of(text: str, now: datetime = NOW) -> str:
    """这个函数读 `text`：读成了就返回「日期 精度」，没读成就返回拒绝原因的名字。"""
    reading = read_time(text, now, BUDAPEST)
    if isinstance(reading, TimeRefused):
        return reading.reason.name
    assert isinstance(reading, TimeRecognised), reading
    return f"{write_time(reading.time)} {reading.time.precision.value}"


@pytest.mark.parametrize(
    "text", ["10月8号", "Dec 25", "8号", "Oct 8", "12月25号", "8 October", "31号", "10月8号 9点"]
)
def test_a_day_still_to_come_this_year_or_this_month_is_ambiguous(text: str) -> None:
    """现在是 10 月 7 日。没说年的将来日期（「10月8号」「Dec 25」），和没说月的将来日子（「8号」
    「31号」），都返回「有歧义」。
    后面带钟点的「10月8号 9点」也一样。
    """
    assert read_time(text, NOW, BUDAPEST) == TimeRefused(Refusal.AMBIGUOUS)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("10月7号", "2026-10-07 day"),
        ("10月6号", "2026-10-06 day"),
        ("9月8号", "2026-09-08 day"),
        ("7号", "2026-10-07 day"),
        ("1号", "2026-10-01 day"),
        ("Jan 1", "2026-01-01 day"),
        ("10月6号晚上9点", "2026-10-06T21:00:00+02:00 minute"),
    ],
)
def test_a_day_that_has_come_is_read_as_before(text: str, expected: str) -> None:
    """已经到过的日子照旧读：「9月8号」读成 2026-09-08，「7号」读成 2026-10-07，「Jan 1」
    读成 2026-01-01。
    带了钟点的「10月6号晚上9点」精确到分钟。
    """
    assert day_of(text) == expected


def test_a_leap_day_in_a_year_without_one_is_still_looked_for_further_back() -> None:
    """今年没有 2 月 29 号，就往前找最近有的一年。
    现在是 2026 年时，「2月29号」读成 2024-02-29；现在是 2027-01-15 时，「Feb 29」
    也读成 2024-02-29。
    """
    assert day_of("2月29号") == "2024-02-29 day"
    assert day_of("Feb 29", datetime(2027, 1, 15, 12, 0, tzinfo=ZoneInfo(BUDAPEST))) == (
        "2024-02-29 day"
    )


def test_a_day_this_month_does_not_have_is_still_looked_for_further_back() -> None:
    """现在是 2026-09-15，这个月没有 31 号，「31号」往前找到 2026-08-31。"""
    mid_september = datetime(2026, 9, 15, 12, 0, tzinfo=ZoneInfo(BUDAPEST))

    assert day_of("31号", mid_september) == "2026-08-31 day"


@pytest.mark.parametrize("text", ["今年10月8号", "这个月8号", "2026年10月8号"])
def test_a_day_whose_year_or_month_was_said_is_in_the_future_as_before(text: str) -> None:
    """已经说了年或月的将来日子，不算说不准，返回「在将来」，因为年或月已经点明了。
    例如「今年10月8号」「这个月8号」「2026年10月8号」。
    """
    assert read_time(text, NOW, BUDAPEST) == TimeRefused(Refusal.IN_THE_FUTURE)


def test_today_said_without_its_year_is_today() -> None:
    """说今天的日子，不用说年也读成今天：「10月7号」「7号」都是 2026-10-07。
    现在是 9:15，「10月7号 9点」读成当天 09:00，「10月7号 10点」还没到，返回「在将来」。
    """
    assert day_of("10月7号") == "2026-10-07 day"
    assert day_of("7号") == "2026-10-07 day"
    assert day_of("10月7号 9点") == "2026-10-07T09:00:00+02:00 minute"
    assert read_time("10月7号 10点", NOW, BUDAPEST) == TimeRefused(Refusal.IN_THE_FUTURE)
