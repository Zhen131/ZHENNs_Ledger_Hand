"""The numbers left over: which numbers written in a passage no trade used.

``numbers_left_over`` takes every number written in the passage and the
numbers the trades used, and gives back, as the passage wrote them
and in its order, the numbers none of them accounts for. ``extractor`` puts
them in one issue, which the reply and the record page show as a reminder
that a trade may be missing.

The numbers are taken away by their writing, not by their place: each number
a trade used accounts for one number of the same writing in the passage, so
a number written twice needs two trades that used it.

It does not read any number's value, and it does not decide what counts as a
number: ``passage_numbers`` does. Which numbers a trade used is
``row_draft``'s: the numbers of its phrases, but none of a quantity, price
or total it could not read, since those are worked out from the other two
and would otherwise vanish without a word.

Names defined here: ``numbers_left_over``.
"""

from __future__ import annotations

import collections
from collections.abc import Iterable


def numbers_left_over(
    numbers: Iterable[tuple[str, str]], used: collections.Counter[str]
) -> tuple[str, ...]:
    """The passage's numbers, as written, that the trades did not use.

    ``numbers`` are the passage's numbers in order, each as written and
    tidied; ``used`` counts the tidied numbers the trades used. Example: the
    numbers "0.1", "一", "65000" with "0.1" and "65000" used leave "一".
    """
    unaccounted = collections.Counter(used)
    left: list[str] = []
    for written, tidied in numbers:
        if unaccounted[tidied] > 0:
            unaccounted[tidied] -= 1
        else:
            left.append(written)
    return tuple(left)
