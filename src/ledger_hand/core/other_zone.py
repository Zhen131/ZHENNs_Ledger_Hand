"""这个文件管一件事：看用户有没有说起账本时区以外的时区。说了，那格时间就能被打上标记。

买卖的时间永远按账本的时区（Setting.zone）写，程序从不换算。
用户说「按北京时间算，下午3点……」时，写下的时间可能差几个小时。
所以那一格标成可疑并告诉用户，不改动也不追问（flows/proposing.py、flows/record_words.py）。

这个文件不读时钟，要哪一年的时区名字由调用方传进来。
2026-11-27 复审时定：地名和「时间」之间最多隔 3 个字。
因为「按北京那边的时间」够得着。
隔 4 个字，没有标点时就会把「中国平安成交时间」里的股票名当成时区。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime

from ledger_hand.core.zones import zone_named

# 和「时间」「时区」连着说的地名，以及它指哪个时区。
# 多加一行就多认一个地名，别处不用改。
# SPOKEN_ZONES 里的每个地名这里都有，时区也一样（有测试守着）。
PLACE_ZONES: Mapping[str, str] = {
    "匈牙利": "Europe/Budapest",
    "布达佩斯": "Europe/Budapest",
    "北京": "Asia/Shanghai",  # 中国只有一个时区
    "中国": "Asia/Shanghai",
    "国内": "Asia/Shanghai",  # 中国人说「国内」指中国
    "大陆": "Asia/Shanghai",
    "上海": "Asia/Shanghai",
    "香港": "Asia/Hong_Kong",
    "台湾": "Asia/Taipei",
    "东京": "Asia/Tokyo",
    "日本": "Asia/Tokyo",
    "新加坡": "Asia/Singapore",
    "首尔": "Asia/Seoul",
    "韩国": "Asia/Seoul",
    "纽约": "America/New_York",
    "美国": "America/New_York",  # 美国按东部时区算
    "美东": "America/New_York",
    "美西": "America/Los_Angeles",
    "美国东部": "America/New_York",
    "美国西部": "America/Los_Angeles",
    "美股": "America/New_York",  # 美股的交易时间按纽约算
    "华尔街": "America/New_York",
    "伦敦": "Europe/London",
    "英国": "Europe/London",
    "悉尼": "Australia/Sydney",
    "澳洲": "Australia/Sydney",  # 澳洲按悉尼的时区算
    "迪拜": "Asia/Dubai",
    "Beijing": "Asia/Shanghai",
    "China": "Asia/Shanghai",
    "Shanghai": "Asia/Shanghai",
    "Hong Kong": "Asia/Hong_Kong",
    "Tokyo": "Asia/Tokyo",
    "Japan": "Asia/Tokyo",
    "Singapore": "Asia/Singapore",
    "Seoul": "Asia/Seoul",
    "New York": "America/New_York",
    "US": "America/New_York",  # 美国按东部时区算
    "Eastern": "America/New_York",  # 美国东部时间，按纽约算
    "Pacific": "America/Los_Angeles",  # 美国太平洋时间，按洛杉矶算
    "London": "Europe/London",
    "UK": "Europe/London",
    "Sydney": "Australia/Sydney",
    "Hungary": "Europe/Budapest",
    "Budapest": "Europe/Budapest",
}

# 地名和「时间」或「时区」之间最多隔几个字。
MOST_BETWEEN = 3

_LATIN_NAMES = "UTC|GMT|EST|EDT|PST|PDT|CST|CET|CEST|JST|HKT|SGT|KST|AEST|AEDT"
_LATIN_ZONE = re.compile(
    f"(?<![A-Za-z])(?i:(?P<name>{_LATIN_NAMES}))"
    "(?P<offset>\\s*[+-]\\s*[0-9]{1,2}(?::?[0-9]{2})?)?(?![A-Za-z])"
)
_EAST_WEST = re.compile("[东西][零〇一二两三四五六七八九十0-9]{1,3}区")
_ZONE_WORDS = re.compile("时区|当地时间")
# 结束一个小句的标点。小数点和冒号夹在两个数字中间时不算结束（0.1、15:00）。
_CLAUSE_END = re.compile("[，,。；;！!？?、（）()\\n]|(?<![0-9])[.:：]|[.:：](?![0-9])")
_DIGIT = re.compile("[0-9０-９]")


def own_zone_names(zone: str, year: int) -> frozenset[str]:
    """这个函数返回时区 zone 在 year 年 1 月和 7 月用的名字（冬天一个、夏天一个）。

    举例：Europe/Budapest 在 2026 年 → 答 CET 和 CEST。
    只有偏移的时区（"+08"）答的就是那串字，没有拉丁文名字能对上它。

    什么时候出错：zone 不是认的时区名字，抛 ValueError（zone_named 抛的）。
    """
    info = zone_named(zone)
    names = {datetime(year, month, 15, 12, tzinfo=info).tzname() for month in (1, 7)}
    return frozenset(name.upper() for name in names if name)


def other_zone_words(said: str, zone: str, own_names: frozenset[str]) -> str | None:
    """这个函数在原话 said 里找第一处说到别的时区的话，原样返回，找不到返回 None。

    said 是整理之前的原话。own_names 是 zone 自己的拉丁文名字（own_zone_names 给的）。
    不论在哪，找四种：
    1. PLACE_ZONES 里的地名，同一小句里后面跟「时间」或「时区」，
       中间最多 MOST_BETWEEN 个字、没有数字。英文是地名后面最多隔一个词再跟 time。
    2. 东X区、西X区。3. 拉丁文时区名（UTC+8、EST），账本自己时区的冬夏名字除外。
    4. 小句里没有账本时区的地名时，出现的「时区」或「当地时间」。

    举例：账本是 Europe/Budapest，"按北京时间算，下午3点买了0.1个ETH" → 答 "北京时间"。
    "按匈牙利时间算" → 答 None。"东八区" → 答 "东八区"。
    已知的漏洞：「成交时间是……」没有地名、「按国内算」没有「时间」，都找不到。
    """
    found: list[tuple[int, str]] = []
    for start, clause in _clauses(said):
        found.extend((start + at, words) for at, words in _in_clause(clause, zone))
    for match in _EAST_WEST.finditer(said):
        found.append((match.start(), match[0]))
    for match in _LATIN_ZONE.finditer(said):
        if match["offset"] is None and match["name"].upper() in own_names:
            continue
        found.append((match.start(), match[0]))
    if not found:
        return None
    return min(found, key=lambda one: one[0])[1]


def _clauses(said: str) -> list[tuple[int, str]]:
    """这个函数把 said 按标点切成小句，每句带上它在原话里从第几个字开始。"""
    clauses: list[tuple[int, str]] = []
    start = 0
    for mark in _CLAUSE_END.finditer(said):
        clauses.append((start, said[start : mark.start()]))
        start = mark.end()
    clauses.append((start, said[start:]))
    return clauses


def _in_clause(clause: str, zone: str) -> list[tuple[int, str]]:
    """这个函数在一个小句里找别的时区的说法，每处带上起点。

    找两样。一样是连着「时间」「时区」说的、不属于 zone 的地名。
    另一样是小句里没有 zone 的地名时，说的「时区」「当地时间」。
    """
    found: list[tuple[int, str]] = []
    own_place = False
    for place, named in sorted(PLACE_ZONES.items(), key=lambda row: -len(row[0])):
        for start in _places(clause, place):
            if named == zone:
                own_place = True
                continue
            end = _zone_word_after(clause, start + len(place), english=place.isascii())
            if end is not None:
                found.append((start, clause[start:end]))
    if not own_place:
        found.extend((match.start(), match[0]) for match in _ZONE_WORDS.finditer(clause))
    return found


def _places(clause: str, place: str) -> list[int]:
    """这个函数返回地名 place 在小句里每次出现的起点。英文地名必须是整个单词。

    两个字母的地名（US、UK）只认大写，
    所以 "give us time" 里的 us 不算，"USDT" 里的 US 也不算。
    """
    if not place.isascii():
        return [match.start() for match in re.finditer(re.escape(place), clause)]
    shape = f"(?<![A-Za-z]){re.escape(place)}(?![A-Za-z])"
    flags = re.IGNORECASE if len(place) > 2 else 0
    return [match.start() for match in re.finditer(shape, clause, flags)]


def _zone_word_after(clause: str, position: int, *, english: bool) -> int | None:
    """这个函数找地名后面的「时间」「时区」或 time，够近就返回它结束的位置，否则返回 None。"""
    if english:
        match = re.compile("(?:\\s+[A-Za-z]+)?\\s+time(?![A-Za-z])", re.IGNORECASE).match(
            clause, position
        )
        return match.end() if match is not None else None
    for gap in range(MOST_BETWEEN + 1):
        at = position + gap
        if _DIGIT.search(clause, position, at) is not None:
            return None
        if clause.startswith(("时间", "时区"), at):
            return at + 2
    return None
