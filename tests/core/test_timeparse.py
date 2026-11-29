"""这个文件测 `read_time` 和 `write_time`：把一句时间的说法读成确定的时间，再写成账本认的样子。
每一种说法有自己的一节。表里标 contract 的，是需求里列出的例子；标 own 的，是这些测试自己加的。
每个「现在」都写死，不读时钟。全程用两个时区：有夏令时的 `Europe/Budapest`，
和没有的 `Asia/Shanghai`。
它存在是为了防时间读错。日期差一天、上午下午弄反、将来的时间记成过去，或者拨钟那天出错，
都算出错。
读出的结果写成一行：账本记的时间和精度，或者两个候选，或者拒绝的原因。提醒另有几节单独查。
"""

from __future__ import annotations

import re
import time as stopwatch
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.timeparse import (
    Refusal,
    TimeCaution,
    TimeReading,
    TimeRecognised,
    TimeRefused,
    TwoCandidates,
    read_time,
    write_time,
)
from ledger_hand.core.trade import OccurredTime, TimePrecision

BUDAPEST = "Europe/Budapest"
SHANGHAI = "Asia/Shanghai"

# 一个星期三的下午。
NOW = datetime(2026, 10, 7, 15, 30, 20, tzinfo=ZoneInfo(SHANGHAI))
NOW_IN_BUDAPEST = datetime(2026, 10, 7, 15, 30, 20, tzinfo=ZoneInfo(BUDAPEST))


def described(reading: TimeReading) -> str:
    """这个函数把一个读出的结果写成一行。
    一行是账本会记下的时间和精度，或者两个候选，或者拒绝的原因。"""
    if isinstance(reading, TimeRecognised):
        return f"{write_time(reading.time)} {reading.time.precision.value}"
    if isinstance(reading, TwoCandidates):
        return f"{write_time(reading.earlier)} | {write_time(reading.later)}"
    return reading.reason.name


def outcome(text: str, now: datetime = NOW, zone: str = SHANGHAI) -> str:
    """这个函数读 `text`，返回上面那种一行文字。"""
    return described(read_time(text, now, zone))


def cautions(text: str, now: datetime = NOW, zone: str = SHANGHAI) -> tuple[TimeCaution, ...]:
    """这个函数读 `text`，要求读成了，返回读出时带的提醒。"""
    reading = read_time(text, now, zone)
    assert isinstance(reading, TimeRecognised | TwoCandidates), f"{text!r}: {reading!r}"
    return reading.cautions


def local(zone: str, *fields: int, fold: int = 0) -> datetime:
    """这个函数造一个 `zone` 墙上钟点的时刻。`fold` 选拨慢后重复的钟点是第几次。"""
    return datetime(*fields, tzinfo=ZoneInfo(zone), fold=fold)


def contract(text: str, expected: str) -> object:
    """这个函数造一行测试数据，编号标 contract，表示这是需求里列出的例子。"""
    return pytest.param(text, expected, id=f"contract: {text}")


def own(text: str, expected: str) -> object:
    """这个函数造一行测试数据，编号标 own，表示这是这些测试自己加的例子。"""
    return pytest.param(text, expected, id=f"own: {text}")


# --- 现在这一刻 -------------------------------------------------------------

RIGHT_NOW = [
    contract("刚才", "2026-10-07T15:30:00+08:00 minute"),
    contract("刚刚", "2026-10-07T15:30:00+08:00 minute"),
    contract("现在", "2026-10-07T15:30:00+08:00 minute"),
    contract("just now", "2026-10-07T15:30:00+08:00 minute"),
    own("此刻", "2026-10-07T15:30:00+08:00 minute"),
    own("right now", "2026-10-07T15:30:00+08:00 minute"),
    own("now", "2026-10-07T15:30:00+08:00 minute"),
    own("  刚才 ", "2026-10-07T15:30:00+08:00 minute"),
    own("Just Now", "2026-10-07T15:30:00+08:00 minute"),
    own("ＪＵＳＴ ＮＯＷ", "2026-10-07T15:30:00+08:00 minute"),
]


@pytest.mark.parametrize(("text", "expected"), RIGHT_NOW)
def test_the_present_moment_is_now_cut_to_the_minute(text: str, expected: str) -> None:
    """「刚才」「现在」「just now」这类说「现在」的说法，读成现在这一刻，砍到分钟：
    15:30:20 读成 15:30。
    大小写、前后空格、全角字母都认。
    """
    assert outcome(text) == expected


def test_the_present_moment_is_on_the_wall_clock_of_the_zone_handed_in() -> None:
    """现在是布达佩斯 15:30:20 时，「现在」读成 15:30，偏移是布达佩斯夏令时的 +02:00。"""
    assert outcome("现在", NOW_IN_BUDAPEST, BUDAPEST) == "2026-10-07T15:30:00+02:00 minute"


# --- 从现在往前数一段时间 ---------------------------------------------------

SPANS_BACK = [
    contract("20 分钟前", "2026-10-07T15:10:00+08:00 minute"),
    contract("3 小时前", "2026-10-07T12:30:00+08:00 minute"),
    contract("2 hours ago", "2026-10-07T13:30:00+08:00 minute"),
    own("二十分钟前", "2026-10-07T15:10:00+08:00 minute"),
    own("两个小时前", "2026-10-07T13:30:00+08:00 minute"),
    own("半小时前", "2026-10-07T15:00:00+08:00 minute"),
    own("半个小时前", "2026-10-07T15:00:00+08:00 minute"),
    own("一个半小时前", "2026-10-07T14:00:00+08:00 minute"),
    own("3个钟头之前", "2026-10-07T12:30:00+08:00 minute"),
    own("90 分钟以前", "2026-10-07T14:00:00+08:00 minute"),
    own("5 minutes ago", "2026-10-07T15:25:00+08:00 minute"),
    own("a minute ago", "2026-10-07T15:29:00+08:00 minute"),
    own("an hour ago", "2026-10-07T14:30:00+08:00 minute"),
    own("half an hour ago", "2026-10-07T15:00:00+08:00 minute"),
    own("45 mins ago", "2026-10-07T14:45:00+08:00 minute"),
    own("three hrs ago", "2026-10-07T12:30:00+08:00 minute"),
    own("9999 小时前", "2025-08-17T00:30:00+08:00 minute"),
]


@pytest.mark.parametrize(("text", "expected"), SPANS_BACK)
def test_a_span_back_counts_real_time_back_from_now(text: str, expected: str) -> None:
    """「20 分钟前」「2 hours ago」「半小时前」这类说法，从现在往回数真实经过的时间，
    精确到分钟。
    现在是 15:30:20 时，「3 小时前」读成 12:30。
    """
    assert outcome(text) == expected


def test_a_span_back_is_on_the_wall_clock_of_the_zone_handed_in() -> None:
    """现在是布达佩斯 15:30:20 时，「20分钟前」读成 15:10，偏移是布达佩斯夏令时的 +02:00。"""
    assert outcome("20分钟前", NOW_IN_BUDAPEST, BUDAPEST) == "2026-10-07T15:10:00+02:00 minute"


# --- 往前数几天 -------------------------------------------------------------

DAYS_BACK = [
    contract("3 天前", "2026-10-04 day"),
    contract("3 days ago", "2026-10-04 day"),
    own("三天前", "2026-10-04 day"),
    own("1 天前", "2026-10-06 day"),
    own("两天以前", "2026-10-05 day"),
    own("30 天之前", "2026-09-07 day"),
    own("a day ago", "2026-10-06 day"),
    own("ten days ago", "2026-09-27 day"),
    own("3天前晚上9点", "2026-10-04T21:00:00+08:00 minute"),
    own("3 days ago at 9:40pm", "2026-10-04T21:40:00+08:00 minute"),
]


@pytest.mark.parametrize(("text", "expected"), DAYS_BACK)
def test_days_back_count_calendar_days(text: str, expected: str) -> None:
    """「3 天前」「3 days ago」按日历往回数天，现在是 10 月 7 日时读成 10 月 4 日，只精确到天。
    后面说了钟点的（「3天前晚上9点」）精确到分钟。
    """
    assert outcome(text) == expected


# --- 指一天的词 -------------------------------------------------------------

DAY_WORDS = [
    contract("今天", "2026-10-07 day"),
    contract("昨天", "2026-10-06 day"),
    contract("前天", "2026-10-05 day"),
    contract("today", "2026-10-07 day"),
    contract("yesterday", "2026-10-06 day"),
    own("今日", "2026-10-07 day"),
    own("昨日", "2026-10-06 day"),
    own("大前天", "2026-10-04 day"),
    own("the day before yesterday", "2026-10-05 day"),
    own("Yesterday", "2026-10-06 day"),
    own("昨天下午", "2026-10-06 day"),
    own("yesterday morning", "2026-10-06 day"),
    own("this morning", "2026-10-07 day"),
    own("今天下午", "2026-10-07 day"),
    own("明天", "IN_THE_FUTURE"),
    own("后天", "IN_THE_FUTURE"),
    own("tomorrow", "IN_THE_FUTURE"),
]


@pytest.mark.parametrize(("text", "expected"), DAY_WORDS)
def test_day_words_count_calendar_days(text: str, expected: str) -> None:
    """「今天」「昨天」「前天」「大前天」这类指一天的词，按日历读成那一天，只精确到天。
    「昨天下午」「this morning」也只留日子；「明天」「后天」「tomorrow」在将来，返回「在将来」。
    """
    assert outcome(text) == expected


# --- 星期几 -----------------------------------------------------------------

WEEKDAYS = [
    contract("周五", "2026-10-02 day"),
    contract("上周五", "2026-10-02 day"),
    contract("星期三", "2026-10-07 day"),
    contract("last Friday", "2026-10-02 day"),
    contract("on Monday", "2026-10-05 day"),
    own("礼拜五", "2026-10-02 day"),
    own("周日", "2026-10-04 day"),
    own("星期天", "2026-10-04 day"),
    own("上周日", "2026-10-04 day"),
    own("上星期五", "2026-10-02 day"),
    own("上个星期五", "2026-10-02 day"),
    own("上礼拜五", "2026-10-02 day"),
    own("上个周五", "2026-10-02 day"),
    own("上上周五", "2026-09-25 day"),
    own("这周一", "2026-10-05 day"),
    own("本周五", "IN_THE_FUTURE"),
    own("下周一", "IN_THE_FUTURE"),
    own("fri", "2026-10-02 day"),
    own("on Fri.", "2026-10-02 day"),
    own("last Sunday", "2026-10-04 day"),
    own("Friday 3pm", "2026-10-02T15:00:00+08:00 minute"),
    own("星期三下午三点", "2026-10-07T15:00:00+08:00 minute"),
]


@pytest.mark.parametrize(("text", "expected"), WEEKDAYS)
def test_weekdays(text: str, expected: str) -> None:
    """说星期几的说法，读成往前最近的那一天。今天是 10 月 7 日星期三时，「周五」是 10 月 2 日，
    「周日」是 10 月 4 日。
    「本周五」「下周一」在将来；带钟点的（「Friday 3pm」）精确到分钟。
    """
    assert outcome(text) == expected


# 星期几的读法，从一周里每一天看，再加下一个星期一。
# 各列依次是：今天、周五、上周五、last Friday、last Monday、上个周五。
WEEK_OF_DAYS = [
    (date(2026, 10, 5), "2026-10-02", "2026-10-02", "2026-10-02", "2026-09-28", "2026-10-02"),
    (date(2026, 10, 6), "2026-10-02", "2026-10-02", "2026-10-02", "AMBIGUOUS", "2026-10-02"),
    (date(2026, 10, 7), "2026-10-02", "2026-10-02", "2026-10-02", "AMBIGUOUS", "2026-10-02"),
    (date(2026, 10, 8), "2026-10-02", "2026-10-02", "2026-10-02", "AMBIGUOUS", "2026-10-02"),
    (date(2026, 10, 9), "2026-10-09", "2026-10-02", "2026-10-02", "AMBIGUOUS", "2026-10-02"),
    (date(2026, 10, 10), "2026-10-09", "2026-10-02", "AMBIGUOUS", "AMBIGUOUS", "AMBIGUOUS"),
    (date(2026, 10, 11), "2026-10-09", "2026-10-02", "AMBIGUOUS", "AMBIGUOUS", "AMBIGUOUS"),
    (date(2026, 10, 12), "2026-10-09", "2026-10-09", "2026-10-09", "2026-10-05", "2026-10-09"),
]


@pytest.mark.parametrize("zone", [BUDAPEST, SHANGHAI])
@pytest.mark.parametrize("row", WEEK_OF_DAYS, ids=lambda row: row[0].strftime("%a %d"))
def test_weekdays_from_every_day_of_a_week(row: tuple[date | str, ...], zone: str) -> None:
    """从星期一到下个星期一，每天读「周五」「上周五」「last Friday」等五种说法。
    两个时区各测一遍，结果随今天是星期几变。
    有的日子说不准（例如星期二说「last Monday」），返回「有歧义」。
    """
    today, friday, friday_of_last_week, last_friday, last_monday, previous_friday = row
    assert isinstance(today, date)
    now = local(zone, today.year, today.month, today.day, 12, 0)

    def day_of(text: str) -> str:
        return outcome(text, now, zone).removesuffix(" day")

    assert day_of("周五") == friday
    assert day_of("Friday") == friday
    assert day_of("on Friday") == friday
    assert day_of("上周五") == friday_of_last_week
    assert day_of("last Friday") == last_friday
    assert day_of("last Monday") == last_monday
    assert day_of("上个周五") == previous_friday


# --- 写出来的日期 -----------------------------------------------------------

DATES = [
    contract("10 月 2 号", "2026-10-02 day"),
    contract("2026 年 10 月 2 日", "2026-10-02 day"),
    contract("2026-10-02", "2026-10-02 day"),
    contract("Oct 2", "2026-10-02 day"),
    contract("2 October", "2026-10-02 day"),
    own("十月二日", "2026-10-02 day"),
    own("二〇二六年十月二日", "2026-10-02 day"),
    own("2026/10/2", "2026-10-02 day"),
    own("2026.10.02", "2026-10-02 day"),
    own("October 2nd, 2026", "2026-10-02 day"),
    own("the 2nd of October", "2026-10-02 day"),
    own("2nd Oct 2026", "2026-10-02 day"),
    own("Sept. 30", "2026-09-30 day"),
    own("去年10月2号", "2025-10-02 day"),
    own("今年1月1日", "2026-01-01 day"),
    own("12月25号", "AMBIGUOUS"),
    own("Dec 25", "AMBIGUOUS"),
    own("10月8号", "AMBIGUOUS"),
    own("2号", "2026-10-02 day"),
    own("8号", "AMBIGUOUS"),
    own("上个月15号", "2026-09-15 day"),
    own("这个月8号", "IN_THE_FUTURE"),
    own("2月29号", "2024-02-29 day"),
    own("2027-01-01", "IN_THE_FUTURE"),
    own("今年10月8号", "IN_THE_FUTURE"),
    own("2月30号", "UNKNOWN_WORDING"),
    own("2026年2月29日", "UNKNOWN_WORDING"),
    own("上个月31号", "UNKNOWN_WORDING"),
    own("13月1号", "UNKNOWN_WORDING"),
    own("Oct 32", "UNKNOWN_WORDING"),
    own("2th Oct", "UNKNOWN_WORDING"),
    own("10月2", "UNKNOWN_WORDING"),
    own("2026年10月", "UNKNOWN_WORDING"),
    own("10月2号下午3点", "2026-10-02T15:00:00+08:00 minute"),
]


@pytest.mark.parametrize(("text", "expected"), DATES)
def test_dates_written_out(text: str, expected: str) -> None:
    """写明的日期（「10 月 2 号」「2026-10-02」「Oct 2」）都读成 2026-10-02。
    没写年的将来日期（「12月25号」「8号」）返回「有歧义」。
    不存在的日期（「2月30号」）返回「不认得」；写明年月的将来日子（「2027-01-01」）返回「在将来」。
    """
    assert outcome(text) == expected


# --- 钟点 -------------------------------------------------------------------

CLOCK_TIMES = [
    contract("9:40", "2026-10-07T09:40:00+08:00 minute"),
    contract("9 点 40", "2026-10-07T09:40:00+08:00 minute"),
    contract("九点四十", "2026-10-07T09:40:00+08:00 minute"),
    contract("三点半", "2026-10-07T03:30:00+08:00 minute"),
    contract("三点一刻", "2026-10-07T03:15:00+08:00 minute"),
    contract("3pm", "2026-10-07T15:00:00+08:00 minute"),
    contract("15:05:30", "2026-10-07T15:05:30+08:00 second"),
    own("九点零五", "2026-10-07T09:05:00+08:00 minute"),
    own("9点05", "2026-10-07T09:05:00+08:00 minute"),
    own("九点五分", "2026-10-07T09:05:00+08:00 minute"),
    own("九点十", "2026-10-07T09:10:00+08:00 minute"),
    own("9点40分30秒", "2026-10-07T09:40:30+08:00 second"),
    own("十二点", "2026-10-07T12:00:00+08:00 minute"),
    own("两点", "2026-10-07T02:00:00+08:00 minute"),
    own("零点", "2026-10-07T00:00:00+08:00 minute"),
    own("零点零分", "2026-10-07T00:00:00+08:00 minute"),
    own("零点零分零秒", "2026-10-07T00:00:00+08:00 second"),
    own("三点三刻", "2026-10-07T03:45:00+08:00 minute"),
    own("9点整", "2026-10-07T09:00:00+08:00 minute"),
    own("九点钟", "2026-10-07T09:00:00+08:00 minute"),
    own("9时40分", "2026-10-07T09:40:00+08:00 minute"),
    own("９：４０", "2026-10-07T09:40:00+08:00 minute"),
    own("3 PM", "2026-10-07T15:00:00+08:00 minute"),
    own("3:20 p.m.", "2026-10-07T15:20:00+08:00 minute"),
    own("11 o'clock", "2026-10-07T11:00:00+08:00 minute"),
    own("at 3", "2026-10-07T03:00:00+08:00 minute"),
    own("noon", "2026-10-07T12:00:00+08:00 minute"),
    own("12 noon", "2026-10-07T12:00:00+08:00 minute"),
    own("12:30pm", "2026-10-07T12:30:00+08:00 minute"),
    own("0:00", "2026-10-07T00:00:00+08:00 minute"),
    own("15:30", "2026-10-07T15:30:00+08:00 minute"),
    own("23:59", "IN_THE_FUTURE"),
    own("9:60", "UNKNOWN_WORDING"),
    own("25点", "UNKNOWN_WORDING"),
    own("15pm", "UNKNOWN_WORDING"),
    own("9点40分钟", "UNKNOWN_WORDING"),
]


@pytest.mark.parametrize(("text", "expected"), CLOCK_TIMES)
def test_clock_times(text: str, expected: str) -> None:
    """钟点的各种写法（「9:40」「九点四十」「三点半」「3pm」）读成今天的那个钟点。
    没说上午下午的按 24 小时制读（「三点半」是 03:30）；带秒的精确到秒，其余到分钟。
    不存在的钟点（「9:60」「25点」）返回「不认得」；比现在晚的「23:59」返回「在将来」。
    """
    assert outcome(text) == expected


# --- 一天里的某一段 ---------------------------------------------------------

HALVES_OF_THE_DAY = [
    contract("早上 9 点", "2026-10-07T09:00:00+08:00 minute"),
    contract("上午 10 点", "2026-10-07T10:00:00+08:00 minute"),
    contract("中午 12 点", "2026-10-07T12:00:00+08:00 minute"),
    contract("下午 3 点", "2026-10-07T15:00:00+08:00 minute"),
    contract("昨天晚上 9 点", "2026-10-06T21:00:00+08:00 minute"),
    contract("凌晨 2 点", "2026-10-07T02:00:00+08:00 minute"),
    contract("9am", "2026-10-07T09:00:00+08:00 minute"),
    contract("3 pm", "2026-10-07T15:00:00+08:00 minute"),
    contract("9 in the morning", "2026-10-07T09:00:00+08:00 minute"),
    contract("yesterday evening at 8", "2026-10-06T20:00:00+08:00 minute"),
    own("中午1点", "2026-10-07T13:00:00+08:00 minute"),
    own("昨天傍晚6点", "2026-10-06T18:00:00+08:00 minute"),
    own("早8点", "2026-10-07T08:00:00+08:00 minute"),
    own("昨晚8点", "2026-10-06T20:00:00+08:00 minute"),
    own("今早7点半", "2026-10-07T07:30:00+08:00 minute"),
    own("下午15点", "2026-10-07T15:00:00+08:00 minute"),
    own("下午 1:30", "2026-10-07T13:30:00+08:00 minute"),
    own("3 in the afternoon", "2026-10-07T15:00:00+08:00 minute"),
    own("last night at 11pm", "2026-10-06T23:00:00+08:00 minute"),
    own("11 at night yesterday", "2026-10-06T23:00:00+08:00 minute"),
    own("this morning at 9:15", "2026-10-07T09:15:00+08:00 minute"),
    own("晚8点", "IN_THE_FUTURE"),
    own("tonight at 9", "IN_THE_FUTURE"),
    own("下午 12 点", "AMBIGUOUS"),
    own("上午 12 点", "AMBIGUOUS"),
    own("晚上 1 点", "AMBIGUOUS"),
    own("早上 9pm", "AMBIGUOUS"),
    own("昨天晚上", "2026-10-06 day"),
    own("last night", "2026-10-06 day"),
    own("半夜两点", "AMBIGUOUS"),
]


@pytest.mark.parametrize(("text", "expected"), HALVES_OF_THE_DAY)
def test_halves_of_the_day(text: str, expected: str) -> None:
    """说了上午下午等的钟点，放进那一段：「下午 3 点」读成 15:00，「昨天晚上 9 点」读成昨天 21:00。
    说不通的（「下午 12 点」「晚上 1 点」）返回「有歧义」。
    比现在晚的（「晚8点」）返回「在将来」。
    """
    assert outcome(text) == expected


# 只说了一天里的一段、没说钟点：读出那一天，并带一条提醒。
DAYS_WITH_A_HALF = [
    own("昨天晚上", "2026-10-06 day"),
    own("昨晚", "2026-10-06 day"),
    own("前天晚上", "2026-10-05 day"),
    own("昨天凌晨", "2026-10-06 day"),
    own("上周五晚上", "2026-10-02 day"),
    own("周日下午", "2026-10-04 day"),
    own("10 月 2 号上午", "2026-10-02 day"),
    own("十月二日傍晚", "2026-10-02 day"),
    own("last night", "2026-10-06 day"),
    own("yesterday morning", "2026-10-06 day"),
    own("yesterday evening", "2026-10-06 day"),
    own("Friday night", "2026-10-02 day"),
    own("on Sunday afternoon", "2026-10-04 day"),
    own("Oct 2 evening", "2026-10-02 day"),
    own("this morning", "2026-10-07 day"),
    own("今天下午", "2026-10-07 day"),
]


@pytest.mark.parametrize(("text", "expected"), DAYS_WITH_A_HALF)
def test_a_day_with_a_half_of_it_and_no_clock_time_gives_the_day_with_a_caution(
    text: str, expected: str
) -> None:
    """只说了某天的一段、没说钟点（「昨天晚上」「周日下午」「Friday night」），读成那一天，
    只精确到天。
    并带提醒：只说了半天，所以只留下日子。
    """
    assert outcome(text) == expected
    assert cautions(text) == (TimeCaution.ONLY_A_HALF_OF_DAY,)


LATE_EVENING = datetime(2026, 10, 7, 22, 0, tzinfo=ZoneInfo(SHANGHAI))
JUST_AFTER_MIDNIGHT = datetime(2026, 10, 8, 0, 30, tzinfo=ZoneInfo(SHANGHAI))


@pytest.mark.parametrize(
    "text", ["今天晚上", "今晚", "tonight", "this evening", "晚上", "in the evening", "evening"]
)
def test_this_evening_is_today_once_it_has_begun_and_in_the_future_before(text: str) -> None:
    """「今晚」「tonight」「晚上」这类说法：现在是 22:00 时读成今天（只到天，带提醒）；
    现在是 15:30 时晚上还没开始，返回「在将来」。
    刚过午夜（0:30）时也返回「在将来」。
    """
    assert outcome(text, LATE_EVENING) == "2026-10-07 day"
    assert cautions(text, LATE_EVENING) == (TimeCaution.ONLY_A_HALF_OF_DAY,)
    assert outcome(text, NOW) == "IN_THE_FUTURE"
    # 刚过午夜，新的一天的晚上还没到，不会挪回前一天的晚上。
    assert outcome(text, JUST_AFTER_MIDNIGHT) == "IN_THE_FUTURE"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("下午", "2026-10-07 day"),
        ("in the afternoon", "2026-10-07 day"),
        ("凌晨", "2026-10-07 day"),
        ("morning", "2026-10-07 day"),
        ("傍晚", "IN_THE_FUTURE"),
    ],
)
def test_a_half_of_the_day_alone_is_a_half_of_today(text: str, expected: str) -> None:
    """只说一天里的一段时，读成今天的那一段。现在是 15:30，「下午」「凌晨」「morning」读成今天；
    「傍晚」还没到，返回「在将来」。
    """
    assert outcome(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "昨天半夜",
        "昨天深夜",
        "午夜",
        "昨天晚上 12 点",
        "last night at midnight",
        "上周五晚上12点",
        "this morning in the evening",
        "昨晚上午",
    ],
)
def test_midnight_and_contradicting_halves_stay_ambiguous(text: str) -> None:
    """「半夜」「深夜」「午夜」「晚上 12 点」说不准是哪一天的午夜，返回「有歧义」。
    自相矛盾的（「this morning in the evening」「昨晚上午」）也返回「有歧义」。
    """
    assert outcome(text) == "AMBIGUOUS"


# --- 日子和钟点连着说 -------------------------------------------------------

COMBINATIONS = [
    contract("昨天晚上 9 点 40", "2026-10-06T21:40:00+08:00 minute"),
    contract("上周五下午三点", "2026-10-02T15:00:00+08:00 minute"),
    contract("yesterday at 9:40pm", "2026-10-06T21:40:00+08:00 minute"),
    own("前天上午10点", "2026-10-05T10:00:00+08:00 minute"),
    own("10月2号晚上9点半", "2026-10-02T21:30:00+08:00 minute"),
    own("2026年10月2日15:05:30", "2026-10-02T15:05:30+08:00 second"),
    own("2026年10月2日下午3点15分30秒", "2026-10-02T15:15:30+08:00 second"),
    own("3pm on Friday", "2026-10-02T15:00:00+08:00 minute"),
    own("9:40pm yesterday", "2026-10-06T21:40:00+08:00 minute"),
    own("on Oct 2 at 3pm", "2026-10-02T15:00:00+08:00 minute"),
    own("Oct 2, 3pm", "2026-10-02T15:00:00+08:00 minute"),
    own("yesterday, 9:40pm", "2026-10-06T21:40:00+08:00 minute"),
    own("昨天，晚上9点", "2026-10-06T21:00:00+08:00 minute"),
    own("last Friday at 3pm", "2026-10-02T15:00:00+08:00 minute"),
    own("星期一早上8点", "2026-10-05T08:00:00+08:00 minute"),
    own("the day before yesterday at noon", "2026-10-05T12:00:00+08:00 minute"),
    own("noon yesterday", "2026-10-06T12:00:00+08:00 minute"),
    own("Friday afternoon", "2026-10-02 day"),
]


@pytest.mark.parametrize(("text", "expected"), COMBINATIONS)
def test_combinations(text: str, expected: str) -> None:
    """把日子和钟点连着说（「昨天晚上 9 点 40」「上周五下午三点」「3pm on Friday」），
    读成那一天那个钟点，精确到分钟；带秒的到秒。
    只说了「Friday afternoon」这类一天里的一段的，只留日子。
    """
    assert outcome(text) == expected


# --- 精度 -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "precision"),
    [
        ("昨天", TimePrecision.DAY),
        ("Oct 2", TimePrecision.DAY),
        ("昨天晚上9点", TimePrecision.MINUTE),
        ("9:40pm yesterday", TimePrecision.MINUTE),
        ("刚才", TimePrecision.MINUTE),
        ("3 hours ago", TimePrecision.MINUTE),
        ("15:05:30", TimePrecision.SECOND),
        ("15:05:00", TimePrecision.SECOND),
        ("昨天下午3点15分30秒", TimePrecision.SECOND),
    ],
)
def test_precision_follows_what_was_said(text: str, precision: TimePrecision) -> None:
    """精度跟着说的话走：只说日子的是天，说了钟点或「刚才」「3 hours ago」的是分钟，
    说了秒的是秒。
    「15:05:00」写了秒，所以也是秒。
    """
    reading = read_time(text, NOW, SHANGHAI)

    assert isinstance(reading, TimeRecognised)
    assert reading.time.precision is precision


def test_now_and_spans_back_are_cut_to_the_minute_never_rounded() -> None:
    """现在是 15:30:59.999999 时，「刚才」读成 15:30，「1 分钟前」读成 15:29：秒以下砍掉，
    不四舍五入。"""
    late_in_the_minute = datetime(2026, 10, 7, 15, 30, 59, 999999, tzinfo=ZoneInfo(SHANGHAI))

    assert outcome("刚才", late_in_the_minute) == "2026-10-07T15:30:00+08:00 minute"
    assert outcome("1 分钟前", late_in_the_minute) == "2026-10-07T15:29:00+08:00 minute"


# --- 三种已经定下的读法：没说上午下午、午夜、斜线日期 -----------------------


@pytest.mark.parametrize("text", ["9 点 40", "9:40", "九点四十", "十二点", "零点", "at 3", "12:30"])
def test_a_clock_time_of_twelve_or_less_without_a_half_is_read_with_a_caution(text: str) -> None:
    """十二点或更小、又没说上午下午的钟点（「9:40」「十二点」「零点」「at 3」），
    读出来带「没说上午下午」的提醒。"""
    assert cautions(text) == (TimeCaution.NO_HALF_OF_DAY,)


@pytest.mark.parametrize(
    "text", ["13:05", "15:05:30", "下午3点", "9am", "3 in the afternoon", "noon"]
)
def test_a_clock_time_past_twelve_or_with_a_half_needs_no_caution(text: str) -> None:
    """已经大于十二点的钟点（「13:05」「15:05:30」），不带提醒。
    说了上午下午的（「下午3点」「9am」「noon」）也不带提醒。
    """
    assert cautions(text) == ()


@pytest.mark.parametrize(
    "text",
    [
        "晚上 12 点",
        "midnight",
        "12 midnight",
        "12am",
        "12:30am",
        "24:00",
        "24点",
        "凌晨12点",
        "子夜",
    ],
)
def test_midnight_is_ambiguous_about_its_day(text: str) -> None:
    """午夜的各种说法（「晚上 12 点」「midnight」「12am」「24:00」「子夜」）
    说不准是哪一天的 0 点，
    返回「有歧义」。"""
    assert outcome(text) == "AMBIGUOUS"


@pytest.mark.parametrize(
    "text", ["10/2", "2/10", "10/2/2026", "2/10/26", "10.2", "10-02", "10/2 晚上9点", "10/2 3pm"]
)
def test_a_date_without_the_year_in_front_written_with_marks_is_ambiguous(text: str) -> None:
    """年不在最前面、用斜线、点或短横隔开的日期（「10/2」「2/10/26」「10-02」），
    说不准月和日谁在前，返回「有歧义」。
    后面带钟点的（「10/2 3pm」）也一样。
    """
    assert outcome(text) == "AMBIGUOUS"


@pytest.mark.parametrize("text", ["九点五", "9点5", "9点0"])
def test_a_single_digit_minute_without_fen_is_ambiguous(text: str) -> None:
    """分钟只有一位又没说「分」（「九点五」「9点5」「9点0」），说不准是 05 分还是 50 分，
    返回「有歧义」。"""
    assert outcome(text) == "AMBIGUOUS"


# --- 跨月、跨年和闰日 -------------------------------------------------------

TURNS_OF_THE_CALENDAR = [
    # 各列依次是：今天、昨天、前天、上周五、3 天前。
    (date(2026, 10, 1), "2026-09-30", "2026-09-29", "2026-09-25", "2026-09-28"),
    (date(2027, 1, 1), "2026-12-31", "2026-12-30", "2026-12-25", "2026-12-29"),
    (date(2028, 3, 1), "2028-02-29", "2028-02-28", "2028-02-25", "2028-02-27"),
    (date(2028, 3, 2), "2028-03-01", "2028-02-29", "2028-02-25", "2028-02-28"),
    (date(2027, 3, 1), "2027-02-28", "2027-02-27", "2027-02-26", "2027-02-26"),
]


@pytest.mark.parametrize("zone", [BUDAPEST, SHANGHAI])
@pytest.mark.parametrize("row", TURNS_OF_THE_CALENDAR, ids=lambda row: row[0].isoformat())
def test_counting_back_across_a_month_a_year_and_a_leap_day(
    row: tuple[date | str, ...], zone: str
) -> None:
    """从跨月、跨年、闰日前后的日子往回数：「昨天」「前天」「上周五」「3 天前」都按日历数对。
    例如 2027-01-01 的昨天是 2026-12-31，2028-03-01 的昨天是 2028-02-29；两个时区都测。
    """
    today, yesterday, day_before, friday_of_last_week, three_days_ago = row
    assert isinstance(today, date)
    now = local(zone, today.year, today.month, today.day, 10, 0)

    assert outcome("昨天", now, zone) == f"{yesterday} day"
    assert outcome("yesterday", now, zone) == f"{yesterday} day"
    assert outcome("前天", now, zone) == f"{day_before} day"
    assert outcome("上周五", now, zone) == f"{friday_of_last_week} day"
    assert outcome("3 天前", now, zone) == f"{three_days_ago} day"
    assert outcome("3 days ago", now, zone) == f"{three_days_ago} day"


def test_a_leap_day_without_a_year_is_this_year_s_once_come_and_ambiguous_before() -> None:
    """现在是 2028-03-01 时，「2月29号」读成 2028-02-29。
    现在是 2028-02-28 时，今年的 2 月 29 日还没到，返回「有歧义」。
    """
    now = local(SHANGHAI, 2028, 3, 1, 10, 0)

    assert outcome("2月29号", now) == "2028-02-29 day"
    assert outcome("Feb 29", local(SHANGHAI, 2028, 2, 28, 10, 0)) == "AMBIGUOUS"


# --- 夏令时：拨钟的那几天 ---------------------------------------------------


def clock_changes(zone: str, year: int) -> list[tuple[datetime, timedelta, timedelta]]:
    """这个函数从时区数据里，找出 `year` 年中 `zone` 每一次偏移变化的时刻。

    每次都带上变化前和变化后的偏移。哪几天拨钟，不在测试里手写。
    """
    info = ZoneInfo(zone)
    instant = datetime(year, 1, 1, tzinfo=timezone.utc)
    before = instant.astimezone(info).utcoffset()
    changes: list[tuple[datetime, timedelta, timedelta]] = []
    while instant.year == year:
        instant += timedelta(minutes=15)
        after = instant.astimezone(info).utcoffset()
        if after != before:
            assert before is not None and after is not None
            changes.append((instant, before, after))
            before = after
    return changes


def wall_reading(instant: datetime, offset: timedelta) -> datetime:
    """这个函数返回：偏移是 `offset` 的钟，在 `instant` 那一刻显示的钟点，不带时区。"""
    return instant.astimezone(timezone(offset)).replace(tzinfo=None)


YEARS = [2025, 2026, 2027, 2030]


@pytest.mark.parametrize("year", YEARS)
def test_the_zone_with_summer_time_changes_its_clocks_twice_a_year(year: int) -> None:
    """布达佩斯每年拨两次钟，先拨快、后拨慢，上海一次也不拨。
    测 2025、2026、2027、2030 这四年。
    """
    changes = clock_changes(BUDAPEST, year)

    assert [after > before for _, before, after in changes] == [True, False]
    assert clock_changes(SHANGHAI, year) == []


@pytest.mark.parametrize("year", YEARS)
def test_a_clock_time_the_clocks_skipped_does_not_exist(year: int) -> None:
    """拨快时被跳过的钟点（空档正中间的那一分钟）不存在，返回「不存在」。
    空档前的最后一分钟和空档后的第一分钟存在，偏移分别是 +01:00 和 +02:00。四个年份都测。
    """
    instant, before, after = clock_changes(BUDAPEST, year)[0]
    skipped = wall_reading(instant, before) + (after - before) / 2
    now = local(BUDAPEST, skipped.year, skipped.month, skipped.day, 12, 0)
    clock = f"{skipped.hour}:{skipped.minute:02d}"

    assert outcome(clock, now, BUDAPEST) == "DOES_NOT_EXIST"
    assert outcome(f"{skipped.date().isoformat()} {clock}", now, BUDAPEST) == "DOES_NOT_EXIST"
    assert outcome(f"今天凌晨{skipped.hour}点{skipped.minute}分", now, BUDAPEST) == "DOES_NOT_EXIST"
    # 空档前的最后一分钟，和空档后的第一分钟，都是存在的。
    first_after = wall_reading(instant, after)
    last_before = wall_reading(instant, before) - timedelta(minutes=1)
    for wall in (last_before, first_after):
        expected = f"{wall.isoformat()}{'+01:00' if wall < skipped else '+02:00'} minute"
        assert outcome(f"{wall.hour}:{wall.minute:02d}", now, BUDAPEST) == expected


@pytest.mark.parametrize("year", YEARS)
def test_a_clock_time_shown_twice_gives_both_moments_the_earlier_first(year: int) -> None:
    """拨慢时出现两次的钟点，给两个候选，早的在前：先是 +02:00，后是 +01:00，相差 1 小时。
    并带「没说上午下午」的提醒。四个年份都测。
    """
    instant, before, after = clock_changes(BUDAPEST, year)[1]
    repeated = wall_reading(instant, after) + (before - after) / 2
    now = local(BUDAPEST, repeated.year, repeated.month, repeated.day, 12, 0)

    reading = read_time(f"{repeated.hour}:{repeated.minute:02d}", now, BUDAPEST)

    assert isinstance(reading, TwoCandidates)
    assert reading.earlier.value.utcoffset() == before
    assert reading.later.value.utcoffset() == after
    for candidate in (reading.earlier, reading.later):
        assert isinstance(candidate.value, datetime)
        assert candidate.value.replace(tzinfo=None) == repeated
    assert reading.later.value - reading.earlier.value == before - after
    assert reading.cautions == (TimeCaution.NO_HALF_OF_DAY,)


@pytest.mark.parametrize("year", YEARS)
def test_when_the_second_showing_is_still_to_come_the_first_is_the_only_one(year: int) -> None:
    """现在是第二次出现的那一小时里，这个钟点的第二次还没到。
    只读第一次的（+02:00），并带「另一次还没到」的提醒。
    现在是第一次出现的那一小时里，这个钟点是将来，返回「在将来」。
    """
    instant, before, after = clock_changes(BUDAPEST, year)[1]
    start = wall_reading(instant, after)
    # 现在是这一小时第二次出现后的第 10 分钟。
    now = (instant + timedelta(minutes=10)).astimezone(ZoneInfo(BUDAPEST))
    said = start + timedelta(minutes=40)

    reading = read_time(f"{said.hour}:{said.minute:02d}", now, BUDAPEST)

    assert isinstance(reading, TimeRecognised)
    assert reading.time.value.utcoffset() == before
    assert TimeCaution.OTHER_PASS_TO_COME in reading.cautions
    # 现在在第一次出现的那一小时里，这一小时后面的钟点就是将来。
    first_showing = (instant - timedelta(minutes=50)).astimezone(ZoneInfo(BUDAPEST))
    assert outcome(f"{said.hour}:{said.minute:02d}", first_showing, BUDAPEST) == "IN_THE_FUTURE"


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize("change", [0, 1], ids=["clocks forward", "clocks back"])
def test_hours_back_across_a_change_count_real_time(year: int, change: int) -> None:
    """「3 小时前」跨过拨钟，数的是真实的 3 小时，墙上钟点的差不是 3 小时。
    拨快、拨慢各测一次；「3 hours ago」读出同一个结果。
    """
    instant, _, _ = clock_changes(BUDAPEST, year)[change]
    now = (instant + timedelta(hours=1, minutes=20)).astimezone(ZoneInfo(BUDAPEST))
    expected = (instant - timedelta(hours=1, minutes=40)).astimezone(ZoneInfo(BUDAPEST))

    reading = read_time("3 小时前", now, BUDAPEST)

    assert isinstance(reading, TimeRecognised)
    assert reading.time.value == expected
    assert reading.time.value.utcoffset() == expected.utcoffset()
    assert read_time("3 hours ago", now, BUDAPEST) == reading
    # 墙上钟点的差不是 3 小时，这正是要测的。
    wall_gap = now.replace(tzinfo=None) - expected.replace(tzinfo=None)
    assert wall_gap != timedelta(hours=3)


@pytest.mark.parametrize("year", YEARS)
def test_the_zone_without_summer_time_has_one_moment_for_every_clock_time(year: int) -> None:
    """上海没有夏令时，每个钟点只有一个时刻。
    拿布达佩斯拨钟那几天的日期，在上海读「0:30」到「11:30」，都读成 +08:00 的那个钟点。
    """
    for instant, _, _ in clock_changes(BUDAPEST, year):
        day = instant.date()
        now = local(SHANGHAI, day.year, day.month, day.day, 12, 0)
        for hour in range(12):
            assert outcome(f"{hour}:30", now, SHANGHAI) == (
                f"{day.isoformat()}T{hour:02d}:30:00+08:00 minute"
            )


# --- 将来 -------------------------------------------------------------------

MORNING = datetime(2026, 10, 7, 10, 0, tzinfo=ZoneInfo(SHANGHAI))
FRIDAY_MORNING = datetime(2026, 10, 9, 10, 0, tzinfo=ZoneInfo(SHANGHAI))


@pytest.mark.parametrize(
    ("text", "now"),
    [
        ("今天晚上 9 点", MORNING),
        ("tonight at 9", MORNING),
        ("晚上 9 点", MORNING),
        ("9pm", MORNING),
        ("10月7号晚上9点", MORNING),
        ("2026年10月7日21:00", MORNING),
        ("Oct 7 at 9pm", MORNING),
        ("今天下午", MORNING),
        ("中午", MORNING),
        ("周五下午三点", FRIDAY_MORNING),
        ("Friday at 3pm", FRIDAY_MORNING),
        ("星期五 15:00", FRIDAY_MORNING),
    ],
)
def test_a_time_later_than_now_is_in_the_future_and_never_moved_back(
    text: str, now: datetime
) -> None:
    """比现在晚的时间返回「在将来」，不会挪到前一天或上一周去。
    例如「今天晚上 9 点」「9pm」「中午」「周五下午三点」。
    现在是 10 月 7 日上午 10:00，或 10 月 9 日（星期五）上午 10:00。
    """
    assert outcome(text, now) == "IN_THE_FUTURE"


def test_today_s_date_alone_is_not_in_the_future_however_late_it_is() -> None:
    """只说日期「10月7号」「today」，现在是上午 10:00 也读成今天，不算将来。"""
    assert outcome("10月7号", MORNING) == "2026-10-07 day"
    assert outcome("today", MORNING) == "2026-10-07 day"


@pytest.mark.parametrize("zone", [BUDAPEST, SHANGHAI])
def test_the_grace_allows_a_little_and_no_more(zone: str) -> None:
    """现在是 10:00:00。默认允许比现在晚 1 分钟：「10:00:30」「10:01」可以读，「10:01:01」
    返回「在将来」。
    允许的时间改成 0，「10:00:30」就是将来；改成 5 分钟，「10:05」可以读。两个时区都测。
    """
    now = local(zone, 2026, 10, 7, 10, 0, 0)

    assert outcome("10:00:30", now, zone).endswith("second")
    assert outcome("10:01", now, zone).endswith("minute")
    assert outcome("10:01:01", now, zone) == "IN_THE_FUTURE"
    assert described(read_time("10:00:30", now, zone, grace=timedelta(0))) == "IN_THE_FUTURE"
    assert described(read_time("10:05", now, zone, grace=timedelta(minutes=5))).endswith("minute")


def test_a_date_after_today_is_in_the_future_even_within_the_grace() -> None:
    """现在是 23:59:50，「明天 0:00」只差 10 秒，也返回「在将来」，因为说的是明天的日期。"""
    almost_midnight = datetime(2026, 10, 7, 23, 59, 50, tzinfo=ZoneInfo(SHANGHAI))

    assert outcome("明天 0:00", almost_midnight) == "IN_THE_FUTURE"


# --- 现在的时刻和时区 -------------------------------------------------------


@pytest.mark.parametrize(
    "now",
    [
        NOW,
        NOW.astimezone(timezone.utc),
        NOW.astimezone(ZoneInfo(BUDAPEST)),
        NOW.astimezone(timezone(timedelta(hours=-5))),
    ],
    ids=["in the zone", "in UTC", "in another zone", "at a fixed offset"],
)
def test_a_current_moment_in_another_zone_is_moved_to_the_zone_handed_in(now: datetime) -> None:
    """传进去的「现在」写在别的时区（UTC、布达佩斯、-05:00）也一样：先换成传进去的上海时区再读。
    「刚才」读成 15:30，「昨天晚上9点」读成昨天 21:00，偏移都是 +08:00。
    """
    assert outcome("刚才", now) == "2026-10-07T15:30:00+08:00 minute"
    assert outcome("昨天晚上9点", now) == "2026-10-06T21:00:00+08:00 minute"


def test_today_is_the_date_in_the_zone_handed_in() -> None:
    """同一个「现在」，上海是 10 月 7 日、布达佩斯还是 10 月 6 日：「今天」按传进去的时区算。"""
    # 上海的 01:00，在布达佩斯还是前一天晚上。
    now = datetime(2026, 10, 7, 1, 0, tzinfo=ZoneInfo(SHANGHAI))

    assert outcome("今天", now, SHANGHAI) == "2026-10-07 day"
    assert outcome("今天", now, BUDAPEST) == "2026-10-06 day"


def test_a_current_moment_without_an_offset_is_a_mistake_of_the_caller() -> None:
    """传进去的「现在」不带时区偏移，是调用方写错了，报 `ValueError`。"""
    with pytest.raises(ValueError, match="offset"):
        read_time("昨天", datetime(2026, 10, 7, 15, 30), SHANGHAI)


@pytest.mark.parametrize("zone", ["localtime", "Mars/Olympus_Mons", "", "../etc"])
def test_a_name_that_is_no_time_zone_is_a_mistake_of_the_caller(zone: str) -> None:
    """时区名字不对（`localtime`、`Mars/Olympus_Mons`、空字符串、`../etc`），是调用方写错了，
    报 `ValueError`。"""
    with pytest.raises(ValueError, match="time zone"):
        read_time("昨天", NOW, zone)


@pytest.mark.parametrize("zone", ["Factory", "posixrules"])
def test_zone_database_files_that_are_no_zone_are_a_mistake_of_the_caller(zone: str) -> None:
    """`Factory`、`posixrules` 是时区数据库里的文件，但不是时区，也报 `ValueError`，
    说它不是时区名字。"""
    with pytest.raises(ValueError, match=f"not a time zone name: '{zone}'"):
        read_time("昨天", NOW, zone)


def test_a_negative_grace_is_a_mistake_of_the_caller() -> None:
    """允许比现在晚的时间是负数，是调用方写错了，报 `ValueError`。"""
    with pytest.raises(ValueError, match="grace"):
        read_time("昨天", NOW, SHANGHAI, grace=timedelta(seconds=-1))


# --- 不是时间的文本 ---------------------------------------------------------

NO_TIME_AT_ALL = [
    "",
    "   ",
    "12345",
    "9",
    "买了比特币",
    "hello",
    "昨天 blah",
    "昨天晚上9点40买的",
    "yesterday at 9:40pm please",
    "yesterday yesterday",
    "9点9点",
    "现在 9点",
    "大概昨天",
    "上午10点左右",
    "around 3pm",
    "3 weeks ago",
    "两周前",
    "半天前",
    "上上个周五",
    "this Friday",
    "next Friday",
    "1.5 hours ago",
    "0 天前",
    "昨天\n9点",
    "​昨天",
    "昨天​",
    "\N{MATHEMATICAL BOLD SMALL Y}esterday",
    "la\N{LATIN SMALL LETTER LONG S}t friday",
    "\N{KELVIN SIGN}",
    "\N{ARABIC-INDIC DIGIT THREE} days ago",
    "\N{SUPERSCRIPT THREE} days ago",
    "\x00",
    "on yesterday",
    "pm",
    "at",
]


@pytest.mark.parametrize("text", NO_TIME_AT_ALL)
def test_a_text_that_is_no_known_time_phrase_is_refused_without_raising(text: str) -> None:
    """不是时间说法的文本，返回「不认得」，不抛错。
    例如空字符串、「hello」、说了两遍的「yesterday yesterday」、没教过的「两周前」。
    还有零宽字符和长得像字母的别种字符。
    """
    reading = read_time(text, NOW, SHANGHAI)

    assert reading == TimeRefused(Refusal.UNKNOWN_WORDING)


@pytest.mark.parametrize(
    "text",
    ["x" * 100_000, "昨天" * 50_000, "9" * 100_000, "1:" * 50_000, " " * 100_000 + "昨天"],
    ids=["letters", "day words", "digits", "colons", "gaps"],
)
def test_a_very_long_text_is_refused_at_once(text: str) -> None:
    """很长的文本（约 10 万个字符）马上返回「不认得」，用时不到 1 秒。
    五种各测一次：全是字母、重复的日子词、全是数字、重复的冒号、前面一大片空格。
    """
    started = stopwatch.perf_counter()

    reading = read_time(text, NOW, SHANGHAI)

    assert reading == TimeRefused(Refusal.UNKNOWN_WORDING)
    assert stopwatch.perf_counter() - started < 1


def test_a_text_of_every_short_length_from_known_parts_never_raises() -> None:
    """把 13 个小片段（「昨天」「晚上」「9」「点」等）任选三个连起来，共 2197 种，每种都试一遍。
    结果总是读出、两个候选、拒绝三种之一，从不抛错。
    """
    pieces = ["昨天", "晚上", "9", "点", "40", "pm", " ", "at", "10/2", ":", "号", "周五", "last"]
    texts = [a + b + c for a in pieces for b in pieces for c in pieces]

    for text in texts:
        assert isinstance(
            read_time(text, NOW, SHANGHAI), TimeRecognised | TwoCandidates | TimeRefused
        )


def test_a_time_whose_offset_has_seconds_cannot_be_written_and_is_not_read() -> None:
    """1890 年的上海偏移带秒，写不成账本认的格式。
    所以带钟点的说法（「1890年1月1日上午9点」）返回「不认得」，只说日子的读成 1890-01-01。
    """
    # 1901 年以前，上海用当地平太阳时，比 UTC 快 8 小时多几秒。
    assert outcome("1890年1月1日上午9点") == "UNKNOWN_WORDING"
    assert outcome("1890年1月1日") == "1890-01-01 day"


# --- 把时间写成账本认的样子 -------------------------------------------------

# 账本写时间只有两种写法：一个日期，或者带秒和偏移的一个时刻。
LEDGER_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
LEDGER_MOMENT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}"
)


def follows_the_ledger_s_rules(written: str, occurred: OccurredTime) -> bool:
    """这个函数回答：`written` 是不是账本认的写法，带的偏移是不是那一刻该时区的偏移。"""
    if occurred.precision is TimePrecision.DAY:
        return LEDGER_DATE.fullmatch(written) is not None
    if LEDGER_MOMENT.fullmatch(written) is None:
        return False
    moment = datetime.fromisoformat(written)
    return moment.utcoffset() == moment.astimezone(ZoneInfo(occurred.time_zone)).utcoffset()


@pytest.mark.parametrize(
    ("text", "now", "zone"),
    [
        ("昨天", NOW, SHANGHAI),
        ("刚才", NOW, SHANGHAI),
        ("15:05:30", NOW, SHANGHAI),
        ("昨天晚上9点40", NOW_IN_BUDAPEST, BUDAPEST),
        ("2026年1月15日下午3点", NOW_IN_BUDAPEST, BUDAPEST),
        ("2026-03-29 1:30", NOW_IN_BUDAPEST, BUDAPEST),
        ("2026-03-29 3:30", NOW_IN_BUDAPEST, BUDAPEST),
        ("Oct 2", NOW_IN_BUDAPEST, BUDAPEST),
        ("3 hours ago", NOW_IN_BUDAPEST, BUDAPEST),
        ("07:00:59", NOW, "UTC"),
    ],
)
def test_every_time_read_is_written_the_way_the_ledger_takes_it(
    text: str, now: datetime, zone: str
) -> None:
    """表里的说法读出的时间，写出来都是账本认的写法。
    天精度写成日期，其余写成带秒和偏移的时刻。
        偏移必须是那一刻该时区的偏移。
    """
    reading = read_time(text, now, zone)
    assert isinstance(reading, TimeRecognised)

    assert follows_the_ledger_s_rules(write_time(reading.time), reading.time)


@pytest.mark.parametrize(
    ("occurred", "written"),
    [
        (OccurredTime(date(2026, 10, 3), TimePrecision.DAY, BUDAPEST), "2026-10-03"),
        (
            OccurredTime(local(BUDAPEST, 2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST),
            "2026-10-04T09:40:00+02:00",
        ),
        (
            OccurredTime(local(BUDAPEST, 2026, 1, 4, 9, 40, 5), TimePrecision.SECOND, BUDAPEST),
            "2026-01-04T09:40:05+01:00",
        ),
        (
            OccurredTime(local(SHANGHAI, 2026, 10, 4, 21, 0), TimePrecision.MINUTE, SHANGHAI),
            "2026-10-04T21:00:00+08:00",
        ),
        (
            OccurredTime(local("UTC", 2026, 10, 4, 0, 0), TimePrecision.MINUTE, "UTC"),
            "2026-10-04T00:00:00+00:00",
        ),
        (
            OccurredTime(
                local(BUDAPEST, 2026, 10, 25, 2, 30, fold=1), TimePrecision.MINUTE, BUDAPEST
            ),
            "2026-10-25T02:30:00+01:00",
        ),
        (
            OccurredTime(
                local("America/St_Johns", 2026, 1, 4, 9, 40),
                TimePrecision.MINUTE,
                "America/St_Johns",
            ),
            "2026-01-04T09:40:00-03:30",
        ),
    ],
)
def test_a_time_is_written_as_a_date_or_with_seconds_and_offset(
    occurred: OccurredTime, written: str
) -> None:
    """天精度写成日期；分钟和秒精度写成带秒和偏移的时刻，如 +01:00、+02:00（布达佩斯冬夏）、
    +08:00（上海）、-03:30（圣约翰斯）。
    拨慢后第二次出现的 02:30 写成 +01:00。
    """
    assert write_time(occurred) == written
    assert follows_the_ledger_s_rules(written, occurred)


def test_a_moment_whose_offset_has_seconds_cannot_be_written() -> None:
    """偏移带秒（1890 年的上海）的时刻写不成账本的格式，报 `ValueError`，说偏移必须是整数分钟。"""
    occurred = OccurredTime(local(SHANGHAI, 1890, 1, 1, 9, 0), TimePrecision.MINUTE, SHANGHAI)

    with pytest.raises(ValueError, match="whole number of minutes"):
        write_time(occurred)
