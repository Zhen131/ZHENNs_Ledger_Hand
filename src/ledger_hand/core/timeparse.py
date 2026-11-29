"""这个文件管两件事：把一句时间的说法读成确定的时间。再把确定的时间写成账本认的样子。

read_time 读一小段话（「昨天晚上 9 点 40」「last Friday 3pm」），
连同现在的时刻和时区名，返回三种结果之一。
TimeRecognised 是读出了一个时间。TwoCandidates 是拨钟让那个钟点出现了两次。
TimeRefused 是没读成，原因是一个 Refusal。

这个文件不管那句话的字面怎么读，那是 time_wording 的事。
现在的时刻和时区永远由调用方传进来，这个文件不读时钟，也不读机器的时区。

一条不显然的决定：它从不猜。
没写年的日期（「10月8号」）今年那天还没到，就返回「有歧义」。
因为用户可能指去年，也可能说错了，程序不替他挑。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ledger_hand.core.time_wording import (
    Clock,
    DayOfMonth,
    DaysBack,
    DaySpec,
    MonthDay,
    OnADay,
    Refusal,
    SpanBack,
    TimeCaution,
    Weekday,
    WeekReckoning,
    read_phrase,
)
from ledger_hand.core.trade import OccurredTime, TimePrecision
from ledger_hand.core.validation import DEFAULT_FUTURE_GRACE
from ledger_hand.core.zones import zone_named

__all__ = [
    "Refusal",
    "TimeCaution",
    "TimeReading",
    "TimeRecognised",
    "TimeRefused",
    "TwoCandidates",
    "read_time",
    "write_time",
]

# 没写年的日期最多往回找 9 年，含今年。
# 2 月 29 日最远可能在 8 年前，中间要跨过 2100 这种没有 2 月 29 日的年。
_YEARS_TO_LOOK_BACK = 9
_MONTHS_TO_LOOK_BACK = 12
_ONE_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class TimeRecognised:
    """这个类是读出来的一个确定时间，带上可能有的提醒（cautions）。

    精确到天的是一个日期，精确到分或秒的是带时区偏移的一个时刻。
    """

    time: OccurredTime
    cautions: tuple[TimeCaution, ...] = ()


@dataclass(frozen=True)
class TwoCandidates:
    """这个类是拨钟时那天钟上出现两次的钟点：两个时刻都给，早的在前。"""

    earlier: OccurredTime
    later: OccurredTime
    cautions: tuple[TimeCaution, ...] = ()


@dataclass(frozen=True)
class TimeRefused:
    """这个类是没读成时间的结果，原因在 reason 里。"""

    reason: Refusal


TimeReading = TimeRecognised | TwoCandidates | TimeRefused


@dataclass(frozen=True)
class _Setting:
    """这个类是每一步都要用的条件：账本时区里的现在、时区、允许比现在晚多少。"""

    local_now: datetime
    zone: ZoneInfo
    zone_name: str
    grace: timedelta

    @property
    def current_day(self) -> date:
        return self.local_now.date()


def read_time(
    text: str, now: datetime, zone: str, grace: timedelta = DEFAULT_FUTURE_GRACE
) -> TimeReading:
    """这个函数把 text 读成确定的时间，站在 now 这个时刻、zone 这个时区来看。

    grace 是比 now 晚多少还不算将来，给走得不准的钟留余地。
    换了时区的 now 先换到 zone 里，「今天」是它在 zone 里的日期。

    举例：now 是 2026-10-04 12:00（布达佩斯，+02:00）。
    「昨天晚上 9 点 40」→ 答 2026-10-03 21:40，精确到分。
    「3 小时前」→ 答 2026-10-04 09:00。「周五」→ 答 2026-10-02，只精确到天。
    「10月8号」→ 返回 TimeRefused，有歧义，因为今年的 10 月 8 日还没到。

    什么时候出错：读不懂的话不抛错，返回 TimeRefused。
    now 没有时区偏移、grace 小于 0、zone 不是时区名字，是调用方写错了，抛 ValueError。
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    if grace < timedelta(0):
        raise ValueError("the grace cannot be negative")
    zone_info = zone_named(zone)
    phrase = read_phrase(text)
    if isinstance(phrase, Refusal):
        return TimeRefused(phrase)
    try:
        setting = _Setting(now.astimezone(zone_info), zone_info, zone, grace)
        if isinstance(phrase, OnADay):
            return _on_a_day(phrase, setting)
        span = phrase.span if isinstance(phrase, SpanBack) else timedelta(0)
        return _moment_back(span, setting)
    except OverflowError:
        # 往前或往后数，超出了 Python 能存的最早或最晚日期。
        return TimeRefused(Refusal.UNKNOWN_WORDING)


def day_named(text: str, now: datetime, zone: str) -> date | None:
    """这个函数返回 text 说的是哪一天，站在 now、zone 来看，是将来的日子也照给。

    这样一个因为在将来而被拒绝的时间，也能说出它是哪一天。

    举例：now 是 2026-11-24 23:55（布达佩斯），「明天上午10点」→ 答 2026-11-25。

    什么时候出错：这句话没说哪一天，或者超出日期范围，返回 None。
    now 没有时区偏移，抛 ValueError。
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    phrase = read_phrase(text)
    if not isinstance(phrase, OnADay):
        return None
    try:
        day = _date_of(phrase.day, now.astimezone(zone_named(zone)).date())
    except OverflowError:
        return None
    return None if isinstance(day, Refusal) else day


def write_time(occurred: OccurredTime) -> str:
    """这个函数把 occurred 写成账本认的样子：日期，或者带秒和时区偏移的时刻。

    举例：精确到天 → 答 2026-10-03。精确到分的 9 点 40 → 答 2026-10-04T09:40:00+02:00。

    什么时候出错：时区偏移不是整数分钟（1970 年前有的时区这样），
    账本的写法装不下，抛 ValueError。
    """
    value = occurred.value
    if not isinstance(value, datetime):
        return value.isoformat()
    offset = value.utcoffset()
    if offset is None or offset % _ONE_MINUTE:
        raise ValueError(f"the offset of {value!r} is not a whole number of minutes")
    return value.isoformat(timespec="seconds")


def _moment_back(span: timedelta, setting: _Setting) -> TimeReading:
    """这个函数返回现在往前 span 的那个时刻，按真实流逝的时间数，秒以下直接去掉。

    所以跨过拨钟那天也对。去掉秒是切掉，不是四舍五入。
    """
    instant = setting.local_now.astimezone(timezone.utc) - span
    moment = instant.replace(second=0, microsecond=0).astimezone(setting.zone)
    return _from_passes([moment], TimePrecision.MINUTE, (), setting)


def _on_a_day(phrase: OnADay, setting: _Setting) -> TimeReading:
    """这个函数读说了哪一天的话：先定日期，再把钟点放到那天上。

    日期在今天之后，不管带什么钟点都是将来。
    只说了半天（「昨天晚上」「今天下午」）就给那一天，带提醒。
    但那半天不能比现在晚开始，所以下午说「今天晚上」是将来，单说「晚上」也是。
    钟点放上去之后比现在晚，就是将来，绝不往前挪一天、一周或一年去凑。
    """
    day = _date_of(phrase.day, setting.current_day)
    if isinstance(day, Refusal):
        return TimeRefused(day)
    whole_day = OccurredTime(day, TimePrecision.DAY, setting.zone_name)
    if whole_day.is_in_the_future(setting.local_now, setting.grace):
        return TimeRefused(Refusal.IN_THE_FUTURE)
    if phrase.clock is None:
        if phrase.not_before is not None and _begins_later(day, phrase.not_before, setting):
            return TimeRefused(Refusal.IN_THE_FUTURE)
        return TimeRecognised(whole_day, phrase.cautions)
    return _at_clock(day, phrase.clock, phrase.cautions, setting)


def _begins_later(day: date, start: time, setting: _Setting) -> bool:
    """这个函数回答：day 那天的 start 钟点，是不是比现在加上 grace 还晚。"""
    begins = datetime.combine(day, start, tzinfo=setting.zone).astimezone(timezone.utc)
    return begins > setting.local_now.astimezone(timezone.utc) + setting.grace


def _at_clock(
    day: date, clock: Clock, cautions: tuple[TimeCaution, ...], setting: _Setting
) -> TimeReading:
    wall = datetime.combine(day, time(clock.hour, clock.minute, clock.second or 0))
    passes = _passes(wall, setting.zone)
    if not passes:
        return TimeRefused(Refusal.DOES_NOT_EXIST)
    precision = TimePrecision.MINUTE if clock.second is None else TimePrecision.SECOND
    return _from_passes(passes, precision, cautions, setting)


def _passes(wall: datetime, zone: ZoneInfo) -> list[datetime]:
    """这个函数返回 zone 的钟显示过 wall 这个钟点的所有时刻，按先后排。

    钟跳过了这个钟点就是零个，拨回去让它出现两次就是两个。
    每个读数都换成 UTC 再换回来比对，因为钟从没显示过的读数换回来不是它自己。
    """
    readings = [wall.replace(tzinfo=zone, fold=fold) for fold in (0, 1)]
    shown = [
        reading
        for reading in readings
        if reading.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == wall
    ]
    instants = sorted({reading.astimezone(timezone.utc): reading for reading in shown}.items())
    return [reading for _, reading in instants]


def _from_passes(
    passes: list[datetime],
    precision: TimePrecision,
    cautions: tuple[TimeCaution, ...],
    setting: _Setting,
) -> TimeReading:
    """这个函数给读出来的一个或两个时刻定结果：认下、给两个候选，或者拒绝。

    时区偏移不是整分钟的，写不进账本，不读。两个时刻都在将来就拒绝。
    两个里有一个还在将来，只可能指另一个，认下它并带上提醒。
    """
    if any(_offset_has_seconds(moment) for moment in passes):
        return TimeRefused(Refusal.UNKNOWN_WORDING)
    times = [OccurredTime(moment, precision, setting.zone_name) for moment in passes]
    past = [one for one in times if not one.is_in_the_future(setting.local_now, setting.grace)]
    if not past:
        return TimeRefused(Refusal.IN_THE_FUTURE)
    if len(past) == 2:
        return TwoCandidates(past[0], past[1], cautions)
    if len(times) == 2:
        return TimeRecognised(past[0], (*cautions, TimeCaution.OTHER_PASS_TO_COME))
    return TimeRecognised(past[0], cautions)


def _offset_has_seconds(moment: datetime) -> bool:
    offset = moment.utcoffset()
    return offset is None or bool(offset % _ONE_MINUTE)


# --- 一个「哪一天」的说法指的是哪个日期 ---------------------------------------


def _date_of(spec: DaySpec, today: date) -> date | Refusal:
    if isinstance(spec, DaysBack):
        return today - timedelta(days=spec.days)
    if isinstance(spec, Weekday):
        return _weekday_date(spec, today)
    if isinstance(spec, MonthDay):
        return _month_day_date(spec, today)
    return _day_of_month_date(spec, today)


def _weekday_date(spec: Weekday, today: date) -> date | Refusal:
    """这个函数把「周五」这类说法算成日期。一周从周一开始。

    前面什么都没有的「周五」「Friday」是最近的那个周五，今天也算。
    「上周五」是上一周的周五。
    "last Friday" 可能是今天之前最近的周五，也可能是上一周的周五。
    两个是同一天就给那天，不同就返回 Refusal.AMBIGUOUS。
    """
    monday = today - timedelta(days=today.weekday())
    in_week = {
        WeekReckoning.LAST_WEEK: -7,
        WeekReckoning.TWO_WEEKS_AGO: -14,
        WeekReckoning.THIS_WEEK: 0,
        WeekReckoning.NEXT_WEEK: 7,
    }
    if spec.reckoning in in_week:
        return monday + timedelta(days=in_week[spec.reckoning] + spec.weekday)
    if spec.reckoning is WeekReckoning.LATEST:
        return today - timedelta(days=(today.weekday() - spec.weekday) % 7)
    # "last Friday" 的两种读法：今天之前最近的周五，和上一周的周五。
    latest_before = today - timedelta(days=(today.weekday() - spec.weekday - 1) % 7 + 1)
    of_last_week = monday + timedelta(days=spec.weekday - 7)
    return latest_before if latest_before == of_last_week else Refusal.AMBIGUOUS


def _month_day_date(spec: MonthDay, today: date) -> date | Refusal:
    """这个函数把「10月8号」这类说法算成日期。

    说了年（或几年前）就用那一年。没说年，今年那天已经到了就是今年的。
    今年那天还没到，返回 Refusal.AMBIGUOUS，不替用户在去年和说错之间挑。
    只有今年根本没有那一天（2 月 29 日）才往前找，找不晚于今天的最近一个。
    """
    if spec.year is not None or spec.years_back is not None:
        year = spec.year if spec.year is not None else today.year - (spec.years_back or 0)
        return _valid_date(year, spec.month, spec.day) or Refusal.UNKNOWN_WORDING
    if _still_to_come(_valid_date(today.year, spec.month, spec.day), today):
        return Refusal.AMBIGUOUS
    for back in range(_YEARS_TO_LOOK_BACK):
        found = _valid_date(today.year - back, spec.month, spec.day)
        if found is not None and found <= today:
            return found
    # 哪一年都没有的日子，比如 2 月 30 日。
    return Refusal.UNKNOWN_WORDING


def _day_of_month_date(spec: DayOfMonth, today: date) -> date | Refusal:
    """这个函数把没说月份的「8号」算成日期，规矩和没说年的日期一样，只是按月数。

    本月那天已经到了就是本月的。还没到，返回 Refusal.AMBIGUOUS。
    本月没有那一天（「31号」）就往前找最近的一个。没说钟点的话，钟点算在今天。
    """
    if spec.months_back is not None:
        year, month = _month_back(today, spec.months_back)
        return _valid_date(year, month, spec.day) or Refusal.UNKNOWN_WORDING
    if _still_to_come(_valid_date(today.year, today.month, spec.day), today):
        return Refusal.AMBIGUOUS
    for back in range(_MONTHS_TO_LOOK_BACK):
        found = _valid_date(*_month_back(today, back), spec.day)
        if found is not None and found <= today:
            return found
    return Refusal.UNKNOWN_WORDING


def _still_to_come(day: date | None, today: date) -> bool:
    """这个函数回答：day 存在，而且在今天之后。

    没说年（或没说月）的日期，今年（本月）那天还没到。
    这时可能指前一个，也可能说错了，两种都不猜。
    """
    return day is not None and day > today


def _month_back(today: date, months: int) -> tuple[int, int]:
    """这个函数返回今天所在的月份往前数 months 个月的那个年和月。

    举例：今天是 2026-01-15，往前 2 个月 → 答 (2025, 11)。
    """
    index = today.year * 12 + today.month - 1 - months
    return index // 12, index % 12 + 1


def _valid_date(year: int, month: int, day: int) -> date | None:
    """这个函数返回 year 年 month 月 day 日这个日期，没有这一天就返回 None。"""
    try:
        return date(year, month, day)
    except ValueError:
        return None
