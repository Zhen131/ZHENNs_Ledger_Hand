"""这个文件测记账用的时刻怎么写成文字：UTC，日期和时间间一个 T，到秒，末尾一个 Z。
它存在是为了防时刻因为时区或机器不同写成不同的样子，导致账本读错。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.export.moments import write_moment


@pytest.mark.parametrize(
    ("moment", "written"),
    [
        (datetime(2026, 10, 4, 7, 41, tzinfo=timezone.utc), "2026-10-04T07:41:00Z"),
        (datetime(2026, 10, 4, 9, 41, tzinfo=ZoneInfo("Europe/Budapest")), "2026-10-04T07:41:00Z"),
        (datetime(2026, 10, 4, 3, 41, tzinfo=ZoneInfo("America/New_York")), "2026-10-04T07:41:00Z"),
        (datetime(2026, 1, 1, 5, 0, tzinfo=ZoneInfo("Asia/Shanghai")), "2025-12-31T21:00:00Z"),
        (
            datetime(2026, 10, 4, 7, 41, tzinfo=timezone(timedelta(hours=5, minutes=45))),
            "2026-10-04T01:56:00Z",
        ),
        (datetime(999, 3, 1, 0, 0, tzinfo=timezone.utc), "0999-03-01T00:00:00Z"),
    ],
)
def test_a_moment_is_written_in_utc_to_the_second(moment: datetime, written: str) -> None:
    """各个时区的同一时刻都换成 UTC 来写。
    例如布达佩斯 09:41 和纽约 03:41 都写成 07:41Z，尼泊尔 +05:45 的 07:41 写成 01:56Z。
    另有上海跨年的一例，和公元 999 年写成四位年份的一例。
    """
    assert write_moment(moment) == written


def test_a_part_of_a_second_is_dropped_not_rounded() -> None:
    """07:41:59.999999 写成 07:41:59，不足一秒的部分丢掉，不进位到 07:42:00。"""
    moment = datetime(2026, 10, 4, 7, 41, 59, 999_999, tzinfo=timezone.utc)

    assert write_moment(moment) == "2026-10-04T07:41:59Z"


def test_a_moment_without_an_offset_is_refused() -> None:
    """时刻没带时区偏移，就报 ValueError，说需要时区偏移。"""
    with pytest.raises(ValueError, match="needs a time zone offset"):
        write_moment(datetime(2026, 10, 4, 7, 41))
