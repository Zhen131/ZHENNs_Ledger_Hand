"""Reading the user's answer to a follow-up question: the rules first, the model only to copy.

``read_answer`` takes the answer as typed, what was asked (a follow-up of
``core.followup``), a model port and what the reading needs to know
(``AnswerSetting``), and gives back an ``AnswerReading`` whose outcome is one
of:

- ``Filled``: the value for a cell (``None`` to empty it), and the currency
  word written with a price, total or fee;
- ``Confirmed``: yes or no, to "is this word a coin's symbol";
- ``TwoTimes``: the time said is one the clocks showed twice that day, so
  the user is to choose;
- ``Commanded``: skip this trade, or drop the whole passage;
- ``NotRead``: why the answer could not be used, so the same question can be
  asked again with the reason.

The steps:

1. An empty answer is not read at all, and no model is asked.
2. The command words come first: skip this trade, or drop the whole passage
   (``answer_words``).
3. The whole answer is read by the rules: a number with ``read_amount``, a
   time with ``read_time`` (the same current moment and zone as the
   passage), a coin or a currency with the asset table, and buy or sell,
   yes or no, "no fee", "the passage did not say it" and which of several
   cells with the word lists. The currency a trade was priced in is read by
   the rules alone; the model is never asked to copy it. With an asset table
   that takes no unseen asset, a coin it does not know is not taken. A number, a time
   or a coin the rules understand but cannot take (a number they are unsure
   of, a time in the future) is not read further: the reason is handed back.
4. Only when the rules cannot read the whole answer is the model asked to
   copy, out of it, the one piece that gives what was asked
   (``prompts/answer.py``). The piece must be a piece of the answer, found
   the way a phrase is found in a passage (a number never cut in two), or
   it is not used. The piece is then read by the same rules as a whole
   answer. A reply that is not the shape is asked again as often as the
   caller allows; a failure of the model port is handed back as a reason.

A unit written with a number is the user's own writing and is used: on a
price or a total it names the pricing currency, on the fee the fee's
currency; on a quantity it must not name a currency other than the trade's
coin. A unit that names more than one currency is not used. Besides the
trade's coin and fee coin, the asset table's own unit words ("股") may
stand after a number; they name no currency.

For the question about which of several cells is wrong, the answer has to
name exactly one of them with the words of ``answer_words``; the value after
the name is read as a number, or "the passage did not say it" empties the
cell. When the name is there and the value cannot be read, the model is
asked to copy the value for that cell.

``read_review_answer`` reads an answer once every trade is settled, by the
rules alone: done, drop the whole passage, or remove the trade of a given
number.

``says_no_fee`` and ``fees_none_for`` read the user's own words for
"no fee" in a passage, not in an answer: a clause of it (``last_clause``)
or what the model copied into the fee's cell. They take only the fee named
as none or as 0, whole, after one joining word ("然后没有手续费",
"手续费：没有", "手续费是零"); ``fees_none_for`` also says how many trades
the words count ("两笔都没有手续费"). An answer to the question about the
fee goes on being read by the word list alone, as before.
``said_right_after`` says whether the clause before that last one ends
with one of a trade's own figures, first written there, so that "no fee"
said of a transfer after the trade is not taken.

Nothing here reads the clock or the machine's zone, and nothing is written
anywhere.

Names defined here: ``read_answer``, ``read_review_answer``, ``says_no_fee``,
``fees_none_for``, ``AllTrades``, ``last_clause``, ``said_right_after``,
``AnswerReading``, ``AnswerSetting``, ``Filled``, ``Confirmed``,
``TwoTimes``, ``Commanded``, ``NotRead``, ``Outcome``, ``Command``,
``Confirmation``, ``AnswerProblem``, ``Review``, ``RemoveTrade``,
``CellValue`` and ``Asked``.
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ledger_hand.core.assets import AssetTable, MoneyReading, UnknownAssets
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.followup import AskCell, AskWhichCell, Cell, ConfirmCoin
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.numbers import (
    Doubt,
    Recognised,
    Unsure,
    per_one_readings,
    read_amount,
    read_number,
)
from ledger_hand.core.timeparse import (
    Refusal,
    TimeRecognised,
    TwoCandidates,
    read_time,
)
from ledger_hand.core.trade import OccurredTime, Side
from ledger_hand.extraction.answer_table import (
    ANSWER_TABLE,
    AnswerPromptVersion,
    CopyProblem,
    CopyReplyUnreadable,
    Wanted,
    read_copy_reply,
)
from ledger_hand.extraction.answer_words import (
    ALL_WORDS,
    CANCEL_WORDS,
    CELL_WORDS,
    CONNECTING_WORDS,
    DONE_WORDS,
    EACH_WORDS,
    FEE_NAMED_NONE,
    FIRST_WORDS,
    LEADING_WORDS,
    NO_FEE_WORDS,
    NO_WORDS,
    NOT_SAID_WORDS,
    NOTHING_WORDS,
    REMOVE_WORDS,
    SECOND_WORDS,
    SIDE_WORDS,
    SKIP_WORDS,
    STATING_WORDS,
    THESE_WORD,
    TRADES_WORD,
    YES_WORDS,
    tidy,
)
from ledger_hand.extraction.extractor import DEFAULT_ASKS_AGAIN, MAX_ASKS_AGAIN
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss, ends_clause
from ledger_hand.extraction.passage_numbers import number_spans
from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.prompts.answer import ANSWER_PROMPT
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    ReplyRecord,
    Role,
)

type CellValue = Side | str | Decimal | OccurredTime | None
type Asked = AskCell | ConfirmCoin | AskWhichCell

# The most trades a "remove N" may name; far more than one passage holds.
_MOST_TRADES = 1000


class Command(enum.Enum):
    """A command said in place of an answer."""

    SKIP = "leave this trade out"
    CANCEL = "drop the whole passage"


class Confirmation(enum.Enum):
    """Yes or no."""

    YES = "yes"
    NO = "no"


class AnswerProblem(enum.Enum):
    """Why an answer could not be used."""

    NO_ANSWER = "no answer was received"
    NOT_UNDERSTOOD = "the answer could not be read as what was asked"
    NOT_IN_ANSWER = "the model picked out words that are not in the answer"
    NUMBER_UNSURE = "the number cannot be pinned to one value"
    UNIT_NOT_THE_COIN = "the quantity names a coin other than the trade's"
    UNIT_NAMES_SEVERAL = "the unit names more than one currency"
    TIME_REFUSED = "the time cannot be taken"
    NO_CELL_NAMED = "the answer does not name exactly one of the values asked about"
    MODEL_FAILED = "the model could not be asked to read the answer"
    MODEL_REPLY_UNREADABLE = "the model's reply about the answer could not be read"
    MONEY_NAMES_SEVERAL = "the word names more than one currency a trade may be priced in"
    ASSET_NOT_IN_LEDGER = "that asset is not in the ledger; add it there first"


@dataclass(frozen=True)
class Filled:
    """The value for ``cell``; ``None`` empties it. ``unit`` is a currency word said with it."""

    cell: Cell
    value: CellValue
    unit: str | None = None


@dataclass(frozen=True)
class Confirmed:
    """Yes or no."""

    confirmation: Confirmation


@dataclass(frozen=True)
class TwoTimes:
    """The time said is one the clocks showed twice that day: both moments, the earlier first."""

    earlier: OccurredTime
    later: OccurredTime


@dataclass(frozen=True)
class Commanded:
    """A command said in place of an answer."""

    command: Command


@dataclass(frozen=True)
class NotRead:
    """Why the answer could not be used; ``cause`` is the core's or the model port's reason."""

    problem: AnswerProblem
    cause: Doubt | Refusal | ModelErrorKind | CopyProblem | None = None


Outcome = Filled | Confirmed | TwoTimes | Commanded | NotRead


@dataclass(frozen=True)
class AnswerReading:
    """The outcome, what the model copied (when it was asked), and a record of each call."""

    outcome: Outcome
    copied: str | None
    calls: tuple[ReplyRecord, ...]


@dataclass(frozen=True)
class AnswerSetting:
    """What reading an answer needs to know.

    ``now`` and ``zone`` are those of the passage. ``assets`` is the asset
    table. ``coin`` and ``fee_coin`` are the trade's coin and fee coin as the
    draft holds them; a number may carry them as its unit. ``candidates`` are
    two moments the user is to choose from, when the time is asked with them.
    """

    now: datetime
    zone: str
    assets: AssetTable
    coin: str | None = None
    fee_coin: str | None = None
    candidates: tuple[OccurredTime, ...] = ()

    @property
    def coin_words(self) -> tuple[str, ...]:
        return tuple(word for word in (self.coin, self.fee_coin) if word is not None)

    @property
    def unit_words(self) -> tuple[str, ...]:
        """The words a number may carry as its unit: the coin words, the table's own, money.

        The words for money are those of a table made from the ledger's
        list ("欧元", "bucks"); the built-in table has none.
        """
        return (*self.coin_words, *self.assets.extra_units, *self.assets.money_units)


type _Read = Callable[[str], Outcome | None]
type _Find = Callable[[Passage, str], Piece | PieceMiss]


@dataclass(frozen=True)
class _Reader:
    """How one kind of answer is read.

    ``wanted`` is what the model is asked to copy (``None``: the rules always
    read it), ``read`` the rule, and ``find`` how a copied piece is found in
    the answer.
    """

    wanted: Wanted | None
    read: _Read
    find: _Find


def _find_plain(passage: Passage, phrase: str) -> Piece | PieceMiss:
    return passage.find(phrase)


def read_answer(
    answer: str,
    asked: Asked,
    model: ModelPort,
    setting: AnswerSetting,
    *,
    prompt: AnswerPromptVersion = ANSWER_PROMPT,
    parameters: ModelParameters | None = None,
    asks_again: int = DEFAULT_ASKS_AGAIN,
) -> AnswerReading:
    """What ``answer`` says about what was ``asked``, or why it cannot be used."""
    if not 0 <= asks_again <= MAX_ASKS_AGAIN:
        raise ValueError(f"asks_again must be from 0 to {MAX_ASKS_AGAIN}")
    tidied = tidy(answer)
    if not tidied:
        return AnswerReading(NotRead(AnswerProblem.NO_ANSWER), None, ())
    command = _command(tidied)
    if command is not None:
        return AnswerReading(Commanded(command), None, ())
    reader = _which_cell(answer, asked, setting) if isinstance(asked, AskWhichCell) else None
    if isinstance(reader, Filled | NotRead):
        return AnswerReading(reader, None, ())
    if reader is None:
        reader = _reader(asked, setting)
        by_rule = reader.read(answer)
        if by_rule is not None:
            return AnswerReading(by_rule, None, ())
    if reader.wanted is None:
        return AnswerReading(NotRead(AnswerProblem.NOT_UNDERSTOOD), None, ())
    return _copied_by_model(answer, reader, reader.wanted, model, (prompt, parameters, asks_again))


def _command(tidied: str) -> Command | None:
    if tidied in SKIP_WORDS:
        return Command.SKIP
    if tidied in CANCEL_WORDS:
        return Command.CANCEL
    return None


# --- one reader for each kind of question -----------------------------------

_AMOUNT_WANTED = {
    Cell.QUANTITY: Wanted.QUANTITY,
    Cell.PRICE: Wanted.PRICE,
    Cell.TOTAL: Wanted.TOTAL,
    Cell.FEE: Wanted.FEE,
}


def _reader(asked: AskCell | ConfirmCoin, setting: AnswerSetting) -> _Reader:
    if isinstance(asked, ConfirmCoin):
        return _Reader(Wanted.YES_OR_NO, _read_confirmation, _find_plain)
    cell = asked.cell
    if cell in _AMOUNT_WANTED:
        return _amount_reader(cell, setting)
    if cell is Cell.SIDE:
        return _Reader(Wanted.SIDE, _read_side, _find_plain)
    if cell in (Cell.COIN, Cell.FEE_COIN):
        wanted = Wanted.COIN if cell is Cell.COIN else Wanted.FEE_COIN
        return _Reader(wanted, lambda text: _read_coin(text, cell, setting), _find_plain)
    if cell is Cell.QUOTE:
        return _Reader(None, lambda text: _read_quote(text, setting), _find_plain)
    if cell is Cell.OCCURRED:
        return _Reader(Wanted.TIME, lambda text: _read_time(text, setting), _find_plain)
    return _Reader(None, lambda text: _read_text(text, cell), _find_plain)


def _amount_reader(cell: Cell, setting: AnswerSetting) -> _Reader:
    units = setting.unit_words
    return _Reader(
        _AMOUNT_WANTED[cell],
        lambda text: _read_amount(text, cell, setting),
        lambda passage, phrase: passage.find_number(phrase, units),
    )


def _read_side(text: str) -> Outcome | None:
    side = SIDE_WORDS.get(tidy(text))
    return None if side is None else Filled(Cell.SIDE, side)


def _read_confirmation(text: str) -> Outcome | None:
    tidied = tidy(text)
    if tidied in YES_WORDS:
        return Confirmed(Confirmation.YES)
    if tidied in NO_WORDS:
        return Confirmed(Confirmation.NO)
    return None


def _read_coin(text: str, cell: Cell, setting: AnswerSetting) -> Outcome | None:
    known = setting.assets.find(text)
    if known is not None:
        return Filled(cell, known.symbol)
    money = setting.assets.money(text)
    if money.reading is MoneyReading.ONE:
        return Filled(cell, money.code)
    key = spoken_key(text)
    if money.reading in (MoneyReading.SEVERAL, MoneyReading.VAGUE):
        # As the traded coin it is refused whichever money it is; as the
        # fee's coin it has to be said again.
        if cell is Cell.COIN:
            return Filled(cell, key)
        return NotRead(AnswerProblem.MONEY_NAMES_SEVERAL)
    if not is_symbol(key):
        return None
    if setting.assets.unknown is UnknownAssets.REFUSE:
        # Only the table's own assets are taken; the question stays.
        return NotRead(AnswerProblem.ASSET_NOT_IN_LEDGER)
    return Filled(cell, key)


def _read_quote(text: str, setting: AnswerSetting) -> Outcome | None:
    """The money a trade was priced in, by the asset table; a word for other money is kept.

    Money the table does not price trades in, and money the ledger lacks
    ("欧元" with no euro), go into the draft as said, so that the check of
    the draft says the trade cannot be recorded. A vague word ("美金",
    "刀") is not taken: the same question is asked again.
    """
    assets = setting.assets
    money = assets.money(text)
    if money.reading is MoneyReading.ONE:
        return Filled(Cell.QUOTE, money.code)
    if money.reading in (MoneyReading.SEVERAL, MoneyReading.VAGUE):
        return NotRead(AnswerProblem.MONEY_NAMES_SEVERAL)
    if money.reading is MoneyReading.CANNOT_PRICE or assets.missing_money(text) is not None:
        return Filled(Cell.QUOTE, text.strip())
    return None


def _read_text(text: str, cell: Cell) -> Outcome:
    if tidy(text) in NOTHING_WORDS:
        return Filled(cell, None)
    return Filled(cell, text.strip())


def _read_amount(text: str, cell: Cell, setting: AnswerSetting) -> Outcome | None:
    if cell is Cell.FEE and tidy(text) in NO_FEE_WORDS:
        return Filled(Cell.FEE, Decimal(0))
    counters = tuple(setting.assets.extra_units)
    price = cell is Cell.PRICE
    reading = read_amount(text, setting.unit_words, counters, price=price).reading
    if isinstance(reading, Unsure):
        return NotRead(AnswerProblem.NUMBER_UNSURE, reading.reason)
    if not isinstance(reading, Recognised):
        return None
    if reading.unit is None:
        return Filled(cell, reading.value)
    named = currencies_in_unit(reading.unit, setting.assets, setting.coin_words)
    if cell is Cell.QUANTITY:
        coin = None if setting.coin is None else word_identity(setting.coin, setting.assets)
        if any(word.identity != coin for word in named):
            return NotRead(AnswerProblem.UNIT_NOT_THE_COIN)
        return Filled(cell, reading.value)
    if len(named) > 1:
        return NotRead(AnswerProblem.UNIT_NAMES_SEVERAL)
    return Filled(cell, reading.value, named[0].text if named else None)


def _read_time(text: str, setting: AnswerSetting) -> Outcome | None:
    if len(setting.candidates) == 2:
        chosen = tidy(text)
        if chosen in FIRST_WORDS:
            return Filled(Cell.OCCURRED, setting.candidates[0])
        if chosen in SECOND_WORDS:
            return Filled(Cell.OCCURRED, setting.candidates[1])
    reading = read_time(text, setting.now, setting.zone)
    if isinstance(reading, TimeRecognised):
        return Filled(Cell.OCCURRED, reading.time)
    if isinstance(reading, TwoCandidates):
        return TwoTimes(reading.earlier, reading.later)
    if reading.reason is Refusal.UNKNOWN_WORDING:
        return None
    return NotRead(AnswerProblem.TIME_REFUSED, reading.reason)


# --- which of several cells is wrong ----------------------------------------


def _which_cell(answer: str, asked: AskWhichCell, setting: AnswerSetting) -> Outcome | _Reader:
    tidied = tidy(answer)
    named = _named_cell(tidied, asked.cells)
    if named is None:
        return NotRead(AnswerProblem.NO_CELL_NAMED)
    cell, rest = named
    if any(words in tidied for words in NOT_SAID_WORDS):
        return Filled(cell, None)
    by_rule = _read_amount(_value_part(rest), cell, setting)
    return by_rule if by_rule is not None else _amount_reader(cell, setting)


def _named_cell(tidied: str, cells: tuple[Cell, ...]) -> tuple[Cell, str] | None:
    """The one cell of ``cells`` the answer names, and what follows its name; else ``None``.

    The answer is read from the left, taking the longest name at each place,
    so that "总价" counts as the total and not also as the price.
    """
    names = sorted(
        ((word, cell) for cell, words in CELL_WORDS.items() for word in words),
        key=lambda pair: -len(pair[0]),
    )
    found: list[tuple[Cell, int]] = []
    place = 0
    while place < len(tidied):
        match = next(((w, c) for w, c in names if tidied.startswith(w, place)), None)
        if match is None:
            place += 1
            continue
        found.append((match[1], place + len(match[0])))
        place += len(match[0])
    asked = [(cell, end) for cell, end in found if cell in cells]
    if len({cell for cell, _ in asked}) != 1:
        return None
    cell, end = asked[0]
    return cell, tidied[end:]


def _value_part(rest: str, joining: tuple[str, ...] = CONNECTING_WORDS) -> str:
    """What follows a cell's name, without the word of ``joining`` that joins the two ("is",
    "是"); every joining word unless told otherwise."""
    text = rest.strip().lstrip(",:=").strip()
    for word in sorted(joining, key=len, reverse=True):
        if text.startswith(word):
            return text[len(word) :].strip()
    return text


# --- "no fee" said in a passage ---------------------------------------------

# The marks that end a question. Where a passage's clauses end at all is
# the rule of ``passage.ends_clause``.
_QUESTION_MARKS = frozenset("？?")


def says_no_fee(text: str) -> bool:
    """Whether ``text``, a clause of a passage or a model's copy of one, says there was no fee.

    The whole clause has to say it, after one word that joins it to the
    one before is taken off (``LEADING_WORDS``): the fee named as none
    ("没有手续费", "no fee"); the fee's name first, then a word that states
    its value (``STATING_WORDS``), then a word for none or a 0
    ("手续费：没有", "手续费是零", "fee is 0"); or a 0 and then the fee's
    name ("0 手续费"). A 0 is a number read as 0 with no unit: "手续费是0 USD"
    is not, nor "手续费是零点五".
    A bare "没有" is not enough: in a passage it may be about anything. A
    question is not ("没有手续费？"), nor a clause that only holds the words
    ("没有手续费发票", "不知道手续费是没有"), nor one that corrects
    ("手续费应该是没有", "fee should be none").

    Why: "没有手续费" was asked for again, or sent empty, since the fee was
    only read as 0 from an answer (the product owner's rule of 2026-11-28:
    said no fee is a fee of 0, marked). "手续费是零" says the same and was
    sent empty until 2026-11-29. A word that corrects is left to an
    answer: a passage says what was, so "手续费应该是没有" there is a guess,
    and a guess stays empty (2026-11-29).
    """
    said = _without_leading(tidy(text))
    if said.endswith("?"):
        return False
    if said in FEE_NAMED_NONE:
        return True
    for name in CELL_WORDS[Cell.FEE]:
        if said.startswith(name):
            value = _value_part(said[len(name) :], STATING_WORDS)
            return value in NO_FEE_WORDS or _reads_as_zero(value)
        if said.endswith(name):
            return _reads_as_zero(said[: -len(name)])
    return False


def _reads_as_zero(text: str) -> bool:
    """Whether ``text`` reads as the number 0 with no unit: "零", "0", "0.0"; not "0 USD"."""
    reading = read_number(text)
    return isinstance(reading, Recognised) and reading.value == 0 and reading.unit is None


class AllTrades(enum.Enum):
    """Said of every trade of a passage, however many: "都没有手续费", "每笔都没有手续费"."""

    EVERY = "every"


def fees_none_for(text: str) -> int | AllTrades | None:
    """How many trades ``text`` says had no fee: every one, a count, or ``None`` when it does not.

    The whole clause, a joining word taken off first, has to be a word for
    "every one" (``ALL_WORDS``) with the fee named as none right after it,
    and before it nothing ("都没有手续费": every trade), "每笔" or "每一笔"
    (every trade), or a count of 2 or more and "笔", with or without "这"
    before ("两笔都没有手续费": 2; "这三笔全都无手续费": 3). Anything else
    before it is not: "前两笔都没有手续费", "一笔都没有手续费". Nor is a
    question.

    Why the count is given back: the passage may be cut into another number
    of trades than the user counted, and then it is not known which trades
    the words are of (2026-11-29).
    """
    said = _without_leading(tidy(text))
    for word in ALL_WORDS:
        before, found, after = said.partition(word)
        if found and after in FEE_NAMED_NONE:
            return _trades_counted(before)
    return None


def _trades_counted(words: str) -> int | AllTrades | None:
    """The trades ``words``, said before "都", count: "" or "每笔" every one, "这两笔" 2."""
    if not words:
        return AllTrades.EVERY
    counted = words.removeprefix(THESE_WORD)
    if not counted.endswith(TRADES_WORD):
        return None
    counted = counted.removesuffix(TRADES_WORD)
    if counted in EACH_WORDS:
        return AllTrades.EVERY
    number = _whole_number(counted)
    return number if number is not None and number >= 2 else None


def _whole_number(text: str) -> int | None:
    """The whole number ``text`` reads as with no unit ("2", "两"); else ``None`` ("2.5")."""
    reading = read_number(text)
    if not isinstance(reading, Recognised) or reading.unit is not None:
        return None
    value = reading.value
    return int(value) if value == value.to_integral_value() else None


def last_clause(passage: str) -> str | None:
    """The last clause of ``passage`` that is not blank, as written; ``None`` for a question.

    Clauses are split at the commas, full stops, semicolons, exclamation
    and question marks, either width, the enumeration comma and line
    breaks, but never inside a number ("412.5", "2,650"). The clause comes
    back with its spaces at either end taken off, any joining word kept.
    Example: "…412.5美元一股，然后没有手续费。" gives "然后没有手续费";
    "…，没有手续费？" gives ``None``.
    """
    clauses = _clauses(passage)
    if not clauses:
        return None
    start, end, ending = clauses[-1]
    if ending in _QUESTION_MARKS:
        return None
    return passage[start:end].strip()


def said_right_after(passage: str, figures: Iterable[Decimal], units: tuple[str, ...] = ()) -> bool:
    """Whether the clause before the last one of ``passage`` ends with one of ``figures``.

    The clause right before the last one that is not blank has to hold the
    first place in the passage where one of the figures (a trade's
    quantity, price or total, as the user gave them) is written, and from
    there to the end of that clause has to read as that figure, by the same
    reader a cell's number is read with, given ``units`` (the unit words
    it is read with). So only the figure's own unit, money, asset or
    counter may follow it, and then at most one "a piece"
    (``numbers.is_per_one``: "一股", "一个", "each"). With no clause before the last, it does not.
    Example: "…买了0.1个ETH，价格2600 USDT，没有手续费" with 0.1 and 2600:
    yes, "2600 USDT" reads as 2600; "…价格2600 USDT转到冷钱包，没有手续费":
    no, "2600 USDT转到冷钱包" is not read as a number.

    Why: "没有手续费" said right after a transfer is about the transfer, not
    the trade, with or without a comma between them (the reviews of
    2026-11-28 found both filled in as 0); how the clause before ends tells
    them apart, with no list of verbs and no list of words that may follow.
    """
    clauses = _clauses(passage)
    if len(clauses) < 2:
        return False
    start, end, _ = clauses[-2]
    end = len(passage[:end].rstrip())
    first = _first_written(passage)
    for figure in figures:
        place = first.get(figure)
        if place is None or not start <= place < end:
            continue
        if _ends_with(passage[place:end], figure, units):
            return True
    return False


def _ends_with(tail: str, figure: Decimal, units: tuple[str, ...]) -> bool:
    """Whether ``tail``, from a figure to the end of its clause, reads as ``figure``, with at
    most one "a piece" after it ("412.5美元一股", "412.5 USD each").

    The whole of it is read first; then each reading ``numbers.per_one_readings``
    gives, the way a price cell's "a piece" is taken off, with ``units`` as
    counters too.
    """
    reading = read_number(tail.rstrip(), extra_units=units)
    if isinstance(reading, Recognised) and reading.value == figure:
        return True
    readings, _ = per_one_readings(tail, units, units)
    return any(one.reading.value == figure for one in readings)


def _clauses(passage: str) -> list[tuple[int, int, str]]:
    """Each clause of ``passage`` that is not blank: where it begins and ends, and the mark
    right after it ("" at the end)."""
    found: list[tuple[int, int, str]] = []
    begun = 0
    for place, character in enumerate(passage):
        if not ends_clause(passage, place):
            continue
        if passage[begun:place].strip():
            found.append((begun, place, character))
        begun = place + 1
    if passage[begun:].strip():
        found.append((begun, len(passage), ""))
    return found


def _first_written(passage: str) -> dict[Decimal, int]:
    """Each number written in ``passage``, by its value, and where it is first written."""
    first: dict[Decimal, int] = {}
    for start, end in number_spans(passage):
        reading = read_number(passage[start:end])
        if isinstance(reading, Recognised):
            first.setdefault(reading.value, start)
    return first


def _without_leading(tidied: str) -> str:
    """``tidied`` without one word that opens a clause ("然后", "and "), if it starts with one."""
    word = next((word for word in LEADING_WORDS if tidied.startswith(word)), None)
    return tidied if word is None else tidied[len(word) :].strip()


# --- asking the model to copy the piece -------------------------------------


def _copied_by_model(
    answer: str,
    reader: _Reader,
    wanted: Wanted,
    model: ModelPort,
    how: tuple[AnswerPromptVersion, ModelParameters | None, int],
) -> AnswerReading:
    prompt, parameters, asks_again = how
    calls: list[ReplyRecord] = []
    problems: list[CopyProblem] = []
    for _ in range(asks_again + 1):
        last = problems[-1] if problems else None
        messages = _messages(prompt, wanted, answer, last)
        try:
            reply = model.chat(messages, reply_schema=ANSWER_TABLE, parameters=parameters)
        except ModelError as error:
            failed = NotRead(AnswerProblem.MODEL_FAILED, error.kind)
            return AnswerReading(failed, None, tuple(calls))
        calls.append(reply.record)
        phrase = read_copy_reply(reply)
        if not isinstance(phrase, CopyReplyUnreadable):
            return AnswerReading(_from_phrase(phrase, answer, reader), phrase, tuple(calls))
        problems.append(phrase.problem)
    unreadable = NotRead(AnswerProblem.MODEL_REPLY_UNREADABLE, problems[-1])
    return AnswerReading(unreadable, None, tuple(calls))


def _messages(
    prompt: AnswerPromptVersion, wanted: Wanted, answer: str, problem: CopyProblem | None
) -> tuple[Message, ...]:
    asked = f"Field: {prompt.fields[wanted]}\n\nAnswer:\n{answer}"
    messages = [Message(Role.SYSTEM, prompt.instructions), Message(Role.USER, asked)]
    if problem is not None:
        messages.append(Message(Role.USER, prompt.ask_again.replace(PROBLEM_MARK, problem.value)))
    return tuple(messages)


def _from_phrase(phrase: str, answer: str, reader: _Reader) -> Outcome:
    if not phrase.strip():
        return NotRead(AnswerProblem.NOT_UNDERSTOOD)
    found = reader.find(Passage(answer), phrase)
    if isinstance(found, PieceMiss):
        return NotRead(AnswerProblem.NOT_IN_ANSWER)
    by_rule = reader.read(found.text)
    return by_rule if by_rule is not None else NotRead(AnswerProblem.NOT_UNDERSTOOD)


# --- once every trade is settled --------------------------------------------


class Review(enum.Enum):
    """What may be said once every trade is settled, besides removing one."""

    DONE = "done: keep the records as they are"
    CANCEL = "drop the whole passage"


@dataclass(frozen=True)
class RemoveTrade:
    """Remove the trade shown with ``number``, counting from 1; it counts as skipped."""

    number: int


def read_review_answer(answer: str) -> Review | RemoveTrade | NotRead:
    """What an answer says once every trade is settled, read by the rules alone."""
    tidied = tidy(answer)
    if not tidied:
        return NotRead(AnswerProblem.NO_ANSWER)
    if tidied in DONE_WORDS:
        return Review.DONE
    if tidied in CANCEL_WORDS:
        return Review.CANCEL
    number = _removed(tidied)
    return RemoveTrade(number) if number is not None else NotRead(AnswerProblem.NOT_UNDERSTOOD)


def _removed(tidied: str) -> int | None:
    """The trade's number in "remove 2" or "去掉第 2 笔", or ``None``."""
    word = next((word for word in REMOVE_WORDS if tidied.startswith(word)), None)
    if word is None:
        return None
    rest = tidied[len(word) :].strip()
    for prefix in ("trade", "#", "第"):
        rest = rest.removeprefix(prefix).strip()
    number = _whole_number(rest.removesuffix(TRADES_WORD).strip())
    return number if number is not None and 1 <= number <= _MOST_TRADES else None
