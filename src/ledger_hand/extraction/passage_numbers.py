"""The numbers written in a text: where each one begins and ends.

``number_spans`` finds every number written in a text, in digits or in
Chinese number characters, and gives back where each one begins and ends.
Two things are built on it: a phrase copied from the passage may not cut a
number in two, and a number of the passage that no trade used is reported.

Both lean towards finding too much rather than too little, so a number here
is any run that could be one (``number_runs``):

- it begins with a decimal digit of any script, or with a Chinese digit
  (零 to 九, 十, 两 and the like, and their formal and traditional forms);
- it goes on with more of these, with the Chinese words for the places
  (百, 千, 万, 亿 and their other forms), with 点 when a digit follows, and
  with a point or a comma that stands between two decimal digits;
- it may end in a ``k`` or ``w`` written right after a decimal digit, when
  no letter follows, since "1.2k" and "3w" are one number each.

Digits and Chinese number characters that stand side by side belong to one
run, whatever they are: the number reader of the core reads some such
mixtures as one number ("1千零5" is 1005, "9万4" is 94000), so none is cut
apart on a guess.

One way of writing is known to be two things, and only that one is cut: a
run that ends in a decimal digit and then "一", where one of a closed list
of words begun by that "一" comes right after it, with no space between
(``_WORDS_A_ONE_BEGINS``). The list is the number reader's Chinese counters
(个, 枚, 颗 and their traditional forms), the 股 of the shares
(``ledger_table.SHARE_UNITS``) and the 共 of "一共" ("altogether").
"3000一个" is the number "3000" and then the "一" of "一个", and so are
"13.2一个", "150一枚", "3点5一个", "94900一个BTC", "70一股" and
"65000一共6500". A run that ends in a place before the "一" ("30万一个")
stays whole, because the number reader reads "30万一" as one number.

Why (the product owner's rule of 2026-11-28: only where 一 can only begin
the next word is it cut off): no one writes 651 as "65一", so a "一" right
after a digit is never one more place of that number. The list holds only
words that stand right after an amount in a trade; it does not grow with
each new sentence, and it holds no verbs.

The price of this rule: a "一" before any other word stays in the number.
"65000一直没动" and "70一手" (a 手 of A shares is 100 shares) leave the
price empty and the run "65000一" in the reminder, so the user says it
again. And a sentence that makes no sense may be cut: "卖了65000一共的BTC"
reads 65000 as the quantity with nothing in the reminder.

A test builds every short text out of a small set of digits, Chinese number
characters, places, points and words begun by "一", and checks that
wherever this cut lets a copied phrase through, the number reader reads no
longer stretch of the text around that phrase as one number.

A comma written full width ("，") is where Chinese writing ends one clause
and begins the next, and it is also used by some as a thousands separator.
The text arrives tidied, with that comma already turned into an ordinary
one, so the caller says where the full-width ones stood
(``full_width_commas``). A run is cut at a full-width comma unless the
number reader of the core reads the two sides together as one number it is
sure of: "94，900" is one number (94900), while "63,000，1.5" and "3000，2"
are two, because the reader is not sure what they are as one. The reader is
the only judge; nothing here guesses which side a comma belongs to. The parts
are joined from the left, one comma at a time, as long as the reader is
sure. The price of this rule: someone who writes the full-width comma as a
decimal mark ("1，5" for 1.5) gets two numbers, 1 and 5, the way the number
reader leaves "1,5" unsettled; in Chinese writing that use is rare. A comma
written half width is not affected: "3000,2" stays one run.

So "94,900", "1.2k", "8万", "两万三", "9点40" and "零点五" are one number
each; "9:40" and "2026-10-03" are several. Chinese number characters also
stand in words that are not numbers ("一下", "十分"); they are found all the
same.

The text is expected with full-width digits and letters already in their
ordinary forms. Nothing here reads a number's value; that is the core's job.

Names defined here: ``number_spans``, ``number_runs`` and
``NUMBER_CHARACTERS``.
"""

from __future__ import annotations

import re
from collections.abc import Collection

# The counters are the number reader's own list, and 股 is the shares' unit
# word of the asset table, so each place agrees on what these words are.
from ledger_hand.core.ledger_table import SHARE_UNITS
from ledger_hand.core.numbers import ALTOGETHER, CHINESE_COUNTERS, Recognised, read_number

# Chinese digits, including the formal forms written on cheques and the
# traditional and spoken forms of two and three, and the circle for zero.
_CHINESE_DIGITS = "零〇○一二两兩俩倆三仨四五六七八九十壹贰貳叁參肆伍陆陸柒捌玖拾"
_CHINESE_PLACES = "百千万萬亿億佰仟"

_NUMBER = re.compile(
    rf"(?:\d|[{_CHINESE_DIGITS}])"
    rf"(?:\d|[{_CHINESE_DIGITS}{_CHINESE_PLACES}]"
    rf"|(?<=\d)[.,](?=\d)"
    rf"|[点點](?=\d|[{_CHINESE_DIGITS}]))*"
    r"(?:(?<=\d)[kKwW](?![A-Za-z]))?"
)

# Every character other than a decimal digit that can stand inside a number:
# the Chinese digits and places, 点 in both its forms, the point and the comma.
NUMBER_CHARACTERS = _CHINESE_DIGITS + _CHINESE_PLACES + "点點.,"

_ONE = "一"
# The words a "一" begins when it stands right after a decimal digit: the
# counters (一个), the shares (一股) and "altogether" (一共). The list sits
# here, not in the number reader, so the reader never reads 股 as a counter.
_CHINESE_SHARE_UNITS = tuple(word for word in SHARE_UNITS if not word.isascii())
_WORDS_A_ONE_BEGINS = (*CHINESE_COUNTERS, *_CHINESE_SHARE_UNITS, ALTOGETHER)


def number_runs(text: str, full_width_commas: Collection[int] = ()) -> list[tuple[int, int]]:
    """Every run that could be a number, before a "一" that begins a word is cut off.

    ``full_width_commas`` are the places in ``text`` of the commas that were
    written full width before the text was tidied.
    """
    runs: list[tuple[int, int]] = []
    for match in _NUMBER.finditer(text):
        runs.extend(_cut_at_full_width_commas(text, *match.span(), full_width_commas))
    return runs


def number_spans(text: str, full_width_commas: Collection[int] = ()) -> list[tuple[int, int]]:
    """Where each number written in ``text`` begins and ends, in order.

    ``full_width_commas`` is as for ``number_runs``.
    """
    spans: list[tuple[int, int]] = []
    for start, end in number_runs(text, full_width_commas):
        if _ends_in_a_one_that_begins_a_word(text, start, end):
            spans.extend([(start, end - 1), (end - 1, end)])
        else:
            spans.append((start, end))
    return spans


def _ends_in_a_one_that_begins_a_word(text: str, start: int, end: int) -> bool:
    """Whether the run ends in a decimal digit, then "一", with a word it begins right after.

    "65000一共6500" and "70一股" do; "65000一直" and "30万一个" do not.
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
    """The run from ``start`` to ``end``, cut at each full-width comma the reader does not bridge.

    From the left, the number so far is joined across the next full-width
    comma only when ``read_number`` is sure of the joined text as one number.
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
