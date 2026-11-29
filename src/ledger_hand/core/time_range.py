"""这个文件管一件事：把用户说的一段时间（「10月」「last week」「最近7天」）读成两个精确的时刻。

read_period 读模型抄下来的那段话，连同现在的时刻和时区名，返回两种结果之一。
Period 是从 start（含）到 end（不含），都是时区里的午夜，另带第一天和最后一天。
PeriodRefused 是没读成：不认得、有歧义，或者整段都在今天之后。

它从不猜。读不懂的话不抛错，只返回 PeriodRefused。
现在的时刻和时区由调用方传进来，这个文件不读时钟，也不读机器的时区。
能读的说法分一天、一个月、一年、一周、往回数几天、从一段到另一段，中英文都行。
各类的细则写在各自的读取函数上。

这个文件不管带钟点的时间和「刚才」，那是 timeparse 的事。
2026-11-24 定：早于 EARLIEST_YEAR 的一段不读，当成数字读错了。
"""

from __future__ import annotations

import enum
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ledger_hand.core.time_wording import MAX_PHRASE_LENGTH
from ledger_hand.core.timeparse import TimeRecognised, TimeRefused, read_time
from ledger_hand.core.trade import TimePrecision
from ledger_hand.core.zones import zone_named


class PeriodRefusal(enum.Enum):
    """这个枚举是一段话没读成一段时间的三种原因：不认得、有歧义、整段都在将来。"""

    UNKNOWN_WORDING = "the wording is not one this program reads as a stretch of time"
    AMBIGUOUS = "the wording can mean more than one stretch of time"
    IN_THE_FUTURE = "the whole stretch of time lies in the future"


@dataclass(frozen=True)
class Period:
    """这个类是读出来的一段时间：从 start（含）到 end（不含），另带第一天和最后一天。"""

    start: datetime
    end: datetime
    first_day: date
    last_day: date


@dataclass(frozen=True)
class PeriodRefused:
    """这个类是没读成一段时间的结果，原因在 reason 里。"""

    reason: PeriodRefusal


PeriodReading = Period | PeriodRefused

# 这是一个人自己的账本，买卖都是近几年的。
# 早于 2000 年的一段，当成数字读错了，不当成时间。（2026-11-24 定。）
EARLIEST_YEAR = 2000

# 往回数的天数超过这个数，当成说错了，不读。
_MOST_DAYS_BACK = 3660

_UNKNOWN = PeriodRefusal.UNKNOWN_WORDING
_AMBIGUOUS = PeriodRefusal.AMBIGUOUS
_FUTURE = PeriodRefusal.IN_THE_FUTURE

type _Days = tuple[date, date] | PeriodRefusal


def read_period(text: str, now: datetime, zone: str) -> PeriodReading:
    """这个函数把 text 读成一段时间，站在 now 这个时刻、zone 这个时区来看。

    一天按日历数，拨钟那天从午夜到午夜是 23 或 25 小时。

    举例：now 是 2026-11-24（布达佩斯），「11月」→ 答 11 月 1 日到 11 月 30 日。
    end 是 12 月 1 日 0 点。今天还在这个月里，月底还没到也照给整个月。
    「最近7天」→ 答 11 月 18 日到 11 月 24 日，含今天。
    「12月」→ 返回 PeriodRefused，有歧义，因为今年的 12 月还没开始。

    什么时候出错：读不懂的话不抛错，返回 PeriodRefused。
    now 没有时区偏移，或者 zone 不是时区名字，抛 ValueError。
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the current moment must be a datetime that carries an offset")
    zone_info = zone_named(zone)
    if not isinstance(text, str) or len(text) > MAX_PHRASE_LENGTH:
        return PeriodRefused(_UNKNOWN)
    local_now = now.astimezone(zone_info)
    try:
        days = _days(_tidy(text), local_now, zone)
        if isinstance(days, PeriodRefusal):
            return PeriodRefused(days)
        first, last = days
        if first.year < EARLIEST_YEAR:
            return PeriodRefused(_UNKNOWN)
        return Period(
            start=_midnight(first, zone_info),
            end=_midnight(last + timedelta(days=1), zone_info),
            first_day=first,
            last_day=last,
        )
    except OverflowError:
        # 数到了 Python 能存的最早或最晚日期之外。
        return PeriodRefused(_UNKNOWN)


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    """这个函数返回 day 这天在 zone 里的第一个时刻，那天午夜被钟跳过了也照给。"""
    wall = datetime(day.year, day.month, day.day, tzinfo=zone)
    return wall.astimezone(timezone.utc).astimezone(zone)


# --- 先把话整理干净 -----------------------------------------------------------

_GAPS = re.compile(r"\s+")
_GAP_BESIDE_CHINESE = re.compile(r" (?=[^\x00-\x7f])|(?<=[^\x00-\x7f]) ")
_IN_FRONT = re.compile(r"^(?:in|during|over|for|within)\s+")
_BEHIND = ("期间", "的", "内", "里")
_ENDING_MARKS = ".?!。？！"


# 前面必须有 in 或 during 才算时间的：单独的四位年份，和兼作别的词的月份名。
# 这两种前面的那个词要留着。
_NEEDS_A_MARK = re.compile(r"^(?:[1-9][0-9]{3}|may|march|mar)$")


def _tidy(text: str) -> str:
    """这个函数把话整理成好读的样子。

    兼容写法换成普通字符，字母不分大小写，连着的空白算一个。
    汉字旁边的空白去掉，结尾的句号问号去掉。
    说一段时间时没有多余意思的词也去掉：前面的 in、during，后面的「的」「内」「里」「期间」。
    """
    plain = unicodedata.normalize("NFKC", text).casefold()
    plain = _GAP_BESIDE_CHINESE.sub("", _GAPS.sub(" ", plain).strip())
    plain = plain.rstrip(_ENDING_MARKS).strip()
    while True:
        shorter = _IN_FRONT.sub("", plain)
        if _NEEDS_A_MARK.match(shorter) and plain.startswith(("in ", "during ")):
            shorter = plain
        for word in _BEHIND:
            if shorter.endswith(word) and len(shorter) > len(word):
                shorter = shorter[: -len(word)]
        if shorter == plain:
            return plain
        plain = shorter


# --- 一个开头加一个结尾 -------------------------------------------------------

_CHINESE_RANGE = re.compile(r"^(?:从)?(?P<start>.+?)(?:到|至|~)(?P<end>.+)$")
_ENGLISH_RANGE = re.compile(
    r"^(?:from (?P<start>.+?) (?:to|until|till|through)"
    r"|between (?P<first>.+?) and"
    r"|(?P<bare>.+?) (?:to|until|till|through)) (?P<end>.+)$"
)
_BARE_DAY = re.compile(r"^(?P<day>[0-9]{1,2})(?:号|日)$")


def _days(text: str, local_now: datetime, zone: str) -> _Days:
    """这个函数把一段话读成「第一天到最后一天」，或者一个拒绝的原因。

    说了开头和结尾的，每一头都是上面那些说法之一。
    举例：「10月1号到10月15号」「10月1号到15号」「from Oct 1 to Oct 15」。
    这一段从开头那段的第一天，到结尾那段的最后一天。
    """
    found = _CHINESE_RANGE.match(text) or _ENGLISH_RANGE.match(text)
    if found is None:
        return _span(text, local_now, zone)
    words = dict(found.groupdict())
    start_words = words.get("start") or words.get("first") or words.get("bare") or ""
    # "from May to June"、"between March and May" 里，范围的词已经说明是月份。
    # 单说 "March to ..." 就不能说明。
    marked = words.get("bare") is None
    start = _span(_marked(start_words, marked), local_now, zone)
    if isinstance(start, PeriodRefusal):
        return start
    bare = _BARE_DAY.match(found["end"])
    if bare is not None and start[0] == start[1]:
        end = _same_month(start[0], int(bare["day"]))
    else:
        end = _span(_marked(found["end"], marked), local_now, zone)
    if isinstance(end, PeriodRefusal):
        return end
    if end[1] < start[0]:
        return _UNKNOWN
    if start[0] > local_now.date():
        return _FUTURE
    return start[0], end[1]


def _marked(side: str, marked: object) -> str:
    """这个函数处理范围的一头。它是 may 这类也是普通词的月份名，范围已说明是月份时，前面补上 in。"""
    if marked and side.strip() in _OTHER_WORDS:
        return f"in {side.strip()}"
    return side


def _same_month(start: date, day: int) -> _Days:
    """这个函数返回 start 所在月份的第 day 天，用来读「10月1号到15号」的结尾。"""
    try:
        end = start.replace(day=day)
    except ValueError:
        return _UNKNOWN
    return (end, end) if end >= start else _UNKNOWN


# --- 一整段 ---------------------------------------------------------------------


def _span(text: str, local_now: datetime, zone: str) -> _Days:
    """这个函数依次试月、年、周、往回数几天，都不是就当成一天来读。"""
    today = local_now.date()
    for reader in (_month, _year, _week, _days_back):
        found = reader(text.strip(), today)
        if found is not None:
            return found
    return _one_day(text.strip(), local_now, zone)


def _one_day(text: str, local_now: datetime, zone: str) -> _Days:
    """这个函数把 text 当成一天来读，直接用 timeparse.read_time 的读法。

    「今天」「10月6号」「Oct 6」「2026-10-06」都行。
    read_time 觉得有歧义（「10/6」）或在将来（「明天」）的，这里也一样。
    带钟点的话，或「刚才」这类时刻，不是一整天，不读。
    """
    reading = read_time(text, local_now, zone)
    if isinstance(reading, TimeRefused):
        refusal = reading.reason.name
        return PeriodRefusal[refusal] if refusal in ("AMBIGUOUS", "IN_THE_FUTURE") else _UNKNOWN
    if not isinstance(reading, TimeRecognised) or reading.time.precision is not TimePrecision.DAY:
        return _UNKNOWN
    day = reading.time.value
    if isinstance(day, datetime) or not isinstance(day, date):
        return _UNKNOWN
    return day, day


# --- 数字 -----------------------------------------------------------------------

_CHINESE_DIGITS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7}
_CHINESE_DIGITS.update({"八": 8, "九": 9})
_CHINESE_NUMBER = "[一二两三四五六七八九十]{1,3}"
_ENGLISH_COUNTS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _whole(text: str) -> int | None:
    """这个函数把 1 到 99 的数读成整数，阿拉伯数字、汉字和英文单词都行。

    举例：「十二」→ 答 12。"seven" → 答 7。「二十」→ 答 20。读不出来返回 None。
    """
    if text.isascii() and text.isdigit():
        return int(text)
    if text in _ENGLISH_COUNTS:
        return _ENGLISH_COUNTS[text]
    tens, ten, ones = text.partition("十")
    if not ten:
        return _CHINESE_DIGITS.get(text) if len(text) == 1 else None
    high = 1 if not tens else _CHINESE_DIGITS.get(tens)
    low = 0 if not ones else _CHINESE_DIGITS.get(ones)
    if high is None or low is None or len(tens) > 1 or len(ones) > 1:
        return None
    return high * 10 + low


# --- 月 -------------------------------------------------------------------------

_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_MONTHS.update({name[:3]: number for name, number in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))

_CHINESE_MONTH = re.compile(
    rf"^(?:(?P<year>[1-9][0-9]{{3}})年)?(?P<month>[0-9]{{1,2}}|{_CHINESE_NUMBER})月份?$"
)
_ENGLISH_MONTH = re.compile(
    rf"^(?P<mark>in |during |last |this |the month of )?(?P<name>{_MONTH_NAMES})\.?"
    rf"(?:,? (?P<year>[1-9][0-9]{{3}}))?$"
)
# 兼作普通词的月份名（"May I ..."、"march"）。
# 后面有年份，或前面有 in 这类词，才算时间。
_OTHER_WORDS = frozenset({"may", "march", "mar"})
_MONTHS_AWAY = {
    "上上个月": -2,
    "上个月": -1,
    "上月": -1,
    "这个月": 0,
    "这月": 0,
    "本月": 0,
    "当月": 0,
    "下个月": 1,
    "下月": 1,
    "last month": -1,
    "this month": 0,
    "next month": 1,
}


def _month(text: str, today: date) -> _Days | None:
    """这个函数读「一个月」的说法，不是月份的话返回 None。

    能读：「10月」「10月份」「十月」「2026年10月」「上个月」「这个月」「本月」，
    以及 October、Oct 2026、last month、this month。
    没写年的月份，第一天已经到了就是今年的，所以 11 月 24 日说「11月」是整个 11 月。
    今年那个月还没开始，返回有歧义，因为可能指去年，这是和 timeparse 一样的规矩。
    "next month" 整个在将来。May 和 March 也是普通词，只在后面有年份、
    前面有 in、during、last、this，或在 from、between 开头的范围里，才算月份。
    """
    if text in _MONTHS_AWAY:
        index = today.year * 12 + today.month - 1 + _MONTHS_AWAY[text]
        return _whole_month(index // 12, index % 12 + 1, today)
    found = _CHINESE_MONTH.match(text)
    if found is not None:
        month = _whole(found["month"])
    else:
        found = _ENGLISH_MONTH.match(text)
        if found is None:
            return _UNKNOWN if text in _OTHER_WORDS else None
        if found["name"] in _OTHER_WORDS and not (found["mark"] or found["year"]):
            return _UNKNOWN
        month = _MONTHS[found["name"]]
    if month is None or not 1 <= month <= 12:
        return _UNKNOWN
    if found["year"] is not None:
        return _whole_month(int(found["year"]), month, today)
    if month > today.month:
        # 今年的还没开始，可能指去年的。不替用户挑。
        return _AMBIGUOUS
    return _whole_month(today.year, month, today)


def _whole_month(year: int, month: int, today: date) -> _Days:
    """这个函数返回 year 年 month 月的第一天和最后一天，那个月还没开始就返回「在将来」。"""
    first = date(year, month, 1)
    if first > today:
        return _FUTURE
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return first, following - timedelta(days=1)


# --- 年 -------------------------------------------------------------------------

_YEARS_AWAY = {
    "前年": -2,
    "去年": -1,
    "今年": 0,
    "本年": 0,
    "明年": 1,
    "last year": -1,
    "this year": 0,
    "next year": 1,
}
# 年份必须带标记才读：后面有「年」，或前面有 in、during、year。
# 单独的四位数常常是成交价或数量（「1000个ADA」）。
_YEAR = re.compile(r"^(?P<mark>in |during |(?:the )?year )?(?P<year>[1-9][0-9]{3})(?P<nian>年)?$")


def _year(text: str, today: date) -> _Days | None:
    """这个函数读「一年」的说法，不是年份的话返回 None。

    能读：「今年」「去年」「2026年」，以及 this year、last year、in 2026、the year 2026。
    单独的四位数（「2026」）不算年份，因为成交价和数量也这样写。2026-11-24 定。
    「明年」整个在将来。
    """
    if text in _YEARS_AWAY:
        year = today.year + _YEARS_AWAY[text]
    else:
        found = _YEAR.match(text)
        if found is None:
            return None
        if not (found["mark"] or found["nian"]):
            return _UNKNOWN
        year = int(found["year"])
    first = date(year, 1, 1)
    if first > today:
        return _FUTURE
    return first, date(year, 12, 31)


# --- 周 -------------------------------------------------------------------------

_WEEK_WORDS = ("周", "星期", "个星期", "礼拜", "个礼拜")
_WEEKS_AWAY: dict[str, int] = {"last week": -1, "this week": 0, "next week": 1}
for _word in _WEEK_WORDS:
    _WEEKS_AWAY.update({f"上{_word}": -1, f"这{_word}": 0, f"本{_word}": 0, f"下{_word}": 1})
_WEEKS_AWAY["这一周"] = 0


def _week(text: str, today: date) -> _Days | None:
    """这个函数读「一周」的说法，一周从周一开始，不是周的话返回 None。

    举例：今天是 2026-11-24（周二），「上周」→ 答 11 月 16 日到 11 月 22 日。
    还有「这周」「本周」，以及 this week、last week。下周整个在将来。
    """
    if text not in _WEEKS_AWAY:
        return None
    monday = today - timedelta(days=today.weekday()) + timedelta(weeks=_WEEKS_AWAY[text])
    if monday > today:
        return _FUTURE
    return monday, monday + timedelta(days=6)


# --- 往回数几天 -----------------------------------------------------------------

_CHINESE_BACK = re.compile(rf"^(?:最近|过去|近)(?P<count>[0-9]{{1,4}}|{_CHINESE_NUMBER})(?:天|日)$")
_ENGLISH_BACK = re.compile(r"^(?:the )?(?:last|past) (?P<count>[0-9]{1,4}|[a-z]+) days$")


def _days_back(text: str, today: date) -> _Days | None:
    """这个函数读「往回数几天」的说法，今天算第一天，不是这种说法返回 None。

    举例：今天是 2026-11-24，「最近7天」→ 答 11 月 18 日到 11 月 24 日。
    还有「过去30天」「近七天」，以及 last 7 days、past 30 days。

    什么时候出错：天数不是 1 到 3660，当成说错了，返回「不认得」。
    """
    found = _CHINESE_BACK.match(text) or _ENGLISH_BACK.match(text)
    if found is None:
        return None
    count = _whole(found["count"])
    if count is None or not 1 <= count <= _MOST_DAYS_BACK:
        return _UNKNOWN
    return today - timedelta(days=count - 1), today
