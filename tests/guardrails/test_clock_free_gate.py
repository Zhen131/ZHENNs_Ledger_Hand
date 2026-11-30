"""这个文件测「不读时钟」守卫的判断函数 `clock_problems`：读时钟、读本机时区的写法，它认不认得出来。

`test_repo_clock_free_parts.py` 用同一个函数去扫真包的 `asking/` 和 `flows/`。
这里把 `test_layering.py` 的表里列的各种读法直接喂给它，每一种都必须被认出来。
处理外面递进来的时间的代码，守卫一向放行，现在也必须继续放行。
例外是带时区的 `fromtimestamp`：守卫一向拒绝，现在也照旧拒绝。
"""

from __future__ import annotations

import pytest

from tests.guardrails.test_layering import (
    CLOCK_READS,
    LOCAL_ZONE_READS,
    MORE_LOCAL_ZONE_READS,
    MORE_PURE_ZONE_CODE,
    PURE_TIME_CODE,
    TIME_MODULE_CLOCK_READS,
    TIME_MODULE_ZONE_READS,
    lines,
)
from tests.guardrails.test_repo_clock_free_parts import Rule, clock_problems

# 再手写一遍守卫以前漏过的 3 种。这样上面的表就算改了，它们也一直被测到。
ONCE_MISSED = [
    lines("from datetime import datetime", "read_clock = datetime.now"),
    lines("def local(moment):", "    return moment.astimezone(None)"),
    lines("def local(moment):", "    return moment.astimezone(tz=None)"),
]

# 另外几种读时钟的方法：只递出去、没有调用，分层检查也这样处理。
HANDED_OVER = [
    lines("from datetime import datetime", "read_clock = datetime.utcnow"),
    lines("from datetime import date", "read_day = date.today"),
    lines("import datetime", "read_clock = datetime.datetime.now"),
]

# 对任何东西调 `.fromtimestamp(...)`，不管给没给时区，守卫一向都拒绝。
WITH_FROMTIMESTAMP = [source for source in PURE_TIME_CODE if "fromtimestamp" in source]
ALWAYS_LET_THROUGH = [
    *(source for source in PURE_TIME_CODE if "fromtimestamp" not in source),
    *MORE_PURE_ZONE_CODE,
    # `flows/` 读递给它的时刻的写法。
    lines("def moment(setting):", "    return setting.now"),
    lines("def day(setting, zone):", "    return setting.now.astimezone(zone).date()"),
]


def rules_found(source: str) -> set[Rule]:
    """返回 `source` 触犯了守卫的哪几条规则。"""
    return {problem.rule for problem in clock_problems(source)}


@pytest.mark.parametrize("source", CLOCK_READS + LOCAL_ZONE_READS + MORE_LOCAL_ZONE_READS)
def test_the_gate_finds_every_read_of_the_clock_or_the_zone(source: str) -> None:
    """读时钟、碰本机时区的 22 种写法，守卫都要报 `CLOCK_OR_ZONE`。"""
    assert Rule.CLOCK_OR_ZONE in rules_found(source)


@pytest.mark.parametrize("source", TIME_MODULE_CLOCK_READS + TIME_MODULE_ZONE_READS)
def test_the_gate_finds_every_read_through_the_time_module(source: str) -> None:
    """通过 `time` 模块读时钟、读时区的 16 种写法，守卫都要报 `TIME_MODULE`。"""
    assert Rule.TIME_MODULE in rules_found(source)


@pytest.mark.parametrize("source", ONCE_MISSED + HANDED_OVER)
def test_the_gate_finds_what_it_used_to_let_through(source: str) -> None:
    """守卫以前漏过的 3 种，和只递出去不调用的 3 种，现在都只报 `CLOCK_OR_ZONE`。
    例如 `datetime.now` 不加括号、`astimezone(None)`、`date.today` 不调用。
    """
    assert rules_found(source) == {Rule.CLOCK_OR_ZONE}


def test_the_ones_once_missed_are_in_the_tables() -> None:
    """守卫以前漏过的那 3 种，都在 `test_layering.py` 的读时钟、碰时区表里。"""
    assert all(source in CLOCK_READS + LOCAL_ZONE_READS for source in ONCE_MISSED)


@pytest.mark.parametrize("source", ALWAYS_LET_THROUGH)
def test_the_gate_still_lets_time_passed_in_through(source: str) -> None:
    """外面递进来的时刻和时区的处理代码，共 12 种写法，守卫照旧放行，一条问题也不报。
    例如 `astimezone(zone)`、`ZoneInfo("Europe/Budapest")`、`setting.now`。
    """
    assert clock_problems(source) == []


@pytest.mark.parametrize("source", WITH_FROMTIMESTAMP)
def test_the_gate_still_refuses_fromtimestamp_even_with_a_zone(source: str) -> None:
    """`fromtimestamp` 就算带了时区，守卫也照旧拒绝，只报 `CLOCK_OR_ZONE`。"""
    assert rules_found(source) == {Rule.CLOCK_OR_ZONE}


def test_the_tables_hold_two_fromtimestamp_calls_with_a_zone() -> None:
    """表里带时区的 `fromtimestamp` 正好 2 种，放行的一边是 12 种。"""
    # 数字手写出来，防止上面那样一分为二以后，有一边悄悄变成空的。
    assert len(WITH_FROMTIMESTAMP) == 2
    assert len(ALWAYS_LET_THROUGH) == len(PURE_TIME_CODE) - 2 + len(MORE_PURE_ZONE_CODE) + 2


def test_a_problem_names_its_line() -> None:
    """第 4 行写了 `moment.astimezone(None)`，守卫应当只报一条。
    行号是 4，规则是 `CLOCK_OR_ZONE`。
    """
    source = lines('"""Flows."""', "", "def local(moment):", "    return moment.astimezone(None)")

    (problem,) = clock_problems(source)

    assert problem.line == 4
    assert problem.rule is Rule.CLOCK_OR_ZONE
