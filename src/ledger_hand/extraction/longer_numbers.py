"""这个文件管一件事：查从原话抄出来的一个数，是不是一个更长、值不同的数的一部分。

查找片段时，片段不能把连着的数字从中间切开（passage_numbers.py）。
可是有的数不是连着的：core 读数的那段会读中间带空隙的数，
「9万 4900」是 94900，「1万 5000」是 15000，「100 万」是一百万。
抄成 "4900"、"5000" 或 "100" 并没有切开哪一串，却只是用户写的那个数的一部分。
这里直接让读数的那段当裁判，不用另外猜哪几块属于一起。

LongerNumbers 对一段原话的整理后文本建一次。
reaches_further 查其中一段是不是更长的、值不同的数的一部分。

这个文件不判断数的值对不对，那是 core 的事。
一条决定：读数的次数用完之后，每个问题都答「是」，宁可让这一格留空。
"""

from __future__ import annotations

from ledger_hand.core.numbers import Reading, Recognised, read_number
from ledger_hand.extraction.passage_numbers import NUMBER_CHARACTERS

WIDEST = 40
# 一段话最多读 10 万次，总共远不到一秒，比真实的话需要的多得多。
MAX_READINGS = 100_000

_GAP = " "
_MULTIPLIER_LETTERS = "kKwW"


def _may_stand_in_a_number(character: str) -> bool:
    return character.isdecimal() or character in NUMBER_CHARACTERS


class LongerNumbers:
    """这个类是一段话整理后文本的裁判，并记着到现在为止读过的结果。

    每个读过的结果都记下来，同一段不会读两遍。
    一段话最多读 MAX_READINGS 次，用完之后每个问题都答「是」，宁可留空。
    """

    def __init__(self, tidy: str) -> None:
        self._tidy = tidy
        self._readings: dict[tuple[str, tuple[str, ...]], Reading] = {}

    def reaches_further(self, start: int, end: int, allowed: tuple[str, ...]) -> bool:
        """这个方法查 tidy[start:end] 是不是更长的、值不同的数的一部分。

        先读这一段本身。读不出是数就不用判断，答否，后面的换算会说它哪里不对。
        读得出，就向左向右加宽，加宽的字符只能是数字、中文数字和位、点、逗号和空隙。
        右边还可以是紧跟在数后面的 k 和 w。每一个加宽后的段都读一遍。
        只要有一个读得出，而且值和这一段本身的值不同，就答是。
        只多了单位、量词或空隙、值不变的，不算：「3000」和「3000 个」。
        加宽最多到每边 WIDEST（40）个字符，因为读数的那段最多读 40 位有效数字。
        """
        own = self._read(start, end, allowed)
        if own is None:
            return True
        if not isinstance(own, Recognised):
            return False
        for wider_start in self._starts(start):
            for wider_end in self._ends(end):
                if (wider_start, wider_end) == (start, end):
                    continue
                wider = self._read(wider_start, wider_end, allowed)
                if wider is None:
                    return True
                if isinstance(wider, Recognised) and wider.value != own.value:
                    return True
        return False

    def _starts(self, start: int) -> list[int]:
        """这个方法列出加宽后的段可以从哪里开头：先是 start，再往左，近的在前。"""
        starts = [start]
        place = start
        while place > 0 and start - place < WIDEST:
            place -= 1
            character = self._tidy[place]
            if character == _GAP:
                continue
            if not _may_stand_in_a_number(character):
                break
            starts.append(place)
        return starts

    def _ends(self, end: int) -> list[int]:
        """这个方法列出加宽后的段可以在哪里结尾：先是 end，再往右，近的在前。"""
        ends = [end]
        place = end
        while place < len(self._tidy) and place - end < WIDEST:
            character = self._tidy[place]
            place += 1
            if character == _GAP:
                continue
            if not (_may_stand_in_a_number(character) or character in _MULTIPLIER_LETTERS):
                break
            ends.append(place)
        return ends

    def _read(self, start: int, end: int, allowed: tuple[str, ...]) -> Reading | None:
        """这个方法读一段并记下结果；读数的次数用完了就返回 None。"""
        key = (self._tidy[start:end], allowed)
        if key not in self._readings:
            if len(self._readings) >= MAX_READINGS:
                return None
            self._readings[key] = read_number(key[0], extra_units=allowed)
        return self._readings[key]
