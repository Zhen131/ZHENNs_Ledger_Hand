"""How a trade's cells are said to the user: the cells left empty, and a figure with its money.

Two things are said in many places: in the reply after a trade is sent
(``record_words``), on the assistant page's card for each trade and in its
table of the trades sent (``ui/assistant_trade_cards.py``,
``ui/assistant_tables.py``), and by the try-out script. Each place used to
spell them out itself; now each takes them from here, so they cannot drift
apart.

- ``cell_names`` says which cells, given by the ledger's own names for
  them (``occurredDate``, ``fee``, ``feeAssetId``, ...), as the ledger
  sends them back and as a card leaves them empty. Each is said in the
  words of the card's own line for it (``CELL_WORDS``): "fee" and
  "feeAssetId" are "the fee and the fee's money". A name not on the list,
  one the ledger may add later, is said as it is.
- ``with_money`` says a figure and the money it is in, either of which may
  be empty; ``EMPTY_CELL`` is the word for a cell with nothing in it, said
  once, never twice in a row ("none", not "none none").

The names themselves stay the ledger's wherever they are data: in what is
sent to the ledger, what it sends back, the marks and the records. Only
what is said to the user goes through here.

Neither reads anything but its arguments, and neither draws anything:
a figure comes in already written the way its caller writes figures.

Why: the same two pieces of wording were written five and three times over,
and the user saw the ledger's names and "none none" (the product owner's
walkthrough of 2026-11-27); the words for each cell were fixed by the
contract for that fix, 2026-11-28.

Names defined here: ``EMPTY_CELL``, ``CELL_WORDS``, ``cell_names`` and
``with_money``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

# The word for a cell with nothing in it.
EMPTY_CELL = "none"

# Each cell, by the ledger's name for it, in the words of the card's line for
# it: "the fee's money" is the money on the card's Fee line.
CELL_WORDS: Mapping[str, str] = MappingProxyType(
    {
        "occurredDate": "the day",
        "occurredTime": "the time of day",
        "occurredTimeZone": "the time zone",
        "type": "the side",
        "assetId": "the asset",
        "quantity": "the quantity",
        "price": "the price",
        "totalValue": "the total",
        "quoteAssetId": "the money used",
        "fee": "the fee",
        "feeAssetId": "the fee's money",
        "costRate": "the rate",
        "platform": "the platform",
        "note": "the note",
    }
)


def cell_names(names: Sequence[str]) -> str:
    """The cells named by the ledger's ``names``, said in one phrase, the last joined by "and".

    Example: ("fee", "feeAssetId") gives "the fee and the fee's money";
    ("occurredDate", "quantity", "fee") gives "the day, the quantity and
    the fee". A name not in ``CELL_WORDS`` is said as it is.
    """
    said = [CELL_WORDS.get(name, name) for name in names]
    if len(said) < 2:
        return "".join(said)
    return f"{', '.join(said[:-1])} and {said[-1]}"


def with_money(figure: str | None, money: str | None) -> str:
    """A figure and the money it is in, said together; ``None`` for either left empty.

    ``figure`` is the figure as its caller writes figures. Examples:
    "2,650" and "USDT" give "2,650 USDT"; nothing and nothing give "none";
    "1" and nothing give "1 (money: none)"; nothing and "USD" give
    "none (USD)".
    """
    if figure is None and not money:
        return EMPTY_CELL
    if figure is None:
        return f"{EMPTY_CELL} ({money})"
    if not money:
        return f"{figure} (money: {EMPTY_CELL})"
    return f"{figure} {money}"
