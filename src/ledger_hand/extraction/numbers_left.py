"""The numbers left over: which numbers written in a passage no trade used.

``numbers_left_over`` takes the passage and the rows made from the model's
reply, and gives back, as the passage wrote them and in its order, the
numbers no row used. ``extractor`` puts them in one issue, which the reply
and the record page show as a reminder that a trade may be missing.

A "一" is first left out in two cases, and only in these, because there it
is no number the user said (``_not_a_number_said``):

1. The "一" of "一共" ("altogether"): a "一" written alone, with "共" right
   after it, not a space between. "一共花了6000" leaves out that "一".
2. The "一" of an "a piece" right beside the price of a trade whose quantity
   and price were both read: "，一个65000，" and "412.5美元一股，" said of a
   trade of 0.1 BTC at 65000 and of 1.5 shares at 412.5 leave it out. The
   "a piece" (``numbers.is_per_one``, with the asset table's own unit words
   as counters) read together with the price must give that price, by
   ``row_draft.read_price_cell``; and it must stand at the edge of a clause:
   nothing but spaces between it and a clause mark or the passage's start
   (before the price) or end (after it).

Every other "一" stays a number: "一股都没卖", "第一笔", "一半", "一 BTC",
"一个是65000" (a word between it and the price), "再买一个65000" (a verb
before it: it may be the quantity of another trade), and "一个65000" when
the trade's quantity was not read (the "一" may be that quantity). A "一"
inside a phrase a row copied is never left out either, read or not, but for
the "a piece" a price was read without ("一个65000" copied as the price).

Then the numbers are taken away by their writing, not by their place: each
number a trade used accounts for one number of the same writing in the
passage, so a number written twice needs two trades that used it.

It does not read any number's value except to compare a price, and it does
not decide what counts as a number: ``passage_numbers`` does. Which numbers
a trade used is ``row_draft``'s: the numbers of its phrases, but none of a
quantity, price or total it could not read, since those are worked out from
the other two and would otherwise vanish without a word.

Why: the product owner's rule of 2026-11-28: a "一" is left out of the
numbers not used only when it is not a number at all ("一共") or is the
"一" of "a piece" right beside a trade's price; better one reminder too
many than one number said and lost.

The price of this rule: "一股是69.75美金" and "落在一股81.13美金" keep their
"一" in the reminder, since a word stands between it and the price or before
it; no list of words that may stand there is kept.

Names defined here: ``numbers_left_over``.
"""

from __future__ import annotations

import collections
from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.core.numbers import Recognised, is_per_one
from ledger_hand.extraction.passage import NumberPlace, Passage, ends_clause
from ledger_hand.extraction.row_draft import PricePlace, RowDraft, read_price_cell

_ONE = "一"
_ALTOGETHER = "共"


def numbers_left_over(passage: Passage, rows: Sequence[RowDraft]) -> tuple[str, ...]:
    """The passage's numbers, as written, that none of ``rows`` used.

    Example: "买了0.1个BTC，一个65000，一共花了6000 USDT" with one row of
    0.1, 65000 and 6000 leaves nothing; with no row it leaves every number.
    """
    places = passage.number_places
    around = _Around(
        text=passage.text,
        held=tuple(span for row in rows for span in row.held),
        prices=tuple(
            row.price for row in rows if row.price is not None and row.draft.quantity is not None
        ),
        number_starts=frozenset(place.start for place in places),
    )
    unaccounted = collections.Counter(number for row in rows for number in row.numbers)
    left: list[str] = []
    for place in places:
        if _not_a_number_said(place, around):
            continue
        if unaccounted[place.tidied] > 0:
            unaccounted[place.tidied] -= 1
        else:
            left.append(place.written)
    return tuple(left)


@dataclass(frozen=True)
class _Around:
    """What a "一" is judged against: the passage's text, the stretches the rows' phrases
    stand in, the prices read of rows whose quantity was read too, and where numbers begin."""

    text: str
    held: tuple[tuple[int, int], ...]
    prices: tuple[PricePlace, ...]
    number_starts: frozenset[int]


def _not_a_number_said(place: NumberPlace, around: _Around) -> bool:
    """Whether ``place`` is the "一" of "一共", or of an "a piece" beside a read price."""
    if place.written != _ONE or place.tidied != _ONE:
        return False
    if any(start <= place.start < end for start, end in around.held):
        return False
    if around.text[place.end : place.end + 1] == _ALTOGETHER:
        return True
    return any(_beside(place.start, around, price) for price in around.prices)


def _beside(start: int, around: _Around, price: PricePlace) -> bool:
    """Whether an "a piece" begins at ``start`` and, read with ``price``, gives that price,
    at the edge of a clause.

    Example: in "买了0.1个BTC，一个65000，" the "一个" before the price 65000
    is; in "再买一个65000" it is not, "买" standing before it.
    """
    end = _per_one_end(start, around, price.counters)
    if end is None:
        return False
    text = around.text
    stretch = text[min(start, price.start) : max(end, price.end)].strip()
    reading = read_price_cell(stretch, price.units, price.counters).reading
    if not (isinstance(reading, Recognised) and reading.value == price.value):
        return False
    if start < price.start:
        before = len(text[:start].rstrip()) - 1
        return before < 0 or ends_clause(text, before)
    after = len(text) - len(text[end:].lstrip())
    return after == len(text) or ends_clause(text, after)


def _per_one_end(start: int, around: _Around, counters: tuple[str, ...]) -> int | None:
    """The shortest end of an "a piece" that begins at ``start``, or ``None``.

    An "a piece" is "一", spaces, then one counter, which holds no space and
    no number; so the ends tried stop at the first space after the counter
    begins, at a clause mark, and where the next number begins.
    """
    text = around.text
    word = len(text) - len(text[start + 1 :].lstrip())
    for end in range(word + 1, len(text) + 1):
        last = end - 1
        if text[last].isspace() or ends_clause(text, last) or last in around.number_starts:
            return None
        if is_per_one(text[start:end], counters):
            return end
    return None
