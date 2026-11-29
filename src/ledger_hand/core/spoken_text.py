"""这个文件管一件事：把用户说的原话，规整成程序后面好读的写法。

tidy_spoken 读一句原话和账本记买卖用的时区，返回 Tidied。
Tidied 里有原话、规整后的话，和改过的每一处（Change，按原话里的先后排）。
它只改数字和时间怎么写，不改它们是什么。
汉字数变阿拉伯数字（「两千五百八十」写成「2580」），时间里的年月日时分也一样。
分后面的秒、时间中间的「的」「呢」、和账本相同的时区说法，直接去掉。
每一处改动都先检查，检查不过就不改。拿不准的一律原样放过。
没有汉字的话原样返回，因为英文怎么读已经量过了。

这个文件不读时钟和设置，不管数字是干什么用的，也不改原话。
原话留在 Tidied.said 里，给那笔买卖自己的记录用。
2026-11-25 定：规整由程序做，不让模型做，免得数字和时间被模型读错改掉。
"""

from __future__ import annotations

import enum
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from ledger_hand.core.chinese import CHINESE_CHARACTER
from ledger_hand.core.numbers import Recognised, read_number, write_number
from ledger_hand.core.time_range import Period, read_period
from ledger_hand.core.time_wording import Refusal
from ledger_hand.core.timeparse import TimeRecognised, TimeRefused, read_time
from ledger_hand.core.zones import is_zone_name, zone_named

# 嘴上说的时区，和它指哪个时区。
# 多加一行就多认一种说法，别处不用改。
SPOKEN_ZONES: Mapping[str, str] = {
    "匈牙利时间": "Europe/Budapest",
    "布达佩斯时间": "Europe/Budapest",
    "北京时间": "Asia/Shanghai",
    "中国时间": "Asia/Shanghai",
}


class ChangeKind(enum.Enum):
    """这个枚举是对原话改动的种类：汉字数、小数、年、月日、钟点、秒、多余的词、时区。"""

    NUMBER = "a number said in number words, written in digits"
    MIXED_DECIMAL = "a decimal with number words after the point, written in digits"
    YEAR = "a year written in four digits"
    DATE = "a month or a day written in digits"
    CLOCK = "an hour or a minute written in digits"
    SECOND = "seconds dropped"
    FILLER = "a spoken word between two parts of a time dropped"
    ZONE = "a time zone said aloud, the one trades are recorded in, dropped"


@dataclass(frozen=True)
class Change:
    """这个类是一处改动：原话里从 start 到 end 的 said，改写成了 written。

    written 是空的，表示那几个字被去掉了。
    """

    kind: ChangeKind
    said: str
    written: str
    start: int
    end: int


@dataclass(frozen=True)
class Tidied:
    """这个类是规整的结果：原话 said、规整后的话 text，和每一处改动 changes。"""

    said: str
    text: str
    changes: tuple[Change, ...]

    @property
    def changed(self) -> bool:
        """这个方法回答：有没有改过什么。"""
        return bool(self.changes)


# 检查一个时间时，把「现在」设在这个时刻（2100 年底）。
# 设得很远，是为了让说的时间不被当成将来而拒绝。
# 也让没写年的日期，不因为今年的还没到而有歧义。
_CHECK_MOMENT = (2100, 12, 31, 23, 59)

_CHINESE = CHINESE_CHARACTER
_DIGIT_WORDS = "零一二三四五六七八九"
_DIGIT_VALUE = {word: value for value, word in enumerate(_DIGIT_WORDS)} | {"〇": 0, "两": 2}
_NUMBER_CHARACTERS = "零一二两三四五六七八九十百千万亿"
_SCALE_CHARACTERS = "百千万亿"
# 时间的某一部分前面不能是这些字，免得从一个数的中间开始。
# 比如「五百三十点二」里没有钟点。
_NOT_BEFORE_A_PART = f"0-9.:点〇{_NUMBER_CHARACTERS}"

_FILLERS = ("这个", "然后", "的", "呢")
_PUNCTUATION = "，,、。；;：:！!？?（）() \t"

_YEAR_WORDS = ("今年", "去年", "前年", "明年")
_MONTH_WORDS = ("这个月", "本月", "上个月", "上月", "下个月", "下月")
_DAY_WORDS = (
    "今天", "今日", "昨天", "昨日", "前天", "大前天", "明天", "明日", "后天", "大后天",
    "今早", "今晨", "今晚", "昨晚", "昨夜", "明早", "明晚",
)  # fmt: skip
_HALF_WORDS = (
    "凌晨", "早上", "早晨", "清晨", "早", "上午", "中午", "下午", "午后",
    "傍晚", "晚上", "晚间", "夜里", "夜晚", "晚", "半夜", "深夜", "午夜",
)  # fmt: skip


def _any_of(words: Sequence[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


_CLOCK_NUMBER = "[零一二两三四五六七八九十]{1,3}"
_MINUTE_NUMBER = f"[0-9]{{1,2}}|零[0-9]|[{_DIGIT_WORDS}十]{{1,3}}"
_PART_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("year", re.compile("(?P<number>[0-9]{4}|[〇零一二三四五六七八九]{4})年")),
    ("short_year", re.compile("(?P<number>[0-9]{2}|[〇零一二三四五六七八九]{2})年")),
    ("word", re.compile(_any_of((*_YEAR_WORDS, *_MONTH_WORDS, *_DAY_WORDS, *_HALF_WORDS)))),
    ("month", re.compile("(?P<number>[0-9]{1,2}|十[一二]|[一二三四五六七八九十])月")),
    (
        "day",
        re.compile(
            "(?P<number>[0-9]{1,2}|零[一二三四五六七八九]|三十一?"
            "|二十[一二三四五六七八九]?|十[一二三四五六七八九]?|[一二三四五六七八九])[号日]"
        ),
    ),
    (
        "word",
        re.compile("(?:上上个|上上|上个|上|这个|这|本|下个|下)?(?:星期|礼拜|周)[一二三四五六日天]"),
    ),
    (
        "clock",
        re.compile(
            f"(?P<hour>[0-9]{{1,2}}|{_CLOCK_NUMBER})(?P<mark>点钟|点|时)"
            f"(?:(?P<fixed>整|半|一刻|三刻)"
            f"|(?P<minute>{_MINUTE_NUMBER})(?:(?P<fen>分)(?:(?P<second>{_MINUTE_NUMBER})秒)?)?)?"
            "(?![0-9])"
        ),
    ),
    (
        "digital",
        re.compile("(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})(?P<second>:[0-9]{2})?(?![0-9])"),
    ),
)
# 只说了年或月、别的什么都没说的，当成一段时间来读。
_PERIOD_KINDS = frozenset({"year", "short_year", "month", "month_word", "year_word"})

_LATIN_ZONE = "(?:UTC|GMT|EST|EDT|PST|PDT|CST|CET|CEST)(?:\\s*[+-]\\s*[0-9]{1,2}(?::?[0-9]{2})?)?"
_ZONE_MARK_AFTER = re.compile(
    f"(?P<named>[一-鿿]{{1,4}}?时间)|[一-鿿]{{0,4}}?时区"
    f"|[东西][{_NUMBER_CHARACTERS}0-9]{{1,3}}区|(?i:{_LATIN_ZONE})(?![A-Za-z])"
)
_ZONE_MARK_BEFORE = re.compile(
    f"(?:(?P<named>时间)|时区|[东西][{_NUMBER_CHARACTERS}0-9]{{1,3}}区"
    f"|(?<![A-Za-z])(?i:{_LATIN_ZONE}))$"
)

# 多余的词后面还说了分或秒：这个时间比前面几部分走得更远。
_MINUTE_AFTER = re.compile(f"[0-9{_NUMBER_CHARACTERS}]+[分秒]")
# 句子里任何地方说到的时区：「时区」、东X区、西X区，或拉丁文的时区名。
_OTHER_ZONE_MARK = re.compile(
    f"时区|[东西][{_NUMBER_CHARACTERS}0-9]{{1,3}}区"
    "|(?<![A-Za-z])(?i:UTC|GMT|EST|EDT|PST|PDT|CST|CET|CEST|JST|HKT|SGT|KST|AEST|AEDT)"
    "(?![A-Za-z])"
)
# 账本的时区，说的时候地名和「时间」中间可以夹词（「匈牙利那边的时间」）。
_SAME_ZONE_BETWEEN = ("", "的", "那边的", "这边的")

# 数后面可以跟的单位。后面跟着这些单位的数是一个数量。
_UNITS = ("个", "股", "枚", "颗", "美金", "美元", "刀", "块", "欧", "欧元", "币", "份")
# 这些单位后面还可能接着说数量的零头（「二十块五」「十二个半」）。
_UNITS_WITH_CHANGE = (*_UNITS, "毛", "角", "分")
# 这些词后面是一笔钱：数里的「点」是小数点。
_MONEY_WORDS = (
    "均价", "价格", "成交价", "股价", "手续费", "成交额", "总额", "花了", "数量", "成交量",
)  # fmt: skip
_BETWEEN_MONEY_WORD_AND_NUMBER = "是在呢了为：: "
_ROUGHLY_BEFORE = ("大概", "大约", "约", "差不多", "将近")
_ROUGHLY_AFTER = ("多", "余", "来", "几", "左右")
# 里面有数字字，却不是一个数量的词。只靠读数字的话，还是会被当成数量读出来。
_NOT_AMOUNTS = ("十万火急", "一五一十", "千千万万", "万一", "千万")
# 数后面跟着这些字，说的是时间。要规整的是时间，不是那个数。
_TIME_CHARACTERS = "月日号时分秒"

_MIXED_DECIMAL = re.compile(
    f"(?<![0-9A-Za-z.])(?P<whole>[0-9]+)\\.(?P<fraction>[0-9]*[{_DIGIT_WORDS}]+)"
    f"(?![0-9.点{_NUMBER_CHARACTERS}])"
)
# 数后面一个单位，隔开空格后又接着说数量的零头（「二十块 五」「二十U五」）。
_UNIT_THEN_MORE = re.compile(
    " *(?P<unit>[A-Za-z]+|\\$|"
    + "|".join(sorted(_UNITS_WITH_CHANGE, key=len, reverse=True))
    + f") *(?P<more>[{_NUMBER_CHARACTERS}半]*)"
)
_SAID_NUMBER = re.compile(f"[{_NUMBER_CHARACTERS}点]+")


@dataclass(frozen=True)
class _Part:
    kind: str
    match: re.Match[str]

    @property
    def start(self) -> int:
        return self.match.start()

    @property
    def end(self) -> int:
        return self.match.end()


@dataclass(frozen=True)
class _Segment:
    """这个类是一个时间一部分接一部分说出来的那一串，加上中间多余的词。"""

    parts: tuple[_Part, ...]
    fillers: tuple[tuple[int, int], ...]

    @property
    def start(self) -> int:
        return self.parts[0].start

    @property
    def end(self) -> int:
        return self.parts[-1].end


def tidy_spoken(text: str, zone: str) -> Tidied:
    """这个函数把原话 text 规整一遍，给按 zone 这个时区记买卖的账本用。

    举例：「买了两千五百八十个ADA」→ 答「买了2580个ADA」。
    「今天晚上八点五分买了」→ 答「今天晚上8点05分买了」。
    「零九号八点十二分三十一秒」→ 答「9号8点12分」，秒被去掉。
    账本是 Europe/Budapest，「匈牙利时间昨天八点整」→ 答「昨天8点整」。
    句子里说了别的时区（「按北京时间算，今天八点五分」），里面的时间都不动。

    什么时候出错：zone 不是时区名字，是调用方写错了，抛 ValueError。
    """
    if not is_zone_name(zone):
        raise ValueError(f"not a time zone name: {zone!r}")
    if _CHINESE.search(text) is None:
        return Tidied(said=text, text=text, changes=())
    changes: list[Change] = []
    kept: list[tuple[int, int]] = []
    other_zone = _other_zone_said(text, zone)
    for segment in _segments(text):
        found, span = _time_changes(text, segment, zone)
        if other_zone:
            found = []
        changes.extend(found)
        kept.append(span)
    changes.extend(_number_changes(text, kept))
    changes.sort(key=lambda change: change.start)
    return Tidied(said=text, text=_applied(text, changes), changes=tuple(changes))


def _applied(text: str, changes: Sequence[Change]) -> str:
    """这个函数把每一处改动落到原话上，返回改完的话。改动之间不能重叠。"""
    pieces: list[str] = []
    position = 0
    for change in changes:
        if change.start < position:
            raise AssertionError("two changes overlap")  # pragma: no cover
        pieces.append(text[position : change.start])
        pieces.append(change.written)
        position = change.end
    pieces.append(text[position:])
    return "".join(pieces)


# --- 时间 ----------------------------------------------------------------


def _segments(text: str) -> list[_Segment]:
    """这个函数在原话里找出每一串确定是时间的话，一串里有一个或几个部分。"""
    segments: list[_Segment] = []
    position = 0
    while position < len(text):
        first = _part_at(text, position)
        if first is None:
            position += 1
            continue
        parts = [first]
        fillers: list[tuple[int, int]] = []
        while True:
            after, gap = _after_fillers(text, parts[-1].end)
            following = _part_at(text, after)
            if following is None:
                break
            parts.append(following)
            fillers.extend(gap)
        segment = _Segment(tuple(parts), tuple(fillers))
        if _is_a_time(segment):
            segments.append(segment)
        position = segment.end
    return segments


def _after_fillers(text: str, position: int) -> tuple[int, list[tuple[int, int]]]:
    """这个函数跳过 position 后面多余的词（「的」「呢」等），返回话接着往下的位置和跳过的那几段。"""
    gap: list[tuple[int, int]] = []
    while True:
        filler = next((word for word in _FILLERS if text.startswith(word, position)), None)
        if filler is None or _part_at(text, position) is not None:
            return position, gap
        gap.append((position, position + len(filler)))
        position += len(filler)


def _part_at(text: str, position: int) -> _Part | None:
    """这个函数返回从 position 开始的最长的一个时间部分，没有就返回 None。"""
    if position > 0 and re.match(f"[{_NOT_BEFORE_A_PART}]", text[position - 1]):
        return None
    best: _Part | None = None
    for kind, shape in _PART_SHAPES:
        match = shape.match(text, position)
        if match is None or (best is not None and match.end() <= best.end):
            continue
        if kind == "short_year" and not _month_follows(text, match.end()):
            continue
        if kind == "word" and match[0] in (*_YEAR_WORDS, *_MONTH_WORDS):
            kind = "year_word" if match[0] in _YEAR_WORDS else "month_word"
        best = _Part(kind, match)
    return best


def _month_follows(text: str, position: int) -> bool:
    """这个函数回答：position 后面（跳过多余的词）是不是紧跟着一个月。"""
    after, _gap = _after_fillers(text, position)
    following = _part_at(text, after)
    return following is not None and following.kind == "month"


def _is_a_time(segment: _Segment) -> bool:
    """这个函数回答：这一串肯定是时间吗？两个部分以上，或者只可能是钟点的一个部分。"""
    if len(segment.parts) > 1:
        return True
    part = segment.parts[0]
    if part.kind == "digital":
        return True
    if part.kind != "clock":
        return False
    match = part.match
    if match["fen"] is not None:
        # 「零点五分」可能是钱，「二十点五分钟」可能是一段时间：点后只有一个字就拿不准。
        return len(match["minute"]) > 1 or match["minute"] == "十"
    return match["mark"] != "时" and (match["fixed"] is not None or match["mark"] == "点钟")


def _time_changes(text: str, segment: _Segment, zone: str) -> tuple[list[Change], tuple[int, int]]:
    """这个函数算一个时间要做的改动，另外返回要让数字规整避开的那一段话。

    旁边说的时区不是账本的时区，这个时间原样放过。
    某一部分拿不准，或者改完整个时间读不通（_same_time），也原样放过，数字也不动。
    旁边说的是账本自己的时区，就把那个时区说法去掉。
    """
    before = _zone_before(text, segment.start)
    after = _zone_after(text, segment.end)
    start = before[1] if before is not None else segment.start
    end = after[2] if after is not None else segment.end
    span = (start, end)
    zones = [said for said in (before, after) if said is not None]
    if any(said[0] != zone for said in zones):
        return [], span
    if _goes_on_unsure(text, segment):
        return [], span
    changes = _part_changes(text, segment)
    if changes is None or not _same_time(text, segment, changes, zone):
        return [], span
    for _named, zone_start, zone_end in zones:
        changes.append(_zone_dropped(text, zone_start, zone_end))
    if not changes:
        return [], span
    return changes, span


def _goes_on_unsure(text: str, segment: _Segment) -> bool:
    """这个函数回答：这个时间是不是可能比各部分走得更远，或者其实是一段时间。

    「三点的五十分」按部分只到「三点」，多余的词后面的分钟会丢。
    「二十点十五分钟」说的是一段时间，不是钟点。两种都原样放过。
    """
    after, _gap = _after_fillers(text, segment.end)
    if _MINUTE_AFTER.match(text, after) is not None:
        return True
    return any(
        part.kind == "clock" and part.match["fen"] is not None and text.startswith("钟", part.end)
        for part in segment.parts
    )


def _other_zone_said(text: str, zone: str) -> bool:
    """这个函数回答：原话里任何地方，有没有说到 zone 以外的时区，或者可能是。

    有的话，这一句里所有的时间都原样放过。
    否则规整后模型可能抄下时间、丢掉时区，被当成 zone 的时间读，差几个小时。
    「时区」、东X区、西X区、拉丁文的时区名，一律算。
    每个「时间」也算，除非它是 SPOKEN_ZONES 说的 zone 自己（中间可夹「的」「那边的」「这边的」）。
    说买卖时间的「成交的时间是……」也原样放过，再追问。
    2026-11-25 定：除了账本自己的时区，一个都不放过去。
    """
    if _OTHER_ZONE_MARK.search(text) is not None:
        return True
    return any(not _the_same_zone(text, found.start(), zone) for found in re.finditer("时间", text))


def _the_same_zone(text: str, position: int, zone: str) -> bool:
    """这个函数回答：position 处的「时间」，是不是 zone 自己那个说法（SPOKEN_ZONES）的结尾。"""
    head = text[:position]
    for said, named in SPOKEN_ZONES.items():
        place = said.removesuffix("时间")
        if named == zone and head.endswith(tuple(place + way for way in _SAME_ZONE_BETWEEN)):
            return True
    return False


def _zone_before(text: str, position: int) -> tuple[str, int, int] | None:
    """这个函数找时间前面紧挨着说的时区。

    返回它指哪个时区（不认得的是空字符串）和它的位置。
    """
    end = position
    while end > 0:
        filler = next((word for word in _FILLERS if text.endswith(word, 0, end)), None)
        if filler is not None:
            end -= len(filler)
        elif text[end - 1] in _PUNCTUATION:
            end -= 1
        else:
            break
    head = text[:end]
    for said, named in SPOKEN_ZONES.items():
        if head.endswith(said):
            return named, end - len(said), _with_its_de(text, end)
    mark = _ZONE_MARK_BEFORE.search(head)
    if mark is None:
        return None
    if mark["named"] is not None:
        # 以「时间」结尾的词算不算时区，由整句话一起判断。
        return None
    start = mark.start() if mark["named"] is None else max(0, mark.start() - 4)
    return "", start, end


def _with_its_de(text: str, end: int) -> int:
    """这个函数返回时区说法的结尾位置，后面紧跟一个「的」的话把它也算进去。"""
    return end + 1 if text.startswith("的", end) else end


def _zone_after(text: str, position: int) -> tuple[str, int, int] | None:
    """这个函数找时间后面紧挨着说的时区。

    返回它指哪个时区（不认得的是空字符串）和它的位置。
    """
    start = position
    while start < len(text):
        filler = next((word for word in _FILLERS if text.startswith(word, start)), None)
        if filler is not None:
            start += len(filler)
        elif text[start] in _PUNCTUATION:
            start += 1
        else:
            break
    for said, named in SPOKEN_ZONES.items():
        if text.startswith(said, start):
            return named, start, start + len(said)
    mark = _ZONE_MARK_AFTER.match(text, start)
    if mark is None:
        return None
    if mark["named"] is not None:
        # 以「时间」结尾的词算不算时区，由整句话一起判断。
        return None
    return "", start, mark.end()


def _zone_dropped(text: str, start: int, end: int) -> Change:
    """这个函数返回去掉一个时区说法的改动。它旁边剩下的标点如果挨着另一个标点，一起去掉。"""
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    if after and after in _PUNCTUATION and (start == 0 or (before and before in _PUNCTUATION)):
        if start == 0:
            end += 1
        else:
            start -= 1
    return Change(ChangeKind.ZONE, text[start:end], "", start, end)


def _part_changes(text: str, segment: _Segment) -> list[Change] | None:
    """这个函数算一个时间各部分、和中间多余的词要做的改动，有一处拿不准就返回 None。"""
    changes: list[Change] = []
    for part in segment.parts:
        found = _changes_in(part)
        if found is None:
            return None
        changes.extend(found)
    for start, end in segment.fillers:
        changes.append(Change(ChangeKind.FILLER, text[start:end], "", start, end))
    changes.sort(key=lambda change: change.start)
    return changes


def _changes_in(part: _Part) -> list[Change] | None:
    """这个函数算时间的一个部分要做的改动。

    两位年份后面接着月的，补成四位（「二六年十月」→「2026年10月」）。
    汉字的月、日、钟点写成数字，已经是数字的不动，拿不准返回 None。
    """
    match = part.match
    if part.kind == "short_year":
        written = "20" + "".join(str(_DIGIT_VALUE.get(c, c)) for c in match["number"])
        return [_change(ChangeKind.YEAR, match, "number", written)]
    if part.kind == "year":
        return _written_out(ChangeKind.YEAR, match, "number", _year_digits(match["number"]))
    if part.kind in ("month", "day"):
        value = _small_number(match["number"])
        return None if value is None else _written_out(ChangeKind.DATE, match, "number", value)
    if part.kind == "clock":
        return _clock_changes(match)
    if part.kind == "digital" and match["second"] is not None:
        return [_change(ChangeKind.SECOND, match, "second", "")]
    return []


def _year_digits(said: str) -> str:
    return "".join(str(_DIGIT_VALUE.get(character, character)) for character in said)


def _written_out(
    kind: ChangeKind, match: re.Match[str], group: str, value: int | str
) -> list[Change]:
    """这个函数给用汉字说的那一组返回一处改动，已经是数字的不改，返回空。"""
    said = match[group]
    if said.isascii():
        return []
    return [_change(kind, match, group, str(value))]


def _change(kind: ChangeKind, match: re.Match[str], group: str, written: str) -> Change:
    return Change(kind, match[group], written, match.start(group), match.end(group))


def _clock_changes(match: re.Match[str]) -> list[Change] | None:
    """这个函数算钟点要做的改动：钟点和分写成数字，分不足两位补零，秒去掉。

    举例：「八点五分」→ 答「8点05分」。「十二分三十一秒」→ 答「12分」。
    没有「分」字、只有一个字的分钟（「三点五」）拿不准，返回 None。
    """
    changes: list[Change] = []
    if not match["hour"].isascii():
        hour = _small_number(match["hour"])
        if hour is None:
            return None
        changes.append(_change(ChangeKind.CLOCK, match, "hour", str(hour)))
    minute = match["minute"]
    if minute is not None and not minute.isascii():
        if match["fen"] is None and len(minute) < 2:
            # 「三点五」可能是 3:05，也可能是 3:50。这里不定，留给后面追问。
            return None
        value = _small_number(minute)
        if value is None:
            return None
        changes.append(_change(ChangeKind.CLOCK, match, "minute", f"{value:02d}"))
    if match["second"] is not None:
        changes.append(
            Change(
                ChangeKind.SECOND,
                match.string[match.start("second") : match.end()],
                "",
                match.start("second"),
                match.end(),
            )
        )
    return changes


def _small_number(said: str) -> int | None:
    """这个函数把 0 到 99 的数读成整数，汉字和数字都行，拿不准返回 None。

    举例：「零九」→ 答 9。「二十五」→ 答 25。「十」→ 答 10。
    """
    if said.isascii():
        return int(said) if said.isdigit() else None
    shape = re.fullmatch(
        "零?([一二两三四五六七八九零])|([二三四五六七八九]?)十([一二三四五六七八九]?)", said
    )
    if shape is None:
        return None
    if shape[1] is not None:
        value = _DIGIT_VALUE[shape[1]]
    else:
        value = 10 * (_DIGIT_VALUE[shape[2]] if shape[2] else 1)
        value += _DIGIT_VALUE[shape[3]] if shape[3] else 0
    # 凡是读数字（read_number）能读的，它读出的值必须和这里一样。
    reading = read_number(said.lstrip("零") or said)
    if isinstance(reading, Recognised) and reading.value != value:
        return None
    return value


def _same_time(text: str, segment: _Segment, changes: Sequence[Change], zone: str) -> bool:
    """这个函数把改完的时间整个读一遍，查它读不读得通，读出来和原话一样不一样。

    规整后的时间必须被 read_time 读成一个时间。
    只有年和月的，改用 read_period 读成一段时间。
    原话本来也能读成一个时间的，两边必须是同一个（精确到分）。
    原话本来读成多个时间的，要留着追问，规整不能替用户定。
    """
    if not changes:
        return True
    said = text[segment.start : segment.end]
    inside = [
        Change(c.kind, c.said, c.written, c.start - segment.start, c.end - segment.start)
        for c in changes
    ]
    tidied = _applied(said, inside)
    now = datetime(*_CHECK_MOMENT, tzinfo=zone_named(zone))
    if all(part.kind in _PERIOD_KINDS for part in segment.parts):
        period = read_period(tidied, now, zone)
        if not isinstance(period, Period):
            return False
        before = read_period(said, now, zone)
        return not isinstance(before, Period) or before == period
    reading = read_time(tidied, now, zone)
    if not isinstance(reading, TimeRecognised):
        return False
    before_reading = read_time(said, now, zone)
    if isinstance(before_reading, TimeRecognised):
        return _to_the_minute(before_reading.time.value) == _to_the_minute(reading.time.value)
    # 原话能读成多个时间的，要追问，规整不能替用户定下来。
    return isinstance(before_reading, TimeRefused) and (
        before_reading.reason is Refusal.UNKNOWN_WORDING
    )


def _to_the_minute(value: date) -> date:
    """这个函数去掉时刻的秒（因为规整会去掉秒），只有日期的原样返回。"""
    return value.replace(second=0) if isinstance(value, datetime) else value


# --- 数 ------------------------------------------------------------------


def _number_changes(text: str, kept: list[tuple[int, int]]) -> list[Change]:
    """这个函数算原话里汉字数要做的改动，已经归给时间的那几段（kept）不碰。"""
    changes: list[Change] = []
    for match in _MIXED_DECIMAL.finditer(text):
        if _inside(kept, match.start(), match.end()):
            continue
        kept.append((match.start(), match.end()))
        change = _mixed_decimal(text, match)
        if change is not None:
            changes.append(change)
    for match in _SAID_NUMBER.finditer(text):
        if _inside(kept, match.start(), match.end()):
            continue
        change = _said_number(text, match.start(), match.end(), kept)
        if change is not None:
            changes.append(change)
    return changes


def _inside(kept: Sequence[tuple[int, int]], start: int, end: int) -> bool:
    """这个函数回答：start 到 end 这段，和已经留出的哪一段有没有重叠。"""
    return any(start < kept_end and kept_start < end for kept_start, kept_end in kept)


def _mixed_decimal(text: str, match: re.Match[str]) -> Change | None:
    """这个函数把小数点后是汉字的小数，一个字对一个数字写出来。

    举例：「0.0000五四二三八」→ 答「0.000054238」。
    写出来再读，必须没有提醒、没有单位，否则不改，返回 None。
    小数最后一位是「一」的也不改，因为它可能是下一个词的开头。
    """
    fraction = match["fraction"]
    if fraction.endswith("一") or _left_alone(text, match.start(), match.end(), []):
        return None
    written = f"{match['whole']}.{''.join(str(_DIGIT_VALUE.get(c, c)) for c in fraction)}"
    reading = read_number(written)
    if not isinstance(reading, Recognised) or reading.cautions or reading.unit is not None:
        return None
    return Change(ChangeKind.MIXED_DECIMAL, match[0], written, match.start(), match.end())


def _said_number(text: str, start: int, end: int, kept: list[tuple[int, int]]) -> Change | None:
    """这个函数把一处汉字数写成阿拉伯数字，有一点拿不准就返回 None。

    举例：「两千五百八十」→ 答「2580」。
    放心的条件：read_number 读出来没有提醒、没有单位，写成数字再读回来值不变。
    这几种拿不准，都不改。
    单个字的数（「两个」）。末尾的「一」可能是下一个词的开头（「四百一股」）。
    点可能是钟点，也可能是小数点（「八点二五」）。
    """
    said = text[start:end]
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    if (before and before in "0123456789.") or (after and after in "0123456789."):
        return None
    if "点" in said:
        if not _is_decimal(text, start, end):
            return None
        if said.split("点")[1].endswith("一"):
            return None
    elif len(said) < 2 or _may_begin_next_word(said, after):
        return None
    if _left_alone(text, start, end, kept):
        return None
    if any(_within(text, start, end, word) for word in _NOT_AMOUNTS):
        return None
    reading = read_number(said)
    if not isinstance(reading, Recognised) or reading.cautions or reading.unit is not None:
        return None
    written = write_number(reading.value)
    again = read_number(written)
    if not isinstance(again, Recognised) or again.cautions or again.value != reading.value:
        return None  # pragma: no cover - digits always read back as written
    return Change(ChangeKind.NUMBER, said, written, start, end)


def _may_begin_next_word(said: str, after: str) -> bool:
    """这个函数回答：末尾的「一」是不是可能是下一个词的开头（「四百一股」「二十一个」）。"""
    if not said.endswith("一"):
        return False
    return not said[:-1].endswith(("十", "零")) or _CHINESE.fullmatch(after) is not None


def _is_decimal(text: str, start: int, end: int) -> bool:
    """这个函数回答：start 到 end 这段里唯一的「点」是不是肯定是小数点，不是钟点。

    条件有两条。点后全是数字字，整数部分不像钟点。
    还要至少有一个旁证。整数部分大于 24，或带百千万亿。
    或小数部分有 3 位以上。或后面跟着单位。或前面是管钱的词。
    """
    said = text[start:end]
    if said.count("点") != 1:
        return False
    whole, fraction = said.split("点")
    if not whole or not fraction or any(c not in _DIGIT_WORDS for c in fraction):
        return False
    point = start + len(whole)
    if _is_clock(text, start, end, point):
        return False
    whole_reading = read_number(whole)
    if not isinstance(whole_reading, Recognised):
        return False
    return (
        whole_reading.value > 24
        or any(c in _SCALE_CHARACTERS for c in whole)
        or len(fraction) >= 3
        or _unit_at(text, end) is not None
        or _after_money_word(text, start)
    )


def _is_clock(text: str, start: int, end: int, point: int) -> bool:
    """这个函数回答：这个「点」是不是钟点，看它前后有没有「分」「整」「半」「号」「上午」这类字。"""
    if text.startswith("分", end):
        return True
    if text.startswith(("整", "半", "一刻", "三刻", "钟"), point + 1):
        return True
    head = text[:start]
    while True:
        filler = next((word for word in _FILLERS if head.endswith(word)), None)
        if filler is None:
            break
        head = head[: -len(filler)]
    return head.endswith(("号", "日", *_HALF_WORDS))


def _unit_at(text: str, position: int, units: Sequence[str] = _UNITS) -> str | None:
    """这个函数返回 position 后面紧跟的单位，没有就返回 None。英文字母和 $ 也算单位。"""
    rest = text[position:].lstrip(" ")
    if rest[:1].isascii() and rest[:1].isalpha() or rest.startswith("$"):
        return rest[0]
    return next(
        (unit for unit in sorted(units, key=len, reverse=True) if rest.startswith(unit)), None
    )


def _after_money_word(text: str, start: int) -> bool:
    """这个函数回答：start 前面是不是紧挨着一个管钱的词（「成交价是」「花了」）。"""
    head = text[:start].rstrip(_BETWEEN_MONEY_WORD_AND_NUMBER)
    return head.endswith(_MONEY_WORDS)


def _within(text: str, start: int, end: int, word: str) -> bool:
    """这个函数回答：start 到 end 这段，是不是落在原话里某一处 word 的范围之内。"""
    found = text.find(word, max(0, end - len(word)))
    while found != -1 and found <= start:
        if found + len(word) >= end:
            return True
        found = text.find(word, found + 1)
    return False


def _left_alone(text: str, start: int, end: int, kept: list[tuple[int, int]]) -> bool:
    """这个函数回答：这个数要不要原样放过。

    这几种都原样放过。大概的数量（「大约」「多」「左右」）。
    占几分之几和百分之几的数。其实是时间的数。
    数后面接单位又接零头的（「二十块五」）。
    最后一种会把这一段记进 kept，不让后面再碰。
    """
    after = text[end:]
    if text[:start].endswith("分之") or after.startswith(("%", "％", "成")):
        return True
    if after[:1] and after[0] in _TIME_CHARACTERS:
        return True
    if after.startswith(_ROUGHLY_AFTER):
        return True
    for word in _ROUGHLY_BEFORE:
        if word in text[max(0, start - 3 - len(word)) : start]:
            return True
    unit = _UNIT_THEN_MORE.match(text, end)
    if unit is not None and (unit["more"] or unit["unit"] in ("毛", "角")):
        kept.append((start, unit.end()))
        return True
    return False
