"""这个文件管一件事：核对模型抄出来的片段，是不是原话的一部分。

Passage 用用户打的原话建一次。find 查一个片段在不在原话里，在就交回 Piece，
不在就交回 PieceMiss 说明原因。find_number 查要当数用的片段，多一道检查。
比较前两边都先整理一遍。整理只抹平写法，不改字的意思。
全角半角互换，一串空白当一个空格，片段两头的空白不算。
别的一概不整理，大小写、标点、有没有空格都算数：原话写 BTC，片段写 btc 就不算。
片段不能把原话里的一个数从中间切开：94 不是 94,900 的一部分。
交回的 Piece 里是原话自己的字，不是模型抄的那份，所以进草稿的永远是用户原来写的。

这个文件不判断片段是什么意思，也不管数怎么认出来，那是 passage_numbers.py 的事。
一条决定：一个片段最多试 256 个位置，超了就当它切开了数，宁可留空。
"""

from __future__ import annotations

import bisect
import enum
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from ledger_hand.extraction.longer_numbers import LongerNumbers
from ledger_hand.extraction.passage_numbers import number_runs, number_spans

# 一个片段最多试 256 个位置。真话里一个片段在别的数里出现这么多次才落单，
# 几乎不会发生。（256 这个数是猜的，要核。）
MAX_PLACES_TRIED = 256

_FULL_WIDTH_COMMA = "\N{FULLWIDTH COMMA}"

# 不管出现在哪都算一句话结束的符号。半角逗号和句号由 ends_clause 自己判断，
# 因为它们也会出现在数字里，比如 "412.5" 和 "2,650"。
_CLAUSE_MARKS = frozenset("，。；;！!？?、\n")


def ends_clause(text: str, place: int) -> bool:
    """这个函数查 text 里 place 位置的字符，是不是一小句话的结尾。

    全角的逗号、句号、分号、问号、叹号、顿号和换行，到哪都算结尾。
    半角逗号夹在两个数字中间不算，比如 "2,650"。
    半角句号夹在两个数字中间不算，后面是空格或文末才算。
    举例："412.5" 里的点不算结尾，"Bought 1.5 MSFT. No fee" 里的点算。

    这是「判断一句话在哪结束」的唯一一条规矩，
    读「没有手续费」和数「没用上的数」都用它。
    """
    character = text[place]
    if character in _CLAUSE_MARKS:
        return True
    if character not in ",.":
        return False
    before = text[place - 1] if place > 0 else ""
    after = text[place + 1] if place + 1 < len(text) else ""
    if before.isdigit() and after.isdigit():
        return False
    return character == "," or not after or after.isspace()


class PieceMiss(enum.Enum):
    """这个类列出模型抄的片段为什么不是原话的一部分。"""

    NOT_IN_PASSAGE = "the phrase is not a piece of the passage"
    CUTS_A_NUMBER = "the phrase is in the passage only as part of a longer number"


@dataclass(frozen=True)
class Piece:
    """这个类是在原话里找到的一个片段。

    text 是原话在那个位置自己的字。numbers 是片段里写的数，整理后的样子，按先后放。
    start 和 end 是片段在原话里的起止位置。
    """

    text: str
    numbers: tuple[str, ...]
    start: int
    end: int


@dataclass(frozen=True)
class NumberPlace:
    """这个类是原话里写的一个数，和它的位置。

    written 是原话自己的写法，tidied 是整理后的写法。
    start 和 end 是它在原话里的起止位置，和 Piece 一样。
    举例：「买了０.１个BTC」里，这个数写的是 "０.１"，整理后是 "0.1"，位置从 2 到 5。
    """

    written: str
    tidied: str
    start: int
    end: int


def _width_pairs() -> Mapping[int, int]:
    """这个函数列出 Unicode 标明是别的宽度的同一个字符，和它对应的那个字符。"""
    pairs: dict[int, int] = {}
    for code in (0x3000, *range(0xFF00, 0xFFF0)):
        tag, _, target = unicodedata.decomposition(chr(code)).partition(" ")
        if tag in ("<wide>", "<narrow>") and target and " " not in target:
            pairs[code] = int(target, 16)
    return pairs


_OTHER_WIDTH = _width_pairs()


def _tidied(text: str) -> tuple[str, list[int]]:
    """这个函数整理 text，并记下整理后每个字符原来在第几位。

    整理就是全角半角互换，一串空白当一个空格。
    举例："ＢＴＣ  1" 整理成 "BTC 1"，前三个字符的原位置是 0、1、2。
    """
    characters: list[str] = []
    origins: list[int] = []
    in_gap = False
    for position, character in enumerate(text.translate(_OTHER_WIDTH)):
        if character.isspace():
            if not in_gap:
                characters.append(" ")
                origins.append(position)
            in_gap = True
            continue
        in_gap = False
        characters.append(character)
        origins.append(position)
    return "".join(characters), origins


def _inside(spans: list[tuple[int, int]], length: int) -> list[bool]:
    """这个函数标出每个两字之间的缝，是不是落在某一段 spans 的里面。"""
    inside = [False] * (length + 1)
    for start, end in spans:
        for place in range(start + 1, end):
            inside[place] = True
    return inside


class Passage:
    """这个类是用户打的原话，建好之后可以在里面查片段。"""

    def __init__(self, text: str) -> None:
        self.text = text
        self._tidy, self._origins = _tidied(text)
        # 整理会把全角逗号变成半角逗号，而它在哪决定一个数在哪结束。
        # 所以把这些位置记下来，找数和判断切不切数都用这同一份。
        commas = frozenset(
            place for place, origin in enumerate(self._origins) if text[origin] == _FULL_WIDTH_COMMA
        )
        self._numbers = number_spans(self._tidy, commas)
        self._number_starts = [start for start, _ in self._numbers]
        # 片段不能从可能是数的一串字符中间开头，也不能在数中间结尾。
        # 两条只在数后面跟着「3000一个」这种「一个多少钱」时不同。
        # 「3000」可以从「3000一个」里抄出来，「一」或「一个」不行。
        self._start_cuts = _inside(number_runs(self._tidy, commas), len(self._tidy))
        self._end_cuts = _inside(self._numbers, len(self._tidy))
        # resume[i] 是从第 i 位往后，第一个片段可以开头的位置。
        self._resume = list(range(len(self._tidy) + 1))
        for place in range(len(self._tidy) - 1, -1, -1):
            if self._start_cuts[place]:
                self._resume[place] = self._resume[place + 1]
        self._longer = LongerNumbers(self._tidy)
        self._found: dict[tuple[str, tuple[str, ...] | None], Piece | PieceMiss] = {}

    @property
    def number_places(self) -> tuple[NumberPlace, ...]:
        """这个方法列出原话里写的每个数，按先后放，带上写在哪。"""
        places: list[NumberPlace] = []
        for start, end in self._numbers:
            text_start, text_end = self._origins[start], self._origins[end - 1] + 1
            written = self.text[text_start:text_end]
            places.append(NumberPlace(written, self._tidy[start:end], text_start, text_end))
        return tuple(places)

    @property
    def numbers(self) -> tuple[tuple[str, str], ...]:
        """这个方法列出原话里写的每个数，按先后放，每个给出原来的写法和整理后的写法。"""
        return tuple((place.written, place.tidied) for place in self.number_places)

    def find(self, phrase: str) -> Piece | PieceMiss:
        """这个方法在原话里找 phrase 对应的那一段；找不到就说明为什么。

        只整理全角半角和空白，大小写、标点、有没有空格都照原样比。
        举例：原话写 "0.02 BTC"，片段 "0.02BTC" 找不到，答 NOT_IN_PASSAGE。
        片段也不能把原话里的数切开：94 不是 "94,900" 的一部分，答 CUTS_A_NUMBER。
        片段在原话里出现多次时，取第一处没切开数的位置。
        """
        return self._remembered(phrase, None)

    def find_number(self, phrase: str, allowed: tuple[str, ...] = ()) -> Piece | PieceMiss:
        """这个方法和 find 一样，只是给要当数用的片段，多检查一道。

        多这一道：片段不能是一个更长的数的一部分，数的读法照 core 来。
        举例：原话 "9万 4900"，"4900" 不算，因为 core 把它读成 94900。
        allowed 是后面换算时用的单位词，交给读数的那段，两边读法就一样。
        """
        return self._remembered(phrase, tuple(allowed))

    def _remembered(self, phrase: str, allowed: tuple[str, ...] | None) -> Piece | PieceMiss:
        key = (_tidied(phrase)[0].strip(" "), allowed)
        if key not in self._found:
            # 记下查过的结果：一个回答可能把同一个片段抄进很多行。
            self._found[key] = self._search(*key)
        return self._found[key]

    def _search(self, wanted: str, allowed: tuple[str, ...] | None) -> Piece | PieceMiss:
        if not wanted:
            return PieceMiss.NOT_IN_PASSAGE
        start = self._tidy.find(wanted)
        if start == -1:
            return PieceMiss.NOT_IN_PASSAGE
        for _ in range(MAX_PLACES_TRIED):
            end = start + len(wanted)
            if not (self._start_cuts[start] or self._end_cuts[end]) and (
                allowed is None or not self._longer.reaches_further(start, end, allowed)
            ):
                return self._piece(start, end)
            # 开头落在数中间的位置，跳到这个数的末尾再找。
            start = self._tidy.find(wanted, self._resume[start + 1])
            if start == -1:
                break
        return PieceMiss.CUTS_A_NUMBER

    def _piece(self, start: int, end: int) -> Piece:
        text_start, text_end = self._origins[start], self._origins[end - 1] + 1
        numbers: list[str] = []
        # 数是按先后排的，互不重叠，所以片段里的数从第一个起头的往后连着取。
        index = bisect.bisect_left(self._number_starts, start)
        while index < len(self._numbers) and self._numbers[index][1] <= end:
            number_start, number_end = self._numbers[index]
            numbers.append(self._tidy[number_start:number_end])
            index += 1
        return Piece(self.text[text_start:text_end], tuple(numbers), text_start, text_end)
