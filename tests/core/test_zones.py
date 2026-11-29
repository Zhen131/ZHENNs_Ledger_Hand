"""这个文件测时区名字：只认时区数据库里一字不差列出的写法。
有的磁盘不分大小写，`factory`、`europe/budapest` 也读得到，但账本不认这样写的时区。
它把数据库列出的每个名字和它们的别的写法都过一遍。
另挑几个名字，在接时区名字的三处各试一次。
三处是 `zones` 本身、一笔买卖的时间，和读时间说法。
它存在是为了防写法不对的时区名混进账本。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import available_timezones

import pytest

from ledger_hand.core.timeparse import read_time
from ledger_hand.core.trade import OccurredTime, TimePrecision
from ledger_hand.core.zones import NOT_ZONE_NAMES, is_zone_name, zone_named

LISTED = sorted(available_timezones())
TAKEN = [name for name in LISTED if name not in NOT_ZONE_NAMES]
NOW = datetime(2026, 10, 4, 10, 0, tzinfo=timezone.utc)


def other_spellings(name: str) -> set[str]:
    """这个函数返回 `name` 的另外几种写法：全小写、全大写、大小写互换，不含它自己。"""
    return {name.lower(), name.upper(), name.swapcase()} - {name}


def refused_everywhere(name: object) -> None:
    """这个函数检查 `name` 在三处都被拒绝：`is_zone_name` 为假，`zone_named`、`OccurredTime`、
    `read_time` 都报 `ValueError`。"""
    assert not is_zone_name(name)
    with pytest.raises(ValueError, match="not a time zone name"):
        zone_named(name)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="not a time zone name"):
        OccurredTime(date(2026, 10, 3), TimePrecision.DAY, name)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="not a time zone name"):
        read_time("昨天", NOW, name)  # type: ignore[arg-type]


def test_the_zone_database_lists_hundreds_of_names() -> None:
    """数据库列出的名字，去掉三个不是时区的，还剩 300 个以上。"""
    assert len(TAKEN) > 300


@pytest.mark.parametrize(
    "name", ["Europe/Budapest", "UTC", "Asia/Kathmandu", "America/St_Johns", "Etc/GMT-14"]
)
def test_a_listed_name_is_taken_everywhere(name: str) -> None:
    """数据库列出的名字（例如 `Europe/Budapest`、`UTC`、`Etc/GMT-14`），在三处地方都被接受，
    名字原样保留。"""
    assert is_zone_name(name)
    assert zone_named(name).key == name
    assert OccurredTime(date(2026, 10, 3), TimePrecision.DAY, name).time_zone == name
    assert read_time("昨天", NOW, name)


def test_every_listed_name_but_the_three_is_taken() -> None:
    """数据库列出的名字里，被拒绝的恰好是那三个不是时区的名字里列出的几个。
    这三个是 `localtime`、`Factory`、`posixrules`，其余都被接受。"""
    assert [name for name in LISTED if not is_zone_name(name)] == sorted(
        NOT_ZONE_NAMES & set(LISTED)
    )
    for name in TAKEN:
        assert zone_named(name).key == name


def test_no_other_spelling_of_a_listed_name_is_taken() -> None:
    """列出名字的别的写法（全小写、全大写、大小写互换）一个也不被接受。
    前提是它不是另一个列出的名字；这样的写法有 300 个以上。
    """
    taken = set(TAKEN)
    spellings = {other for name in LISTED for other in other_spellings(name)} - taken

    assert len(spellings) > 300
    assert [other for other in sorted(spellings) if is_zone_name(other)] == []


@pytest.mark.parametrize(
    "name",
    sorted({other for name in NOT_ZONE_NAMES for other in other_spellings(name)} | NOT_ZONE_NAMES)
    + ["europe/budapest", "EUROPE/BUDAPEST", "utc", "Utc", "asia/kathmandu", "America/St_johns"],
)
def test_a_name_spelled_otherwise_is_refused_everywhere(name: str) -> None:
    """三个不是时区的名字和它们的别的写法，在三处地方都被拒绝。
    写错大小写的名字（`europe/budapest`、`utc`）也一样。"""
    refused_everywhere(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        " Europe/Budapest",
        "Europe/Budapest ",
        "Europe//Budapest",
        "Europe/Budapest/",
        "/Europe/Budapest",
        "../zoneinfo/UTC",
        "Europe/Budapest\N{NULL}",
        "Europe/Bud\N{LATIN SMALL LETTER A WITH ACUTE}pest",
        "\N{FULLWIDTH LATIN CAPITAL LETTER U}TC",
        "+02:00",
        "GMT+2",
    ],
)
def test_text_that_is_no_listed_name_is_refused_everywhere(name: str) -> None:
    """不是任何列出名字的文本，在三处地方都被拒绝。
    例如空字符串、前后带空格、多一道斜线、带空字符、全角字母、`+02:00`、`GMT+2`。
    """
    refused_everywhere(name)


@pytest.mark.parametrize("name", [None, 5, b"UTC"])
def test_a_name_that_is_not_text_is_no_zone_name(name: object) -> None:
    """不是文字的东西（`None`、数字 5、字节串）不是时区名字，`zone_named` 对它报 `ValueError`。"""
    assert not is_zone_name(name)
    with pytest.raises(ValueError, match="not a time zone name"):
        zone_named(name)  # type: ignore[arg-type]


def test_the_answer_does_not_change_between_calls() -> None:
    """同一批名字问两遍，每个名字两次的答案都一样。"""
    assert [is_zone_name(name) for name in LISTED] == [is_zone_name(name) for name in LISTED]
