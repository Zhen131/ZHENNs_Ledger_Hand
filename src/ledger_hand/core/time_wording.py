"""这个文件管一件事：看一句时间的说法由哪些已知的部分组成，每个部分说的是什么。

read_phrase 读一小段话（「昨天晚上 9 点 40」「last Friday 3pm」），只看字面，不看日历和钟。
返回四种之一：RightNow 是现在（「刚才」），SpanBack 是往前一段时间（「20 分钟前」）。
OnADay 是哪一天，带不带钟点都行，钟点已按上午下午换成 24 小时制。
Refusal 是不认得，或者有歧义。

只读完全由已知部分组成的话。从左往右拆，每一部分都得是已知的，顺序也得是几种已知顺序之一。
有一部分不认得或顺序不对，整句就不认得，不跳过，也不拿剩下的猜。
中文的数用 numbers.read_number 读，用中文数字写的年份（「二〇二六」）一个字一个字读。

这个文件不管那一天是几月几号，也不管那个时间存不存在、是不是将来，那是 timeparse 的事。
一条不显然的决定：只靠字面就能判的歧义，在这里就判。细则在 _with_clock 等函数上。
"""

from __future__ import annotations

import enum
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import time, timedelta

from ledger_hand.core.numbers import Recognised, read_number

# 比任何一个时间说法都长得多，又足够短。
# 这样再长的文本，也能在做别的事之前先被拒绝。
MAX_PHRASE_LENGTH = 80


class Refusal(enum.Enum):
    """这个枚举是一句时间的说法没读成时间的四种原因。

    不认得、有歧义、那天钟跳过了那个钟点、时间在将来。
    """

    UNKNOWN_WORDING = "the wording is not one this program reads"
    AMBIGUOUS = "the wording can mean more than one time"
    DOES_NOT_EXIST = "the clocks skipped that time on that day"
    IN_THE_FUTURE = "the time lies in the future"


class TimeCaution(enum.Enum):
    """这个枚举是读出一个时间后要提醒的事。

    没说上午下午、只说了半天、拨钟让钟点出现两次而另一个还没到。
    """

    NO_HALF_OF_DAY = "no half of the day was said, so the hour was read on a 24-hour clock"
    ONLY_A_HALF_OF_DAY = (
        "only a half of the day was said and no clock time, so only the day is kept"
    )
    OTHER_PASS_TO_COME = (
        "the clocks showed this time twice that day; the second time is still to come"
    )


class Half(enum.Enum):
    """这个枚举是一天里的一段（凌晨、上午、下午等），或者钟点后面的 a.m.、p.m.。"""

    SMALL_HOURS = "the small hours"
    MORNING = "morning"
    NOON = "noon"
    AFTERNOON = "afternoon"
    DUSK = "dusk"
    EVENING = "evening"
    AM = "a.m."
    PM = "p.m."


class WeekReckoning(enum.Enum):
    """这个枚举说「周五」这类说法指哪一个周五。一周从周一开始。"""

    LATEST = "the latest one, today included"
    LAST = "the latest one before today, but only where that is also the one of last week"
    LAST_WEEK = "the one in the calendar week before this one"
    TWO_WEEKS_AGO = "the one in the calendar week two before this one"
    THIS_WEEK = "the one in this calendar week"
    NEXT_WEEK = "the one in the calendar week after this one"


@dataclass(frozen=True)
class DaysBack:
    """这个类是从今天往回数几天的一天：0 是今天，1 是昨天，-1 是明天。"""

    days: int


@dataclass(frozen=True)
class Weekday:
    """这个类是星期几（0 是周一，6 是周日），和指的是哪一个。"""

    weekday: int
    reckoning: WeekReckoning


@dataclass(frozen=True)
class MonthDay:
    """这个类是某月某日。年份可能写明了，可能是往回数几年，也可能没说。"""

    month: int
    day: int
    year: int | None = None
    years_back: int | None = None


@dataclass(frozen=True)
class DayOfMonth:
    """这个类是没说月份的某一天（「8号」）：可能是往回数几个月，也可能没说。"""

    day: int
    months_back: int | None = None


DaySpec = DaysBack | Weekday | MonthDay | DayOfMonth


@dataclass(frozen=True)
class Clock:
    """这个类是 24 小时制的一个钟点。没说秒的时候 second 是 None。"""

    hour: int
    minute: int
    second: int | None = None


@dataclass(frozen=True)
class RightNow:
    """这个类是现在这一刻。"""


@dataclass(frozen=True)
class SpanBack:
    """这个类是从现在往前的一段时间。"""

    span: timedelta


@dataclass(frozen=True)
class OnADay:
    """这个类是哪一天，和那天的钟点（说了才有）。

    只说了半天、没说钟点（「今天下午」）时，not_before 是那半天最早从几点算起。
    别的情况它是 None。
    """

    day: DaySpec
    clock: Clock | None = None
    not_before: time | None = None
    cautions: tuple[TimeCaution, ...] = ()


Phrase = RightNow | SpanBack | OnADay


@dataclass(frozen=True)
class _SaidClock:
    """这个类是原话里说的钟点：钟点数（0 到 24），还没按上午下午换算。"""

    hour: int
    minute: int
    second: int | None = None
    suffix: Half | None = None


@dataclass(frozen=True)
class _Part:
    """这个类是一句话里一个已知的部分。

    kind 是它在已知顺序里的字母（见 _SHAPES）。
    字面本身能指好几种意思的部分，带着 Refusal.AMBIGUOUS。
    """

    kind: str
    day: DaySpec | None = None
    half: Half | None = None
    said: _SaidClock | None = None
    span: timedelta | None = None
    refusal: Refusal | None = None


# 各个部分的字母代号。
_NOW = "N"
_SPAN = "S"
_DAY = "D"
_DAY_AND_HALF = "X"
_HALF = "P"
_CLOCK = "C"
_BARE_HOUR = "H"
_AT = "A"
_ON = "O"
_COMMA = "K"

# 已知的顺序。钟点部分是一个钟点，连着它自己的上午下午。
# 光有钟点数（「at 3」）的，前面要有 at，或者后面要有上午下午。
# 日期排在最前面，或者像「3pm on Friday」那样排在钟点后面。
_CLOCK_PART = f"(?:{_AT}?{_CLOCK}{_HALF}?|{_AT}?{_BARE_HOUR}{_HALF}|{_AT}{_BARE_HOUR})"
_DAY_PART = f"(?:{_ON}?{_DAY}|{_DAY_AND_HALF})"
_SHAPES = re.compile(
    f"{_NOW}|{_SPAN}"
    f"|(?:{_DAY_PART}{_COMMA}?)?{_HALF}?{_CLOCK_PART}"
    f"|{_CLOCK_PART}{_COMMA}?{_ON}?(?:{_DAY}|{_DAY_AND_HALF})"
    f"|{_DAY_PART}{_HALF}?"
    f"|{_HALF}"
)

# 全角的 ASCII 字符，和三个代表普通空格或撇号的字符，各自对应普通写法。
# 普通大写字母变小写，别的字母不动。
# 别种文字里有些字母变小写后会变成 ASCII 字母（开尔文符号变成 k）。
# 那样它们就能冒充普通单词。
_PLAIN_FORMS = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_PLAIN_FORMS.update(
    {
        ord("\N{IDEOGRAPHIC SPACE}"): ord(" "),
        ord("\N{NO-BREAK SPACE}"): ord(" "),
        ord("\N{RIGHT SINGLE QUOTATION MARK}"): ord("'"),
    }
)
_SMALL_LETTERS = {code: code + 32 for code in range(ord("A"), ord("Z") + 1)}
_GAPS = re.compile(r"[ \t]+")
# 非 ASCII 字符旁边的空白。在已知的说法里，这样的字符就是汉字。
_GAP_BESIDE_CHINESE = re.compile(r" (?=[^\x00-\x7f])|(?<=[^\x00-\x7f]) ")

# 数字一律写成 0-9。因为「任意数字」的简写，也会匹配别种文字的数字。
_CHINESE_DIGITS = "一二两三四五六七八九"
_CHINESE_CLOCK_NUMBER = f"[零{_CHINESE_DIGITS}十]{{1,3}}"
_CHINESE_DATE_NUMBER = "[一二三四五六七八九十]{1,3}"
_CHINESE_COUNT = f"[零{_CHINESE_DIGITS}十百]{{1,6}}"
_DIGIT_COUNT = "[1-9][0-9]{0,3}"
_CHINESE_YEAR_DIGITS: Mapping[str, int] = {
    "〇": 0,
    **dict(zip("零一二三四五六七八九", range(10), strict=True)),
}
_AGO = "(?:以前|之前|前)"

_ENGLISH_COUNTS: Mapping[str, int] = {
    "a": 1,
    "an": 1,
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
    "eleven": 11,
    "twelve": 12,
}

_NOW_WORDS = ("刚才", "刚刚", "现在", "此刻", "just now", "right now", "now")

_DAYS_BACK: Mapping[str, int] = {
    "今天": 0,
    "今日": 0,
    "昨天": 1,
    "昨日": 1,
    "前天": 2,
    "大前天": 3,
    "明天": -1,
    "明日": -1,
    "后天": -2,
    "大后天": -3,
    "today": 0,
    "yesterday": 1,
    "the day before yesterday": 2,
    "tomorrow": -1,
    "the day after tomorrow": -2,
}

_DAYS_BACK_WITH_HALF: Mapping[str, tuple[int, Half]] = {
    "今早": (0, Half.MORNING),
    "今晨": (0, Half.MORNING),
    "今晚": (0, Half.EVENING),
    "昨晚": (1, Half.EVENING),
    "昨夜": (1, Half.EVENING),
    "明早": (-1, Half.MORNING),
    "明晚": (-1, Half.EVENING),
    "this morning": (0, Half.MORNING),
    "this afternoon": (0, Half.AFTERNOON),
    "this evening": (0, Half.EVENING),
    "tonight": (0, Half.EVENING),
    "last night": (1, Half.EVENING),
}

_HALF_WORDS: Mapping[str, Half] = {
    "凌晨": Half.SMALL_HOURS,
    "早上": Half.MORNING,
    "早晨": Half.MORNING,
    "清晨": Half.MORNING,
    "早": Half.MORNING,
    "上午": Half.MORNING,
    "中午": Half.NOON,
    "下午": Half.AFTERNOON,
    "午后": Half.AFTERNOON,
    "傍晚": Half.DUSK,
    "晚上": Half.EVENING,
    "晚间": Half.EVENING,
    "夜里": Half.EVENING,
    "夜晚": Half.EVENING,
    "晚": Half.EVENING,
    "in the morning": Half.MORNING,
    "morning": Half.MORNING,
    "in the afternoon": Half.AFTERNOON,
    "afternoon": Half.AFTERNOON,
    "in the evening": Half.EVENING,
    "evening": Half.EVENING,
    "at night": Half.EVENING,
    "night": Half.EVENING,
}

# 这几个说法从不说明在午夜的哪一边。
_UNCLEAR_HALF_WORDS = ("半夜", "深夜", "午夜")

_SUFFIXES: Mapping[str, Half] = {"am": Half.AM, "a.m": Half.AM, "pm": Half.PM, "p.m": Half.PM}

# 说的钟点数跟在某一段时间后面，对应 24 小时制的几点。
# 表里没有的钟点数，和那一段时间对不上。
_HOURS_IN_HALF: Mapping[Half, Mapping[int, int]] = {
    Half.SMALL_HOURS: {hour: hour for hour in range(7)},
    Half.MORNING: {hour: hour for hour in range(1, 12)},
    Half.NOON: {11: 11, 12: 12, 1: 13, 2: 14, 13: 13, 14: 14},
    Half.AFTERNOON: {
        **{hour: hour + 12 for hour in range(1, 12)},
        **{hour: hour for hour in range(13, 24)},
    },
    Half.DUSK: {
        **{hour: hour + 12 for hour in range(4, 9)},
        **{hour: hour for hour in range(16, 21)},
    },
    Half.EVENING: {
        **{hour: hour + 12 for hour in range(5, 12)},
        **{hour: hour for hour in range(17, 24)},
    },
    Half.AM: {hour: hour for hour in range(1, 12)},
    Half.PM: {**{hour: hour + 12 for hour in range(1, 12)}, 12: 12},
}

# 只说了半天、没说钟点时，每一段时间最早从几点算起。
# 取它能放的最早钟点，或者一天的开头。今天那半天还没开始，就是将来。
# （a.m. 和 p.m. 只会和钟点一起说，所以这里没有。）
_EARLIEST_IN_HALF: Mapping[Half, time] = {
    Half.SMALL_HOURS: time(0),
    Half.MORNING: time(0),
    Half.NOON: time(11),
    Half.AFTERNOON: time(12),
    Half.DUSK: time(16),
    Half.EVENING: time(17),
}

_WEEKDAYS: Mapping[str, int] = {
    **dict(zip("一二三四五六", range(6), strict=True)),
    "日": 6,
    "天": 6,
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tues": 1,
    "tue": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thurs": 3,
    "thur": 3,
    "thu": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

_MONTHS: Mapping[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

_YEARS_BACK: Mapping[str, int] = {"今年": 0, "去年": 1, "前年": 2, "明年": -1}
_MONTHS_BACK: Mapping[str, int] = {
    "这个月": 0,
    "本月": 0,
    "上个月": 1,
    "上月": 1,
    "下个月": -1,
    "下月": -1,
}

# 「点」后面固定的分钟：整点、半、一刻、三刻。
_FIXED_MINUTES: Mapping[str, int] = {"整": 0, "半": 30, "一刻": 15, "三刻": 45}


def _any_of(words: Iterable[str]) -> str:
    """这个函数造一个正则，匹配 words 里的任何一个，先试最长的。"""
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


def _english(pattern: str) -> str:
    """这个函数把正则 pattern 改成：后面不能再连着字母。"""
    return f"(?:{pattern})(?![a-z])"


_COUNT = f"(?P<count>{_DIGIT_COUNT}|{_CHINESE_COUNT})"
_ENGLISH_COUNT = f"(?P<count>{_DIGIT_COUNT}|{_any_of(_ENGLISH_COUNTS)})"
_SUFFIX = r"(?P<suffix>a\.m\.?|am|p\.m\.?|pm)(?![a-z])"
_YEAR_AFTER = r"(?:,? (?P<year>[1-9][0-9]{3})(?![0-9]))?"
_ORDINAL_DAY = "(?P<day>[0-9]{1,2})(?P<ordinal>st|nd|rd|th)?(?![0-9a-z])"
_MONTH_NAME = rf"(?P<month>{_any_of(_MONTHS)})(?![a-z])\.?"

_Reader = Callable[[re.Match[str]], _Part | None]


def read_phrase(text: str) -> Phrase | Refusal:
    """这个函数读 text 的字面说了什么时间，或者说明为什么它没说出唯一的一个时间。

    读之前先整理成普通写法。
    全角变半角，全角空格和不换行空格变普通空格，弯撇号变直撇号。
    大写字母变小写，连着的空白变成一个，汉字旁边的空白去掉。
    别的一概不动。别种字母、别种文字的数字、零宽字符、别的空白，都不是已知词的一部分。
    带着它们的话不读。
    比 MAX_PHRASE_LENGTH 长的话直接不读。

    举例：「昨天晚上 9 点 40」→ 答 OnADay：昨天，21 点 40 分。
    「20 分钟前」→ 答 SpanBack：20 分钟。「晚上 12 点」→ 答 Refusal.AMBIGUOUS。

    什么时候出错：不认得的话返回 Refusal.UNKNOWN_WORDING，不抛错。
    """
    if len(text) > MAX_PHRASE_LENGTH:
        return Refusal.UNKNOWN_WORDING
    plain = _GAPS.sub(" ", text.translate(_PLAIN_FORMS).translate(_SMALL_LETTERS)).strip()
    parts = _parts(_GAP_BESIDE_CHINESE.sub("", plain))
    if not parts or _SHAPES.fullmatch("".join(part.kind for part in parts)) is None:
        return Refusal.UNKNOWN_WORDING
    for part in parts:
        if part.refusal is not None:
            return part.refusal
    if not _on_stands_before_a_weekday_or_date(parts):
        return Refusal.UNKNOWN_WORDING
    return _phrase(parts)


def _parts(text: str) -> list[_Part] | None:
    """这个函数把 text 拆成已知的部分，有一段不是已知部分就返回 None。"""
    parts: list[_Part] = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        found = _part_at(text, position)
        if found is None:
            return None
        part, position = found
        parts.append(part)
    return parts


def _part_at(text: str, position: int) -> tuple[_Part, int] | None:
    """这个函数返回从 position 开始的第一个已知部分，和它结束的位置。"""
    for pattern, reader in _READERS:
        match = pattern.match(text, position)
        if match is not None:
            part = reader(match)
            return None if part is None else (part, match.end())
    return None


def _on_stands_before_a_weekday_or_date(parts: Sequence[_Part]) -> bool:
    """这个函数回答：每个 "on" 后面是不是都跟着星期几或日期，像 "on Friday"。"""
    for part, after in zip(parts, parts[1:], strict=False):
        if part.kind == _ON and not isinstance(after.day, Weekday | MonthDay | DayOfMonth):
            return False
    return True


def _phrase(parts: Sequence[_Part]) -> Phrase | Refusal:
    """这个函数把按已知顺序排好的各部分，合成一个说法：现在、往前一段，或哪一天。"""
    first = parts[0]
    if first.kind == _NOW:
        return RightNow()
    if first.span is not None:
        return SpanBack(first.span)
    day = next((part.day for part in parts if part.day is not None), DaysBack(0))
    halves = [part.half for part in parts if part.half is not None]
    said = next((part.said for part in parts if part.said is not None), None)
    if said is None:
        return _without_clock(day, halves)
    return _with_clock(day, halves, said)


def _without_clock(day: DaySpec, halves: Sequence[Half]) -> OnADay | Refusal:
    """这个函数读没有钟点的一天，可能带半天（「昨天晚上」「Friday night」）。

    半天不改变是哪一天，所以只留下那一天，带一条「只说了半天」的提醒。
    没说哪天的半天（「晚上」）算今天的那半天，not_before 让 timeparse 判断它开始了没有。
    两个不同的半天（「今天早上晚上」）互相矛盾，有歧义。
    """
    if not halves:
        return OnADay(day)
    if len(set(halves)) > 1:
        return Refusal.AMBIGUOUS
    earliest = _EARLIEST_IN_HALF.get(halves[0])
    if earliest is None:
        return Refusal.AMBIGUOUS
    return OnADay(day, not_before=earliest, cautions=(TimeCaution.ONLY_A_HALF_OF_DAY,))


def _with_clock(day: DaySpec, halves: Sequence[Half], said: _SaidClock) -> OnADay | Refusal:
    """这个函数读一天加一个钟点，钟点周围说的每个半天都要对得上。

    举例：「晚上 9 点」→ 答 21 点。「3 点」没说上午下午 → 答 3 点，带「没说上午下午」的提醒。
    「晚上 12 点」「晚上 1 点」可能在午夜哪一边，有歧义。
    「早上 9pm」「下午 12 点」半天和钟点对不上，有歧义。
    """
    constraints = [*halves, *([said.suffix] if said.suffix is not None else [])]
    if not constraints:
        clock = Clock(said.hour, said.minute, said.second)
        caution = (TimeCaution.NO_HALF_OF_DAY,) if said.hour <= 12 else ()
        return OnADay(day, clock, cautions=caution)
    hours = {_hour_in(half, said.hour) for half in constraints}
    if Refusal.UNKNOWN_WORDING in hours:
        return Refusal.UNKNOWN_WORDING
    if len(hours) > 1 or Refusal.AMBIGUOUS in hours:
        return Refusal.AMBIGUOUS
    hour = hours.pop()
    if isinstance(hour, Refusal):
        return hour
    return OnADay(day, Clock(hour, said.minute, said.second))


def _hour_in(half: Half, said_hour: int) -> int | Refusal:
    """这个函数返回 said_hour 在 half 这一段里，对应 24 小时制的几点。

    举例：下午 3 点 → 答 15。上午 9 点 → 答 9。对不上的返回有歧义。
    """
    if half in (Half.AM, Half.PM) and not 1 <= said_hour <= 12:
        # 「15pm」「0am」不是时间的写法。
        return Refusal.UNKNOWN_WORDING
    hour = _HOURS_IN_HALF[half].get(said_hour)
    return Refusal.AMBIGUOUS if hour is None else hour


# --- 读单个部分 ------------------------------------------------------------


def _whole(text: str) -> int | None:
    """这个函数把写成数字或汉字数的整数读成数，读不出来返回 None。"""
    if text[0] in "0123456789":
        return int(text)
    reading = read_number(text)
    if not isinstance(reading, Recognised) or reading.unit is not None or reading.cautions:
        return None
    exponent = reading.value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < 0:
        return None
    return int(reading.value)


def _count(text: str) -> int | None:
    """这个函数读不小于 1 的个数：数字、汉字数或英文单词（two、an）都行，读不出来返回 None。"""
    count = _ENGLISH_COUNTS.get(text)
    if count is None:
        count = _whole(text)
    return count if count is not None and count >= 1 else None


def _read_now(_match: re.Match[str]) -> _Part | None:
    return _Part(_NOW)


def _read_span(match: re.Match[str]) -> _Part | None:
    count = _count(match["count"])
    if count is None:
        return None
    minutes = count if match["unit"].startswith(("分", "m")) else 60 * count
    return _Part(_SPAN, span=timedelta(minutes=minutes))


def _read_span_with_half(match: re.Match[str]) -> _Part | None:
    """这个函数读半小时，或者几个半小时（「一个半小时前」）的一段时间。

    举例：「半小时前」→ 答 30 分钟。「两个半小时前」→ 答 150 分钟。
    """
    said_count = match.groupdict().get("count")
    hours = 0 if said_count is None else _count(said_count)
    if hours is None:
        return None
    return _Part(_SPAN, span=timedelta(minutes=60 * hours + 30))


def _read_days_ago(match: re.Match[str]) -> _Part | None:
    count = _count(match["count"])
    return None if count is None else _Part(_DAY, day=DaysBack(count))


def _read_day_word(match: re.Match[str]) -> _Part | None:
    return _Part(_DAY, day=DaysBack(_DAYS_BACK[match[0]]))


def _read_day_with_half(match: re.Match[str]) -> _Part | None:
    days, half = _DAYS_BACK_WITH_HALF[match[0]]
    return _Part(_DAY_AND_HALF, day=DaysBack(days), half=half)


# 「周」「星期」「礼拜」前面的字，说明指哪一个星期几。
# 「上周五」「上个星期五」是上一周的周五。
_WEEK_PREFIXES: Mapping[str, WeekReckoning] = {
    "": WeekReckoning.LATEST,
    "上": WeekReckoning.LAST_WEEK,
    "上个": WeekReckoning.LAST_WEEK,
    "上上": WeekReckoning.TWO_WEEKS_AGO,
    "上上个": WeekReckoning.TWO_WEEKS_AGO,
    "这": WeekReckoning.THIS_WEEK,
    "这个": WeekReckoning.THIS_WEEK,
    "本": WeekReckoning.THIS_WEEK,
    "下": WeekReckoning.NEXT_WEEK,
    "下个": WeekReckoning.NEXT_WEEK,
}


def _chinese_reckoning(prefix: str, word: str) -> WeekReckoning | None:
    """这个函数返回中文的前缀指哪一个星期几，不读的返回 None。

    「周」前面的「个」属于那一天，不属于那一周。
    「上个周五」是「上一个周五」，和 "last Friday" 一样有两种读法。
    「上上个周五」不读。
    """
    if word == "周" and prefix == "上个":
        return WeekReckoning.LAST
    if word == "周" and prefix == "上上个":
        return None
    return _WEEK_PREFIXES[prefix]


def _read_chinese_weekday(match: re.Match[str]) -> _Part | None:
    reckoning = _chinese_reckoning(match["prefix"] or "", match["word"])
    if reckoning is None:
        return None
    return _Part(_DAY, day=Weekday(_WEEKDAYS[match["weekday"]], reckoning))


def _read_english_weekday(match: re.Match[str]) -> _Part | None:
    reckoning = WeekReckoning.LAST if match["last"] else WeekReckoning.LATEST
    return _Part(_DAY, day=Weekday(_WEEKDAYS[match["weekday"]], reckoning))


def _in_range(value: int | None, low: int, high: int) -> int | None:
    return value if value is not None and low <= value <= high else None


def _chinese_year(text: str) -> int | None:
    """这个函数读年份：数字，或者一个字一个字读的汉字数（「二〇二六」→ 答 2026）。"""
    if text[0] in "0123456789":
        return int(text)
    digits = [_CHINESE_YEAR_DIGITS[character] for character in text]
    if digits[0] == 0:
        return None
    return int("".join(map(str, digits)))


def _read_chinese_date(match: re.Match[str]) -> _Part | None:
    month = _in_range(_whole(match["month"]), 1, 12)
    day = _in_range(_whole(match["day"]), 1, 31)
    if month is None or day is None:
        return None
    year = None if match["year"] is None else _chinese_year(match["year"])
    if match["year"] is not None and year is None:
        return None
    years_back = None if match["years"] is None else _YEARS_BACK[match["years"]]
    return _Part(_DAY, day=MonthDay(month, day, year=year, years_back=years_back))


def _read_chinese_day_of_month(match: re.Match[str]) -> _Part | None:
    day = _in_range(_whole(match["day"]), 1, 31)
    if day is None:
        return None
    months_back = None if match["months"] is None else _MONTHS_BACK[match["months"]]
    return _Part(_DAY, day=DayOfMonth(day, months_back=months_back))


def _read_numeric_date(match: re.Match[str]) -> _Part | None:
    """这个函数读年份写在前面的日期：2026-10-02、2026/10/2、2026.10.2。

    年份在前，没有歧义。月或日超出范围返回 None。
    """
    month = _in_range(int(match["month"]), 1, 12)
    day = _in_range(int(match["day"]), 1, 31)
    if month is None or day is None:
        return None
    return _Part(_DAY, day=MonthDay(month, day, year=int(match["year"])))


def _read_unclear_date(_match: re.Match[str]) -> _Part | None:
    return _Part(_DAY, refusal=Refusal.AMBIGUOUS)


def _ordinal_fits(day: int, ordinal: str | None) -> bool:
    """这个函数回答：英文日期数字后面写的词尾对不对：1st、2nd、3rd、11th。"""
    if ordinal is None:
        return True
    endings = {1: "st", 2: "nd", 3: "rd"}
    right = "th" if 11 <= day % 100 <= 13 else endings.get(day % 10, "th")
    return ordinal == right


def _read_english_date(match: re.Match[str]) -> _Part | None:
    day = _in_range(int(match["day"]), 1, 31)
    if day is None or not _ordinal_fits(day, match["ordinal"]):
        return None
    year = None if match["year"] is None else int(match["year"])
    return _Part(_DAY, day=MonthDay(_MONTHS[match["month"]], day, year=year))


def _read_half(match: re.Match[str]) -> _Part | None:
    return _Part(_HALF, half=_HALF_WORDS[match[0]])


def _read_unclear_half(_match: re.Match[str]) -> _Part | None:
    return _Part(_HALF, refusal=Refusal.AMBIGUOUS)


def _chinese_minute(text: str) -> int | None:
    """这个函数读「点」或「分」后面说的分钟或秒：数字、零加一个数字，或汉字数。"""
    if text[0] == "零" and len(text) == 2:
        return _whole(text[1])
    if text.startswith("零"):
        return 0 if text == "零" else None
    return _whole(text)


def _is_single_digit(text: str) -> bool:
    """这个函数回答：text 是不是只有一个数字。

    「点」后面只有一个数字，可能是几分，也可能是几十分。
    """
    return len(text) == 1 and text != "十"


def _read_chinese_clock(match: re.Match[str]) -> _Part | None:
    hour = _in_range(_whole(match["hour"]), 0, 24)
    minute = _chinese_clock_minute(match)
    if minute is None:
        return None
    if isinstance(minute, Refusal):
        return _Part(_CLOCK, refusal=minute)
    second = None
    if match["second"] is not None:
        # 秒只在以「分」结尾的分钟后面才会说。
        second = _in_range(_chinese_minute(match["second"]), 0, 59)
        if second is None or match["fen"] is None:
            return None
    return _clock_part(hour, minute, second, None)


def _chinese_clock_minute(match: re.Match[str]) -> int | Refusal | None:
    """这个函数读「点」或「时」后面的分钟，后面跟的不是分钟就返回 None。

    举例：「九点半」→ 答 30。「九点十五分」→ 答 15。「九点」→ 答 0。
    只有一个数字又没有「分」的（「九点五」）有歧义，可能是 9:05 也可能是 9:50。
    """
    said = match["minute"]
    if match["mark"] == "点钟":
        # 「九点钟」就是九点整，后面不能再跟别的。
        return None if match["fixed"] or said else 0
    if match["fixed"] is not None:
        return _FIXED_MINUTES[match["fixed"]]
    if said is None:
        return 0
    if _is_single_digit(said) and match["fen"] is None:
        return Refusal.AMBIGUOUS
    return _in_range(_chinese_minute(said), 0, 59)


def _read_digital_clock(match: re.Match[str]) -> _Part | None:
    hour = _in_range(int(match["hour"]), 0, 24)
    minute = _in_range(int(match["minute"]), 0, 59)
    second = None if match["second"] is None else _in_range(int(match["second"]), 0, 59)
    if minute is None or (match["second"] is not None and second is None):
        return None
    return _clock_part(hour, minute, second, _suffix(match["suffix"]))


def _read_suffixed_hour(match: re.Match[str]) -> _Part | None:
    hour = _in_range(int(match["hour"]), 0, 24)
    return _clock_part(hour, 0, None, _suffix(match["suffix"]))


def _suffix(text: str | None) -> Half | None:
    """这个函数返回 a.m. 或 p.m. 代表的那一段，没有或者是 "o'clock" 就返回 None。"""
    if text is None:
        return None
    return _SUFFIXES.get(text.rstrip("."))


def _clock_part(
    hour: int | None, minute: int, second: int | None, suffix: Half | None
) -> _Part | None:
    """这个函数造一个钟点部分。24 点是一天的结尾，也就是又一个午夜，所以有歧义。"""
    if hour is None:
        return None
    if hour == 24:
        # 「24pm」「24:30」都不是时间的写法。
        if minute or second or suffix in (Half.AM, Half.PM):
            return None
        return _Part(_CLOCK, refusal=Refusal.AMBIGUOUS)
    return _Part(_CLOCK, said=_SaidClock(hour, minute, second, suffix))


def _read_noon(_match: re.Match[str]) -> _Part | None:
    return _Part(_CLOCK, said=_SaidClock(12, 0, suffix=Half.NOON))


def _read_midnight(_match: re.Match[str]) -> _Part | None:
    return _Part(_CLOCK, refusal=Refusal.AMBIGUOUS)


def _read_bare_hour(match: re.Match[str]) -> _Part | None:
    hour = _in_range(int(match["hour"]), 0, 23)
    return None if hour is None else _Part(_BARE_HOUR, said=_SaidClock(hour, 0))


def _read_at(_match: re.Match[str]) -> _Part | None:
    return _Part(_AT)


def _read_on(_match: re.Match[str]) -> _Part | None:
    return _Part(_ON)


def _read_comma(_match: re.Match[str]) -> _Part | None:
    return _Part(_COMMA)


def _english_only(words: Iterable[str]) -> list[str]:
    return [word for word in words if word.isascii()]


def _chinese_only(words: Iterable[str]) -> list[str]:
    return [word for word in words if not word.isascii()]


# 所有已知的部分，在文本的每个位置都按这个顺序试。
# 两个部分的开头可能一样时，长的或更具体的排在前面。
_READERS: tuple[tuple[re.Pattern[str], _Reader], ...] = tuple(
    (re.compile(pattern), reader)
    for pattern, reader in (
        (
            f"{_any_of(_chinese_only(_NOW_WORDS))}|{_english(_any_of(_english_only(_NOW_WORDS)))}",
            _read_now,
        ),
        (f"{_COUNT}(?P<unit>分钟|个小时|小时|个钟头|钟头){_AGO}", _read_span),
        (f"(?:{_COUNT}个半|半个?)(?:小时|钟头){_AGO}", _read_span_with_half),
        (
            f"{_ENGLISH_COUNT} {_english('(?P<unit>minutes|minute|mins|min|hours|hour|hrs|hr)')}"
            f" {_english('ago')}",
            _read_span,
        ),
        (_english("half an hour ago"), _read_span_with_half),
        (f"{_COUNT}天{_AGO}", _read_days_ago),
        (f"{_ENGLISH_COUNT} {_english('days|day')} {_english('ago')}", _read_days_ago),
        (
            f"{_any_of(_chinese_only(_DAYS_BACK_WITH_HALF))}"
            f"|{_english(_any_of(_english_only(_DAYS_BACK_WITH_HALF)))}",
            _read_day_with_half,
        ),
        (
            f"{_any_of(_chinese_only(_DAYS_BACK))}|{_english(_any_of(_english_only(_DAYS_BACK)))}",
            _read_day_word,
        ),
        (
            "(?P<prefix>上上个|上上|上个|上|这个|这|本|下个|下)?(?P<word>星期|礼拜|周)"
            "(?P<weekday>[一二三四五六日天])",
            _read_chinese_weekday,
        ),
        (
            rf"(?P<last>last )?(?P<weekday>{_any_of(_english_only(_WEEKDAYS))})(?![a-z])\.?",
            _read_english_weekday,
        ),
        (
            r"(?P<year>[1-9][0-9]{3})(?P<separator>[-/.])(?P<month>[0-9]{1,2})"
            r"(?P=separator)(?P<day>[0-9]{1,2})(?![0-9])",
            _read_numeric_date,
        ),
        (
            f"(?:(?P<year>[1-9][0-9]{{3}}|[〇零一二三四五六七八九]{{4}})年"
            f"|(?P<years>{_any_of(_YEARS_BACK)}))?"
            f"(?P<month>[0-9]{{1,2}}|{_CHINESE_DATE_NUMBER})月"
            f"(?P<day>[0-9]{{1,2}}|{_CHINESE_DATE_NUMBER})[日号]",
            _read_chinese_date,
        ),
        (
            f"(?P<months>{_any_of(_MONTHS_BACK)})?(?P<day>[0-9]{{1,2}}|{_CHINESE_DATE_NUMBER})[日号]",
            _read_chinese_day_of_month,
        ),
        (f"{_MONTH_NAME} {_ORDINAL_DAY}{_YEAR_AFTER}", _read_english_date),
        (f"(?:the )?{_ORDINAL_DAY}(?: of)? {_MONTH_NAME}{_YEAR_AFTER}", _read_english_date),
        (
            r"[0-9]{1,2}(?P<separator>[-/.])[0-9]{1,2}(?:(?P=separator)[0-9]{2,4})?(?![0-9])",
            _read_unclear_date,
        ),
        (
            f"{_any_of(_chinese_only(_HALF_WORDS))}|{_english(_any_of(_english_only(_HALF_WORDS)))}",
            _read_half,
        ),
        (_any_of(_UNCLEAR_HALF_WORDS), _read_unclear_half),
        (
            f"(?P<hour>[0-9]{{1,2}}|{_CHINESE_CLOCK_NUMBER})(?P<mark>点钟|点|时)"
            f"(?:(?P<fixed>{_any_of(_FIXED_MINUTES)})"
            f"|(?P<minute>[0-9]{{1,2}}|零[0-9]|{_CHINESE_CLOCK_NUMBER})(?P<fen>分)?"
            f"(?:(?P<second>[0-9]{{1,2}}|零[0-9]|{_CHINESE_CLOCK_NUMBER})秒)?)?"
            "(?![0-9])",
            _read_chinese_clock,
        ),
        (
            r"(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2}))?(?![0-9])"
            f"(?: ?{_SUFFIX})?",
            _read_digital_clock,
        ),
        (
            rf"(?P<hour>[0-9]{{1,2}}) ?(?:{_SUFFIX}|(?P<oclock>o'clock)(?![a-z]))",
            _read_suffixed_hour,
        ),
        (_english("(?:12 ?)?noon|midday"), _read_noon),
        (f"{_english('(?:12 ?)?midnight')}|子夜", _read_midnight),
        (r"(?P<hour>[0-9]{1,2})(?![0-9:.])", _read_bare_hour),
        (_english("at"), _read_at),
        (_english("on"), _read_on),
        (",", _read_comma),
    )
)
