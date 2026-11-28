"""How the assistant page writes a number: as given, or as the ledger shows its money.

Every figure the assistant page shows (a quantity, a price, a total, a fee,
a sum) is written here and nowhere else on that page, in one of two ways:

- ``shown``: the exact decimal it is handed, in full, with a comma between
  thousands and no exponent; it never rounds, drops a place or works
  anything out: ``Decimal("94900")`` is "94,900" and
  ``Decimal("0.00012345")`` is "0.00012345". ``read_back`` reads the shown
  text back into the decimal it came from, so a test can check that
  showing a number never changes it. What the user said, a quantity and a
  cash balance are shown so.
- ``money_shown``: money the ledger worked out by dividing (a holding's
  cost, a gain or loss), rounded as the ledger's own pages show money:
  ``Decimal("351.42325119992")`` is "351.42".

The Record page writes numbers its own way (``preview``), as the ledger
does, and is not changed by this.

Names defined here: ``MONEY_SIGNIFICANT_DIGITS``, ``MONEY_PLACES``,
``MONEY_MOST_PLACES``, ``shown``, ``read_back`` and ``money_shown``.
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.core.arithmetic import round_half_up, working_context

_THOUSANDS = ","

# The ledger's rules for showing money (its src/ui/formatLedgerNumber.ts,
# MONEY_FORMAT, lines 18 to 25, read on 2026-11-28): six significant digits,
# two places from 1 up, at most twelve places below 1.
MONEY_SIGNIFICANT_DIGITS = 6
MONEY_PLACES = 2
MONEY_MOST_PLACES = 12


def shown(value: Decimal) -> str:
    """``value`` written out in full, every place kept, with commas between thousands."""
    if not isinstance(value, Decimal):
        raise TypeError(f"a figure is shown from a Decimal, not {type(value).__name__}")
    return format(value, ",f")


def read_back(text: str) -> Decimal:
    """The decimal ``shown`` wrote as ``text``."""
    return Decimal(text.replace(_THOUSANDS, ""))


def money_shown(value: Decimal) -> str:
    """Money the ledger worked out, rounded half up as the ledger's pages show money.

    From 1 up (either sign), two places: 351.42325119992 is "351.42" and
    22239 is "22,239.00". Below 1, six significant digits, the zeros at the
    end left out but two places kept, at most twelve places: 0.123456789 is
    "0.123457", 0.5 is "0.50", 0.00000000001234 is "0.000000000012". What
    rounds to 0 is "0.00", with no sign, as the ledger shows it: -1E-13 is
    "0.00".

    Why: the product owner's walkthrough of 2026-11-27 saw a cost of
    "351.42325119992 USD" where the ledger's holdings page shows 351.42.
    Rounding works to 150 digits, so a value above about 1E+148 raises
    ``InvalidOperation``; the ledger holds at most 40 digits.
    """
    if not isinstance(value, Decimal):
        raise TypeError(f"money is shown from a Decimal, not {type(value).__name__}")
    places = MONEY_PLACES
    if not value.is_zero() and value.copy_abs() < 1:
        wanted = MONEY_SIGNIFICANT_DIGITS - 1 - value.adjusted()
        places = min(MONEY_MOST_PLACES, max(MONEY_PLACES, wanted))
    rounded = round_half_up(value, places)
    if rounded.is_zero():
        return "0.00"
    return format(round_half_up(rounded, _places_kept(rounded, places)), ",f")


def _places_kept(rounded: Decimal, places: int) -> int:
    """How many of ``places`` are left once the zeros at the end go, two at the least."""
    exponent = rounded.normalize(working_context()).as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError(f"money is a finite number, not {rounded}")
    return min(places, max(MONEY_PLACES, -exponent))
