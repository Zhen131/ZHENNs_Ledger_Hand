"""How a trade's cells are said to the user: the cells left empty, and a figure with its money.

Two things are said in many places: in the reply after a trade is sent
(``record_words``), on the assistant page's card for each trade and in its
table of the trades sent (``ui/assistant_trade_cards.py``,
``ui/assistant_tables.py``), and by the try-out script. Each place used to
spell them out itself; now each takes them from here, so they cannot drift
apart.

- ``cell_names`` says which cells, given by the ledger's own names for
  them (``occurredDate``, ``fee``, ``feeAssetId``, ...), as the ledger
  sends them back and as a card leaves them empty.
- ``with_money`` says a figure and the money it is in, either of which may
  be empty; ``EMPTY_CELL`` is the word for a cell with nothing in it.

Neither reads anything but its arguments, and neither draws anything:
a figure comes in already written the way its caller writes figures.

Why: the same two pieces of wording were written five and three times over,
and the user saw the ledger's names and "none none" (the product owner's
walkthrough of 2026-11-27); one place makes one fix reach every page.

Names defined here: ``EMPTY_CELL``, ``cell_names`` and ``with_money``.
"""

from __future__ import annotations

from collections.abc import Sequence

# The word for a cell with nothing in it.
EMPTY_CELL = "none"


def cell_names(names: Sequence[str]) -> str:
    """The cells named by the ledger's ``names``, said in one phrase.

    Example: ("fee", "feeAssetId") gives "fee, feeAssetId".
    """
    return ", ".join(names)


def with_money(figure: str | None, money: str | None) -> str:
    """A figure and the money it is in, said together; ``None`` for either left empty.

    ``figure`` is the figure as its caller writes figures. Example: "2,650"
    and "USDT" give "2,650 USDT"; nothing and nothing give "none none".
    """
    return f"{figure if figure is not None else EMPTY_CELL} {money or EMPTY_CELL}"
