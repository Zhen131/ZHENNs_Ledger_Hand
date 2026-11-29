"""这个文件管一件事：认出一段文字里写的每个数，说出它从哪开始、到哪结束。

两处要用它：抄出的片段不能把一个数从中间切开，没有买卖用上的数要提醒用户。
两处都宁可多认也不少认，所以这里的「数」是任何可能是数的一串字符（number_runs）。
它从阿拉伯数字或中文数字开头，后面接更多数字和中文的位（百千万亿）。
数字前后的「点」、夹在两个数字之间的点和逗号也算，末尾可以带紧挨数字的 k 或 w。
数字和中文数字挨着写的算一串。因为 core 会把有些混写读成一个数，比如「1千零5」。

这个文件不读数的值，那是 core 的事。文字进来时全角数字和字母已经变成普通写法。
一条决定：2026-11-28 产品负责人定，「一」只有紧跟数字、后面又接着某个词时才切开。
代价：「65000一直没动」「70一手」里的「一」留在数里，成交价留空，让用户再说一遍。
"""

from __future__ import annotations

import re
from collections.abc import Collection

# 量词用读数的那段自己的清单，「股」用资产表里股票的单位词。
# 这样各处对这几个词的看法一致。
from ledger_hand.core.ledger_table import SHARE_UNITS
from ledger_hand.core.numbers import ALTOGETHER, CHINESE_COUNTERS, Recognised, read_number

# 中文数字，包括支票上写的大写、二和三的繁体和口语写法，还有圆圈的零。
_CHINESE_DIGITS = "零〇○一二两兩俩倆三仨四五六七八九十壹贰貳叁參肆伍陆陸柒捌玖拾"
_CHINESE_PLACES = "百千万萬亿億佰仟"

_NUMBER = re.compile(
    rf"(?:\d|[{_CHINESE_DIGITS}])"
    rf"(?:\d|[{_CHINESE_DIGITS}{_CHINESE_PLACES}]"
    rf"|(?<=\d)[.,](?=\d)"
    rf"|[点點](?=\d|[{_CHINESE_DIGITS}]))*"
    r"(?:(?<=\d)[kKwW](?![A-Za-z]))?"
)

# 除了阿拉伯数字，所有能出现在数里面的字符：中文数字和位、两种写法的「点」、点和逗号。
NUMBER_CHARACTERS = _CHINESE_DIGITS + _CHINESE_PLACES + "点點.,"

_ONE = "一"
# 「一」紧跟在数字后面时，可以由它开头的词：量词（一个）、股（一股）、一共。
# 这张表放在这里，不放进读数的那段，这样读数的那段永远不会把「股」当量词。
_CHINESE_SHARE_UNITS = tuple(word for word in SHARE_UNITS if not word.isascii())
_WORDS_A_ONE_BEGINS = (*CHINESE_COUNTERS, *_CHINESE_SHARE_UNITS, ALTOGETHER)


def number_runs(text: str, full_width_commas: Collection[int] = ()) -> list[tuple[int, int]]:
    """这个函数列出每一串可能是数的字符，还没把开头一个词的「一」切开。

    full_width_commas 是 text 里那些整理前写成全角的逗号的位置。
    全角逗号是中文里两句话的分界，也有人拿它当千位分隔。
    所以从左往右一个一个地接，只在 core 能把两边读成一个有把握的数时才接。
    举例：「94，900」是一个数 94900；「63,000，1.5」和「3000，2」是两个数。
    代价：把全角逗号当小数点写的（「1，5」表示 1.5）会读成 1 和 5 两个数，这种写法很少见。
    """
    runs: list[tuple[int, int]] = []
    for match in _NUMBER.finditer(text):
        runs.extend(_cut_at_full_width_commas(text, *match.span(), full_width_commas))
    return runs


def number_spans(text: str, full_width_commas: Collection[int] = ()) -> list[tuple[int, int]]:
    """这个函数列出 text 里每个数从哪开始、到哪结束，按先后放。

    举例：「94,900」「1.2k」「8万」「两万三」「9点40」各是一个数；
    「9:40」和「2026-10-03」是好几个数。「一下」「十分」里的字也会被认出来。
    full_width_commas 和 number_runs 里的意思一样。
    """
    spans: list[tuple[int, int]] = []
    for start, end in number_runs(text, full_width_commas):
        if _ends_in_a_one_that_begins_a_word(text, start, end):
            spans.extend([(start, end - 1), (end - 1, end)])
        else:
            spans.append((start, end))
    return spans


def _ends_in_a_one_that_begins_a_word(text: str, start: int, end: int) -> bool:
    """这个函数查这一串是不是以「数字加一」结尾，而且后面紧跟一个由这个「一」开头的词。

    举例：「65000一共6500」「70一股」是；「65000一直」「30万一个」不是。
    「30万一个」保持一整个，因为 core 把「30万一」读成一个数。
    """
    return (
        end - start >= 2
        and text[end - 1] == _ONE
        and text[end - 2].isdecimal()
        and text.startswith(_WORDS_A_ONE_BEGINS, end)
    )


def _cut_at_full_width_commas(
    text: str, start: int, end: int, full_width_commas: Collection[int]
) -> list[tuple[int, int]]:
    """这个函数把 start 到 end 的这一串，在读数的那段接不上的每个全角逗号处切开。

    从左往右，只有 read_number 对接起来的文字有把握是一个数时，才跨过下一个全角逗号。
    """
    commas = sorted(place for place in full_width_commas if start < place < end)
    if not commas:
        return [(start, end)]
    parts: list[tuple[int, int]] = []
    begin = start
    for comma, next_end in zip(commas, [*commas[1:], end], strict=True):
        if isinstance(read_number(text[begin:next_end]), Recognised):
            continue
        parts.append((begin, comma))
        begin = comma + 1
    parts.append((begin, end))
    return parts
