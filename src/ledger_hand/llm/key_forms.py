"""这个文件在一段文字里找出密钥的位置，不管服务器把它换成了哪种写法。

服务器回话时，不一定把密钥原样写回。
它可能写进 JSON 字符串，或写成 \\uXXXX，或在网址里变成 %XX，或在 HTML 里变成实体。
这个文件找出这些位置，交给 error_text.py 去藏。

找法：先按原样找一遍。再按 WAYS 里每一种写法，从左到右只读一遍。
每一遍把连续的反斜杠读成「没有」，把这一种转义读成它代表的字符。
去掉密钥自己的反斜杠后，在读出来的文字里普通查找，再把位置对回原文。
文字里没有这一种转义的开头，这一遍就不跑。所以时间只随文字长度增长。

代价：密钥自己的反斜杠不参与比较，多几个或少几个也会被藏。
同一个密钥里混着两种转义，不找。所有取舍都偏向「多藏一点」。
这个文件只找位置，不改文字。没有特别的决定。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

_BACKSLASH = "\\"
_NAMED = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
_LARGEST_CHARACTER = 0x10FFFF


@dataclass(frozen=True)
class Way:
    """这个类描述一种写法：它把哪些字符写成什么形状，以及怎么读回来。

    starts 里至少有一个出现在文字里，这种写法才值得读。
    read 给出一个单位代表的字符：反斜杠读成空，代表不了字符的就原样读。
    """

    name: str
    starts: tuple[str, ...]
    units: re.Pattern[str]
    read: Callable[[re.Match[str]], str]


def _backslash_or(character: str) -> str:
    """这个函数把一个字符按一遍读法读出来：反斜杠不要，和密钥自己的一样。"""
    return "" if character == _BACKSLASH else character


def _read_escaped(_unit: re.Match[str]) -> str:
    return ""


def _read_json(unit: re.Match[str]) -> str:
    code = unit.group(1)
    return "" if code is None else _backslash_or(chr(int(code, 16)))


def _read_percent(unit: re.Match[str]) -> str:
    code = unit.group(1)
    if code is None:
        return ""
    value = int(code, 16)
    # 大于 127 的字节是更长字符的一部分，密钥里没有这种字符。
    return unit.group(0) if value > 0x7F else _backslash_or(chr(value))


def _read_html(unit: re.Match[str]) -> str:
    named, decimal, hexadecimal = unit.group(1, 2, 3)
    if named is not None:
        return _NAMED[named]
    if decimal is None and hexadecimal is None:
        return ""
    value = int(decimal, 10) if decimal is not None else int(hexadecimal, 16)
    return unit.group(0) if value > _LARGEST_CHARACTER else _backslash_or(chr(value))


# 每个模式把一串反斜杠整段吃掉，所以不会从串中间重新试。
# 其他单位的最长长度都是固定的。
WAYS = (
    Way("escaped", (_BACKSLASH,), re.compile(r"\\+"), _read_escaped),
    Way("json", ("\\u", "\\U"), re.compile(r"\\+(?:[uU]([0-9a-fA-F]{4}))?"), _read_json),
    Way("percent", ("%",), re.compile(r"\\+|%([0-9a-fA-F]{2})"), _read_percent),
    Way(
        "html",
        ("&",),
        re.compile(r"\\+|&(?:(amp|lt|gt|quot|apos)|#([0-9]{1,7})|#[xX]([0-9a-fA-F]{1,6}));"),
        _read_html,
    ),
)


def key_spans(text: str, key: str) -> list[tuple[int, int]]:
    """这个函数找出文字里所有是密钥的位置，按顺序、重叠的合在一起。

    位置用一对下标表示。key 是空的就返回空列表。
    """
    if not key:
        return []
    spans = list(_as_sent(text, key))
    if key.replace(_BACKSLASH, ""):
        for way in WAYS:
            if any(start in text for start in way.starts):
                spans += _written(text, way, key)
    return _merged(spans)


def _as_sent(text: str, key: str) -> Iterator[tuple[int, int]]:
    at = text.find(key)
    while at != -1:
        yield at, at + len(key)
        at = text.find(key, at + len(key))


def _written(text: str, way: Way, key: str) -> list[tuple[int, int]]:
    """这个函数找出文字里按 way 的读法读成密钥（去掉反斜杠）的位置。"""
    wanted = key.replace(_BACKSLASH, "")
    # 密钥以反斜杠结尾时，后面读成「没有」的单位也一起算进去。
    ends_in_backslash = key.endswith(_BACKSLASH)
    read = way.units.sub(way.read, text)
    found = list(_as_sent(read, wanted))
    if not found:
        return []
    last = len(wanted) - 1
    needed: set[int] = set()
    for start, _ in found:
        needed.update({start, start + last})
        if start > 0:
            needed.add(start - 1)
        if ends_in_backslash and start + last + 1 < len(read):
            needed.add(start + last + 1)
    places = _places(text, way, sorted(needed))
    spans = []
    for start, _ in found:
        end = start + last
        # 密钥前面的反斜杠也算进去，起点取前一个单位的结尾。
        begin = places[start - 1][1] if start > 0 else 0
        if not ends_in_backslash:
            finish = places[end][1]
        else:
            finish = places[end + 1][0] if end + 1 < len(read) else len(text)
        spans.append((begin, finish))
    return spans


def _places(text: str, way: Way, indices: list[int]) -> dict[int, tuple[int, int]]:
    """这个函数对读出来的每个下标，给出它在原文里来自哪一段。"""
    places: dict[int, tuple[int, int]] = {}
    pending = iter(indices)
    want = next(pending, None)
    count = 0
    after = 0
    for unit in way.units.finditer(text):
        if want is None:
            break
        want, count = _copied(places, pending, want, count, after, unit.start())
        character = way.read(unit)
        if character == unit.group(0):
            want, count = _copied(places, pending, want, count, unit.start(), unit.end())
        else:
            while want is not None and want < count + len(character):
                places[want] = (unit.start(), unit.end())
                want = next(pending, None)
            count += len(character)
        after = unit.end()
    _copied(places, pending, want, count, after, len(text))
    return places


def _copied(
    places: dict[int, tuple[int, int]],
    pending: Iterator[int],
    want: int | None,
    count: int,
    begin: int,
    end: int,
) -> tuple[int | None, int]:
    """这个函数给落在「原样读」那一段里的下标定位。"""
    while want is not None and want < count + (end - begin):
        offset = begin + (want - count)
        places[want] = (offset, offset + 1)
        want = next(pending, None)
    return want, count + (end - begin)


def _merged(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for begin, end in sorted(spans):
        if merged and begin < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((begin, end))
    return merged
