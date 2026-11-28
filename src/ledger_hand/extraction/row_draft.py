"""One row of the model's table becomes one draft, with the issues it raised.

``draft_from_row`` takes a row as the model wrote it and the surroundings
every row shares (the passage, the asset table, the current moment and
the zone), and gives back a ``RowDraft``: the draft, its issues, and the numbers
of the passage it used.

A number of the passage is used by a row when it stands in one of the row's
phrases, with one exception: a quantity, price or total phrase that is not
read as a number uses none of its numbers. Such a field is worked out from
the other two later ("1,5 个 ETH" left empty, the quantity becomes total ÷
price), so the numbers the user said there would otherwise vanish without a
word; left unused, they are named in the reminder of the numbers no trade
used. The fee is not among them: an unread fee stays empty and is named as
empty, and "零手续费" copied into it is read as no fee when the trade is
recorded, so naming its "零" would be a wrong reminder (decided by the
session that hands out the work, 2026-11-28).

Each copied field goes through the same steps:

1. The phrase must be a piece of the passage (``passage``). If it is not,
   the field stays empty and an issue says why. Otherwise the piece, which
   is the passage's own text, is what goes on. A phrase for quantity, price,
   total or fee must in addition not be part of a longer number of another
   value as the number reader reads the passage (``Passage.find_number``),
   and the reader is given the same unit words there as in step 2.
2. The piece is turned into a value with the core's rules:

   - the coin is looked up in the asset table; an asset the table knows goes
     in by its symbol, any other as its name in capitals, a candidate symbol
     that the check of a draft will ask the user to confirm or will refuse;
   - quantity, price, total and fee are read by ``read_number``, which is
     told that the trade's own coin and fee coin, as copied, may stand as a
     unit, and so may the asset table's own unit words ("股"); nothing else
     is allowed. The price alone is read by ``read_price_cell``, see below;
   - the time is read by ``read_time`` with the moment and zone handed in;
   - the pricing currency, the fee's currency, the platform and the opinion
     go in as written.

   A number or time that comes back unsure, unknown, ambiguous, in the
   future or not existing leaves the field empty, with the core's reason in
   an issue. One that comes back with a caution keeps its value, and the
   caution becomes an issue. Two candidate times leave the field empty and
   both go into the issue.
3. A unit that stood with a number is used like this. On the price or the
   total it names the pricing currency: when that field is empty, the unit's
   currency word fills it; when it is not, a unit naming another currency is
   an issue. On the fee it does the same for the fee's currency. On the
   quantity it never goes into the draft, and a unit naming anything other
   than the trade's coin is an issue. A unit naming more than one currency
   is not used, and says so. The unit is the user's own writing, which is
   why using it fills nothing in that the user did not say.

The side is chosen by the model from three words and is taken as it is. The
original text of every draft is the whole passage, unchanged.

Nothing is guessed: a field that none of the above fills stays empty.

With a table made from the ledger's list, when the total's unit names one
money, the one word for money of the price's, the total's and the fee's
units is kept beside the draft (``RowDraft.moneys``, a ``MoneysSaid``), as
written, so that the recording flow can tell a trade paid in one money for
an asset priced in another ("花了128欧元买了2股KO，一股69.5美元"). Nothing
else of the draft or its issues changes for it.

The price is the price of one, and is often said with "a piece" before or
after it: "一个65000", "412.5美元一股", "2650 USDT一个", "412.5 USD each".
``read_price_cell`` takes one "a piece" off either end
(``numbers.per_one_readings``, the asset table's own unit words, "股" and
"share", counting as counters, but no money and no asset's name) and reads
the rest; with no "a piece" it reads the whole, as ``read_number`` does.
When the cell can be read two ways that give different values, it is read
neither way: "30万一个" may be 300000 a piece, or the 301000 ``read_number``
makes of it, and "十一个" may be 10 a piece, or a quantity of 11 copied into
the wrong cell; the price stays empty and its numbers are named as left
over. A cell that is no more than "a piece", or "a piece" and something
else ("一个", "一个ETH"), is not a price. The "一" of an "a piece" taken
off is not used by the row, unless it is part of the number the price was
read from ("六万五一个"): see ``numbers_left``, which tells whether it is
any number at all. (Decided by the session that hands out the work,
2026-11-28: the program does not choose for the user between two readings,
and would rather name a number than record one silently.)

Names defined here: ``draft_from_row``, ``read_price_cell``, ``RowDraft``,
``CellReading``, ``PricePlace`` and ``Surroundings``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.numbers import (
    Doubt,
    NotANumber,
    Reading,
    Recognised,
    Unsure,
    per_one_readings,
    read_number,
)
from ledger_hand.core.timeparse import TimeRecognised, TwoCandidates, read_time
from ledger_hand.core.trade import MoneysSaid, OccurredTime, TradeDraft
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss
from ledger_hand.extraction.reply_parser import ReplyRow
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.row_moneys import says_vague_money, settle_moneys
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity

_MISSES = {
    PieceMiss.NOT_IN_PASSAGE: IssueKind.NOT_IN_PASSAGE,
    PieceMiss.CUTS_A_NUMBER: IssueKind.CUTS_A_NUMBER,
}
_NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
# The number fields whose numbers count as used only when the field is read.
_USED_WHEN_READ = (Field.QUANTITY, Field.PRICE, Field.TOTAL)


@dataclass(frozen=True)
class Surroundings:
    """What every row of one reply is read against."""

    passage: Passage
    assets: AssetTable
    now: datetime
    zone: str


@dataclass(frozen=True)
class CellReading:
    """How one number cell was read: the reading, and where in the cell the number read stands.

    ``start`` and ``end`` cover the whole cell, unless an "a piece" was
    taken off a price to read it: then they cover the rest only. Example:
    the price "一个65000" is 65000, read from 2 to 7.
    """

    reading: Reading
    start: int
    end: int


@dataclass(frozen=True)
class PricePlace:
    """Where a row's price was read from in the passage, its value, and how it was read.

    ``start`` and ``end`` say where the number of the price stands in the
    passage's own text, any "a piece" taken off left out. ``units`` are the
    unit words and ``counters`` the counters the price was read with, so
    that another stretch of the passage can be read the same way.
    """

    start: int
    end: int
    value: Decimal
    units: tuple[str, ...]
    counters: tuple[str, ...]


@dataclass(frozen=True)
class RowDraft:
    """A draft made from one row, its issues, and the passage's numbers it used.

    ``numbers`` are the tidied numbers of the row's phrases, leaving out
    those of a quantity, price or total that was not read ("1,5 个 ETH" as
    the quantity uses no "1,5"), and the "一" of an "a piece" taken off a
    price when it stands as a number of its own ("一个65000" uses only
    "65000"). ``price`` says where the price was read from, when it was.
    ``held`` are the stretches of the passage the row's phrases stand in,
    read or not, a price's "a piece" taken off left out: a "一" inside one
    is never taken for anything but a number of this row's.
    """

    draft: TradeDraft
    issues: tuple[Issue, ...]
    numbers: tuple[str, ...]
    moneys: MoneysSaid | None = None
    price: PricePlace | None = None
    held: tuple[tuple[int, int], ...] = ()


@dataclass
class _Row:
    """The work in progress on one row."""

    position: int
    around: Surroundings
    texts: dict[Field, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    def note(self, kind: IssueKind, at: Field | None = None, **details: object) -> None:
        self.issues.append(Issue(kind=kind, draft=self.position, field=at, **details))  # type: ignore[arg-type]


def draft_from_row(row: ReplyRow, position: int, around: Surroundings) -> RowDraft:
    """The draft that ``row`` makes, as the draft at ``position``."""
    work = _Row(position, around)
    pieces = _pieces(row.cells, work)
    work.texts = {name: piece.text for name, piece in pieces.items()}
    allowed = _allowed_words(work.texts)
    units = _read_units(allowed, around.assets)
    counters = tuple(around.assets.extra_units)
    cells = _read_cells(work.texts, units, counters)
    said = _units_said(cells)
    vague = says_vague_money(said, work.texts, around.assets, allowed)
    amounts: dict[Field, Decimal | None] = {}
    for name in _NUMBER_FIELDS:
        amounts[name], unit = _number(name, work, cells.get(name))
        if unit is not None and (not vague or name is Field.QUANTITY):
            _use_unit(name, unit, work, allowed)
    if vague:
        for kind, at, phrase in settle_moneys(said, work.texts, around.assets, allowed):
            work.note(kind, at, phrase=phrase)
    draft = TradeDraft(
        side=row.side,
        coin=_coin(work.texts.get(Field.COIN), around.assets),
        quantity=amounts[Field.QUANTITY],
        price=amounts[Field.PRICE],
        total=amounts[Field.TOTAL],
        quote=work.texts.get(Field.PRICE_CURRENCY),
        fee=amounts[Field.FEE],
        fee_coin=work.texts.get(Field.FEE_CURRENCY),
        occurred=_time(work),
        platform=work.texts.get(Field.PLATFORM),
        note=work.texts.get(Field.OPINION),
        raw_text=around.passage.text,
    )
    held = {name: _held(piece, cells.get(name)) for name, piece in pieces.items()}
    numbers = tuple(
        number
        for name, piece in pieces.items()
        if name not in _USED_WHEN_READ or amounts[name] is not None
        for number in _numbers_used(piece, held[name], around.passage)
    )
    price = None
    if amounts[Field.PRICE] is not None:
        start, end = held[Field.PRICE]
        price = PricePlace(start, end, amounts[Field.PRICE], units, counters)
    moneys = _moneys_said(said, around.assets, allowed)
    return RowDraft(draft, tuple(work.issues), numbers, moneys, price, tuple(held.values()))


def read_price_cell(
    text: str, extra_units: tuple[str, ...] = (), counters: tuple[str, ...] = ()
) -> CellReading:
    """How the price cell ``text`` reads, with ``extra_units`` and ``counters`` as for a row.

    With one "a piece" at either end (``numbers.per_one_readings``):

    - the rest read one way only, and the whole either not read or read as
      the same value: that value ("一个65000" 65000, "412.5美元一股" 412.5
      美元, "六万五一个" 65000);
    - more than one value, or the whole read as another value: unsure, the
      wording reads two ways ("30万一个": 300000 or 301000; "十一个": 10 or
      11);
    - nothing read, but an "a piece" there, or the whole one: what
      ``read_number`` makes of the whole when that is not a number, and
      not a number otherwise ("一个", "一个ETH", "一个65000左右").

    With none, the whole is read by ``read_number`` ("30万一" 301000, "一" 1).
    """
    whole = read_number(text, extra_units=extra_units)
    everywhere = CellReading(whole, 0, len(text))
    readings, said = per_one_readings(text, extra_units, counters)
    values = {one.reading.value for one in readings}
    if len(values) == 1:
        one = readings[0]
        if not isinstance(whole, Recognised):
            return CellReading(one.reading, one.start, one.end)
        if whole.value == one.reading.value:
            return CellReading(one.reading, 0, len(text))
    if values:
        return CellReading(Unsure(Doubt.UNCLEAR_WORDING), 0, len(text))
    if said:
        return (
            everywhere
            if not isinstance(whole, Recognised)
            else CellReading(NotANumber(), 0, len(text))
        )
    return everywhere


def _read_cells(
    texts: Mapping[Field, str], units: tuple[str, ...], counters: tuple[str, ...]
) -> dict[Field, CellReading]:
    """Each number cell's reading: the price by ``read_price_cell``, the rest by ``read_number``."""
    cells: dict[Field, CellReading] = {}
    for name in _NUMBER_FIELDS:
        text = texts.get(name)
        if text is None:
            continue
        if name is Field.PRICE:
            cells[name] = read_price_cell(text, units, counters)
        else:
            cells[name] = CellReading(read_number(text, extra_units=units), 0, len(text))
    return cells


def _held(piece: Piece, cell: CellReading | None) -> tuple[int, int]:
    """Where in the passage a field's phrase stands: the whole piece, or, for a price
    read with an "a piece" taken off, the rest it was read from ("一个65000": "65000")."""
    if cell is None:
        return piece.start, piece.end
    return piece.start + cell.start, piece.start + cell.end


def _numbers_used(piece: Piece, held: tuple[int, int], passage: Passage) -> tuple[str, ...]:
    """The numbers of ``piece`` that reach into ``held``: all of them, unless an "a piece"
    was taken off a price.

    Then the price uses the numbers that reach into the rest it was read
    from: "一个65000" uses "65000" and not "一"; "六万五一个" uses "六万五一",
    the one number it was read from.
    """
    if held == (piece.start, piece.end):
        return piece.numbers
    start, end = held
    return tuple(
        place.tidied
        for place in passage.number_places
        if piece.start <= place.start
        and place.end <= piece.end
        and place.start < end
        and start < place.end
    )


def _moneys_said(
    said: Mapping[Field, str], assets: AssetTable, allowed: tuple[str, ...]
) -> MoneysSaid | None:
    """The one word for money of the price's, total's and fee's units, when the total names one.

    Only for a table made from the ledger's list. A unit naming no money,
    or more than one word, gives ``None`` for that amount. Example: "128欧元"
    and "69.5美元" give the total "欧元" and the price "美元".
    """
    if not assets.from_ledger:
        return None
    words = {name: _one_money(said.get(name), assets, allowed) for name in _MONEY_FIELDS}
    if words[Field.TOTAL] is None:
        return None
    return MoneysSaid(price=words[Field.PRICE], total=words[Field.TOTAL], fee=words[Field.FEE])


_MONEY_FIELDS = (Field.PRICE, Field.TOTAL, Field.FEE)


def _one_money(unit: str | None, assets: AssetTable, allowed: tuple[str, ...]) -> str | None:
    if unit is None:
        return None
    named = currencies_in_unit(unit, assets, allowed)
    if len(named) != 1:
        return None
    text = named[0].text
    if assets.money(text).reading is MoneyReading.NOT_MONEY and assets.missing_money(text) is None:
        return None
    return text


def _allowed_words(texts: Mapping[Field, str]) -> tuple[str, ...]:
    """The trade's coin and fee coin, as written: unit words that may name a currency."""
    return tuple(texts[name] for name in (Field.COIN, Field.FEE_CURRENCY) if name in texts)


def _read_units(allowed: tuple[str, ...], assets: AssetTable) -> tuple[str, ...]:
    """The unit words the number reader is given: ``allowed``, the table's unit words, money.

    The table's unit words ("股") go to the reader only; they name no
    currency, so they are never handed on to the reading of a unit. The
    words for money of a table made from the ledger's list come last
    ("欧元", "bucks"); the built-in table has none.
    """
    return (*allowed, *assets.extra_units, *assets.money_units)


def _units_said(cells: Mapping[Field, CellReading]) -> dict[Field, str]:
    """The unit written with each number field, read without a note; the order of the fields."""
    said: dict[Field, str] = {}
    for name in _NUMBER_FIELDS:
        cell = cells.get(name)
        if (
            cell is not None
            and isinstance(cell.reading, Recognised)
            and cell.reading.unit is not None
        ):
            said[name] = cell.reading.unit
    return said


def _pieces(cells: Mapping[Field, str], work: _Row) -> dict[Field, Piece]:
    """The pieces of the passage the row's phrases are; each phrase that is not one is noted.

    The words first, since the coin and the fee coin are the unit words the
    number phrases are then judged with.
    """
    passage = work.around.passage
    found: dict[Field, Piece | PieceMiss] = {
        name: passage.find(phrase) for name, phrase in cells.items() if name not in _NUMBER_FIELDS
    }
    allowed = _read_units(
        _allowed_words(
            {name: piece.text for name, piece in found.items() if isinstance(piece, Piece)}
        ),
        work.around.assets,
    )
    for name in _NUMBER_FIELDS:
        if name in cells:
            found[name] = passage.find_number(cells[name], allowed)
    pieces: dict[Field, Piece] = {}
    for name, phrase in cells.items():
        result = found[name]
        if isinstance(result, PieceMiss):
            work.note(_MISSES[result], name, phrase=phrase)
        else:
            pieces[name] = result
    return pieces


def _coin(text: str | None, assets: AssetTable) -> str | None:
    if text is None:
        return None
    coin = assets.find(text)
    return coin.symbol if coin is not None else spoken_key(text)


def _number(name: Field, work: _Row, cell: CellReading | None) -> tuple[Decimal | None, str | None]:
    """The value of a number field and the unit that stood with it, or nothing."""
    text = work.texts.get(name)
    if text is None or cell is None:
        return None, None
    reading = cell.reading
    if isinstance(reading, Recognised):
        for caution in reading.cautions:
            work.note(IssueKind.NUMBER_CAUTION, name, phrase=text, cause=caution)
        return reading.value, reading.unit
    if isinstance(reading, Unsure):
        work.note(IssueKind.NUMBER_UNSURE, name, phrase=text, cause=reading.reason)
    elif isinstance(reading, NotANumber):
        work.note(IssueKind.NOT_A_NUMBER, name, phrase=text)
    return None, None


# Which field a unit on each number field speaks for, and the issue when it
# names another currency than that field.
_UNIT_TARGETS = {
    Field.PRICE: (Field.PRICE_CURRENCY, IssueKind.UNIT_NOT_THE_PRICE_CURRENCY),
    Field.TOTAL: (Field.PRICE_CURRENCY, IssueKind.UNIT_NOT_THE_PRICE_CURRENCY),
    Field.FEE: (Field.FEE_CURRENCY, IssueKind.UNIT_NOT_THE_FEE_CURRENCY),
    Field.QUANTITY: (Field.COIN, IssueKind.UNIT_NOT_THE_COIN),
}


def _use_unit(name: Field, unit: str, work: _Row, allowed: tuple[str, ...]) -> None:
    assets = work.around.assets
    named = currencies_in_unit(unit, assets, allowed)
    if not named:
        return
    target, mismatch = _UNIT_TARGETS[name]
    if name is not Field.QUANTITY and len(named) > 1:
        work.note(IssueKind.UNIT_NAMES_SEVERAL, name, phrase=unit)
        return
    current = work.texts.get(target)
    if current is None and name is not Field.QUANTITY:
        work.texts[target] = named[0].text
        return
    wanted = None if current is None else word_identity(current, assets)
    if any(word.identity != wanted for word in named):
        work.note(mismatch, name, phrase=unit)
        if assets.from_ledger and target is Field.PRICE_CURRENCY and current is not None:
            _two_moneys_said(current, named[0].text, work)


def _two_moneys_said(current: str, other: str, work: _Row) -> None:
    """The price and the total name two different moneys: no money is chosen for the user.

    With a table made from the ledger's list, one of the two never stands
    for the other. When either is money the ledger prices nothing in, the
    trade keeps that word, and cannot be recorded; when both may price,
    the word is taken out, and the user is asked which money it was.
    """
    assets = work.around.assets
    readings = {word: assets.money(word).reading for word in (current, other)}
    if MoneyReading.NOT_MONEY in readings.values():
        return
    cannot = [word for word, reading in readings.items() if reading is MoneyReading.CANNOT_PRICE]
    if cannot:
        work.texts[Field.PRICE_CURRENCY] = cannot[0]
    else:
        del work.texts[Field.PRICE_CURRENCY]


def _time(work: _Row) -> OccurredTime | None:
    text = work.texts.get(Field.TIME)
    if text is None:
        return None
    reading = read_time(text, work.around.now, work.around.zone)
    if isinstance(reading, TimeRecognised):
        for caution in reading.cautions:
            work.note(IssueKind.TIME_CAUTION, Field.TIME, phrase=text, cause=caution)
        return reading.time
    if isinstance(reading, TwoCandidates):
        candidates = (reading.earlier, reading.later)
        work.note(IssueKind.TWO_TIMES, Field.TIME, phrase=text, candidates=candidates)
        for caution in reading.cautions:
            work.note(IssueKind.TIME_CAUTION, Field.TIME, phrase=text, cause=caution)
        return None
    work.note(IssueKind.TIME_REFUSED, Field.TIME, phrase=text, cause=reading.reason)
    return None
