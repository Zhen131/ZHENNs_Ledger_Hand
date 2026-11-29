"""这个文件管一件事：模型抄的时间，是不是从用户说的一段更长的时间里切出来的。

比如 "9月" 是 "把9月13号那笔BTC的时间改成…" 的一部分。
单看它盖住整个九月，查询就比用户要的宽，改或删会找到别的买卖。
做法是把抄的话在用户原话里向左右各伸长一些，每次伸长的读成时间。
读出的日子和抄的话自己读出的不同，就说明它是切出来的。

这个文件不管抄的话是不是用户说过的，那是 judging.py 的事。
一个决定：切出来的时间算错步（cut_misstep）。
2026-11-25 定：一次修改按 9 月 13 日的字，找到了 9 月 12 日的买卖。
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from datetime import datetime

from ledger_hand.assistant.judging import Misstep, MisstepKind
from ledger_hand.core.time_range import Period, read_period

# 抄的话向左右各伸长的最大字数。它要够得着区间的另一头，
# 比如「到10月15号」（7 个字）、" to October 15"（14 个字），
# 和区间前面的词，比如 "from "。
MOST_STRETCHED = 16


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _days(text: str, now: datetime, zone: str) -> tuple[object, object] | None:
    reading = read_period(text, now, zone)
    return (reading.first_day, reading.last_day) if isinstance(reading, Period) else None


def _inside(text: str, at: int) -> bool:
    """这个函数问 at 这个位置，是不是落在一串数字或一个拉丁字母词的中间。"""
    if at <= 0 or at >= len(text):
        return False
    before, after = text[at - 1], text[at]
    return (before.isdigit() and after.isdigit()) or (
        before.isascii() and after.isascii() and before.isalpha() and after.isalpha()
    )


def _cut_here(said: str, start: int, end: int, own: object, now: datetime, zone: str) -> bool:
    """这个函数问 said 里 start:end 这几个字，是不是从更长的时间里切出来的。

    伸长的两头不许落在数字串或词的中间："October 2026" 不会被读成 "October 2"。
    """
    for left in range(MOST_STRETCHED + 1):
        if start - left < 0:
            break
        if _inside(said, start - left):
            continue
        for right in range(MOST_STRETCHED + 1):
            if (left, right) == (0, 0):
                continue
            if end + right > len(said):
                break
            if _inside(said, end + right):
                continue
            days = _days(said[start - left : end + right], now, zone)
            if days is not None and days != own:
                return True
    return False


def _places(words: str, said: str) -> list[int]:
    """这个函数找出 words 在 said 里每一次开始的位置。"""
    places = []
    start = said.find(words)
    while start != -1:
        places.append(start)
        start = said.find(words, start + 1)
    return places


def is_cut(words: str, user_said: Sequence[str], now: datetime, zone: str) -> bool:
    """这个函数问时间 words 是不是从一段更长的时间里切出来的。

    只看它在用户刚说的那句话里的位置；那句话里没有，才看更早说的。
    它在每个被看的位置都是切出来的，才算切出来。

    举例：用户说「把9月13号那笔BTC的时间改成…」，words 是 "9月" → 答 True。
    举例：用户说「今年10月份」，words 是 "10月" → 答 False，伸长后还是同样的日子。
    """
    piece = _plain(words)
    if not piece or not user_said:
        return False
    own = _days(piece, now, zone)
    texts = [_plain(said) for said in user_said]
    now_text = texts[-1]
    looked = [(now_text, _places(piece, now_text))]
    if not looked[0][1]:
        looked = [(text, _places(piece, text)) for text in texts[:-1]]
    places = [(text, start) for text, starts in looked for start in starts]
    if not places:
        return False
    return all(_cut_here(text, start, start + len(piece), own, now, zone) for text, start in places)


def cut_misstep(words: str) -> Misstep:
    """这个函数返回切出来的时间算的那个错步，说法和别的「不是用户原话」的时间一样。"""
    return Misstep(
        kind=MisstepKind.NOT_COPIED,
        detail=(
            f"'period' is {words!r}, which is cut out of a longer time the user said. "
            "Call the same tool again now, with the user's whole time copied exactly as "
            "they wrote it, the day too; never shorten, convert or rewrite it."
        ),
    )
