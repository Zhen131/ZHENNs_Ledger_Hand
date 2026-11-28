"""The program's own words to the user once the assistant has recorded what was said.

When the assistant records a trade, the program, not the model, tells the
user how it went: one sentence for every way it can end
(``ENDING_WORDS``, one for each ``RecordEnding``) and one for every reason
a trade was not sent (``LEFT_OUT_WORDS``, one for each ``LeftOut``). A test
walks both enumerations, so a new ending or reason cannot go without a
sentence. They live here, not in the interface, because the try-out script
says them too.

``reply_for`` puts the words together: for a question, the flow's whole
question (its label and sentence, why it is asked again when it is, the
answers to choose from and its notes, one to a line); for an
ending, its sentence, filled in with what the flow or the ledger gave as
the reason, then one line for each trade not sent, for each that waits in
the ledger when only part was taken, and for each turned down. When a
proposal was sent, turned down by the ledger or nothing was sent, one line
follows for each reminder of extraction whose kind is on
``SPOKEN_REMINDERS``, in the Record page's words (``reminder_words``); no
other ending says them. The reminder that held a trade back is not said
again: the line about that trade says it. The figures of a trade are
never in these words, the table of what was sent carries them, laid out
by the caller from the proposal itself; the one exception is a quantity
said in another unit, said back as the number read and its unit.

``spoken_reminders`` gives the reminders said, as they are, so that a
caller that keeps them (the assistant's record) keeps the same ones.

Each asset the model picked from the ledger's list for a name the program
did not know is said in one line (``PICKED_WORDS``): the words said, the
code with the ledger's name for it (``marks.named_asset``: the code alone
when the name is the code, or when the asset table has no name for it),
and that the model matched it. It is said
in the reply that begins the recording (``begun``) and in the one that
ends it, once when they are the same reply; not in the replies between.
Each name the program itself matched, from the user's earlier answer or
from its table of company names, is said the same way and at the same
times, in its own words (``NAMED_WORDS``), saying which it was.

Each trade sent whose money the program guessed from the ledger's last
trade of its asset (``TradeRecord.inferred``) gets one line right after
the ending's sentence (``GUESSED_WORDS``): that the money said may mean
USDT or the US dollar (only a vague word is ever guessed; 2026-11-28),
which money it was taken as, from which asset's last trade, and that it is
a guess to check. The words are fixed here,
never the model's. (Decided on 2026-11-25.) A money guessed from the
asset's own currency in the ledger, its last trade having used neither
USDT nor the US dollar, gets the same line naming that currency and the
last trade's money instead (``OWN_MONEY_WORDS``, ``OWN_RATE_GUESS_WORDS``
for the price said of a trade paid in another money; 2026-11-27).

Each trade sent that was paid in another money than the one its asset is
priced in gets its own lines after those of guessed moneys (``RATE_WORDS``,
``WITHOUT_FX_FEE``, ``RATE_GUESS_WORDS``, ``NO_REFERENCE_WORDS``,
``FAR_RATE_WORDS``, ``SAID_FAR_WORDS``, ``DROPPED_WORDS``): the two moneys,
the rate and the price said it was worked out from; always, that the amount
paid is taken without any FX fee, which is the fee; that the money of the
price said is a guess, when it was guessed; that no earlier such trade was
there to compare the rate with, or that the rate or the price said is far;
and that a price said in the money paid was not used, when it did not agree.
Its price, in the money paid, is not said to be not compared with the market
price in another money: the price said was compared instead. (2026-11-26.)

When the ledger has a tool for its exchange rates (its dev 1b016ec), one
more line says what the rate was compared with (2026-11-27): the ledger's
own rate, with its day, where it came from, the row as the ledger stored
it, the rate it comes to, how far apart in a hundred and, when far, that it
is marked (``LEDGER_RATE_WORDS``, ``LEDGER_RATE_FAR_WORDS``); or why the
last trade paid the same way was compared with instead: the ledger has no
rate between the two moneys (``NO_LEDGER_RATE_WORDS``), its latest is
older than that trade (``OLDER_LEDGER_RATE_WORDS``), its rates could not be
read (``LEDGER_RATE_NOT_READ_WORDS``, in this program's words) or it turned
the question down (``LEDGER_RATE_REFUSED_WORDS``, with its own words); and
that the rate is close to that trade's, when it is (``CLOSE_RATE_WORDS``).
A ledger with no such tool is said nothing more, as before.

A trade waiting whose fee's money is not the money it was paid in gets a
line saying its fee's money is marked suspicious, and why (``DOUBT_WORDS``).
A trade waiting whose time is marked because the user named another time
zone gets a line saying so, and that the time was not converted
(``OTHER_ZONE_WORDS``, 2026-11-27).

Each trade sent whose price was compared with the ledger's market price
and found far from it, or could not be compared, gets one line after
those (``PRICE_WORDS``, one for each ``PriceVerdict``, ``None`` where
nothing is said): far says the price, the market price with its day, how
many times apart and which way, and that it is marked suspicious; not
compared says why. A price within reach, or an asset with no market
price, is not spoken of. (Decided on 2026-11-25.)

A trade sent as a card with cells left empty (the ledger takes such a
card since 2026-11-25) gets one line saying which cells are empty and to
fill them in on the ledger's page before saving (``EMPTY_WORDS``). When
the ledger found a problem in the cells given, its own sentence is said
as it came (``LEDGER_PROBLEM_WORDS``); when it found none while the day,
an amount or the money used is empty, it is never said to have found
nothing: it could not check those (``NOT_CHECKED_YET_WORDS``), and of a
sell, whether enough was held (``SELL_NOT_CHECKED_WORDS``). Three
amounts that do not agree are said with the three figures, that all
three were sent as said, and that the program does not guess which is
wrong (``DISAGREE_WORDS``); each other cell left empty for being wrong, or
marked suspicious for it, is said with its reason (``DOUBT_WORDS``).
(The product owner's rule, 81A section 2 item 1; decided 2026-11-25.)

A card the ledger took and found a problem in is said so even when no
cell is empty: the ledger then keeps it from being saved. When the
ledger's code for it is ``TOTAL_VALUE_MISMATCH`` (``MISMATCH_CODE``), the
program's own sentence comes first (``FIX_FIGURES_WORDS``): the ledger
took it, it cannot be saved yet, put the figures right on the ledger's
page; then the ledger's own sentence, as it came. Which is said is decided
by the code alone, never by the ledger's words, which may be in Chinese or
English or two sentences joined. (The product owner's rule of
2026-11-26: send the three figures as said; the ledger takes such a card
since its dev 3f4223e, 2026-11-27.)

``price_check_words`` says what came of the comparison in a few words,
for every outcome, and ``not_checked_words`` why a price was not compared
at all, for the try-out script and the line under a trade's card: a card
carries no mark when nothing was compared, and the user should not take
it as checked.

Names defined here: ``ENDING_WORDS``, ``LEFT_OUT_WORDS``,
``SPOKEN_REMINDERS``, ``PICKED_WORDS``, ``NAMED_WORDS``, ``GUESSED_WORDS``,
``OWN_MONEY_WORDS``, ``OWN_RATE_GUESS_WORDS``, ``RATE_WORDS``,
``WITHOUT_FX_FEE``, ``RATE_GUESS_WORDS``, ``NO_REFERENCE_WORDS``, ``FAR_RATE_WORDS``,
``SAID_FAR_WORDS``, ``DROPPED_WORDS``, ``LEDGER_RATE_WORDS``, ``LEDGER_RATE_FAR_WORDS``,
``NO_LEDGER_RATE_WORDS``, ``OLDER_LEDGER_RATE_WORDS``, ``LEDGER_RATE_NOT_READ_WORDS``,
``LEDGER_RATE_REFUSED_WORDS``, ``CLOSE_RATE_WORDS``, ``rate_lines``, ``PRICE_WORDS``,
``NOT_CHECKED_WORDS``, ``EMPTY_WORDS``, ``LEDGER_PROBLEM_WORDS``,
``MISMATCH_CODE``, ``FIX_FIGURES_WORDS``,
``NOT_CHECKED_YET_WORDS``, ``SELL_NOT_CHECKED_WORDS``, ``DISAGREE_WORDS``,
``DOUBT_WORDS``, ``OTHER_ZONE_WORDS``, ``reply_for``, ``price_line``, ``price_check_words``,
``not_checked_words`` and ``spoken_reminders``.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ledger_hand.core.arithmetic import written
from ledger_hand.core.card_record import Doubt, disagree_figures
from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.ledger_rate import LedgerRateNote, LedgerRateOutcome, gap_in_a_hundred
from ledger_hand.core.marks import (
    FAR_REASON_START,
    FEE_MONEY_REASON_START,
    OTHER_ZONE_REASON_START,
    Field,
    MarkKind,
    named_asset,
)
from ledger_hand.core.price_check import PriceCheck, PriceVerdict
from ledger_hand.core.proposals import CheckOutcome, LedgerProblem, TradeCheck
from ledger_hand.core.stock_names import NameMatched
from ledger_hand.core.trade import Inferred, PickedBy, Side, TradeDraft
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.flows.cell_words import cell_names
from ledger_hand.flows.progress import REMINDER_KINDS, Progress
from ledger_hand.flows.recorded import LeftOut, LeftOutTrade, Recorded, RecordEnding
from ledger_hand.flows.reminder_words import reminder_text

ENDING_WORDS: Mapping[RecordEnding, str] = MappingProxyType(
    {
        RecordEnding.ASKING: "{question}",
        RecordEnding.SENT: (
            "Sent to the ledger. It waits there for you to confirm it on the ledger's own page."
        ),
        RecordEnding.PARTLY_SENT: (
            "Only part of this was sent: the ledger took some trades and turned the others "
            "down. Those it took wait there for you to confirm on the ledger's own page."
        ),
        RecordEnding.LEDGER_REFUSED: (
            "The ledger turned this down, so nothing waits there for you to confirm."
        ),
        RecordEnding.MAYBE_SENT: (
            "The ledger did not answer in time, so this may already be waiting there. "
            "Nothing was sent again. Please look at the ledger's pending list first."
        ),
        RecordEnding.NOTHING_TO_SEND: "Nothing was sent to the ledger.",
        RecordEnding.NO_PRICING_MONEY: (
            "Nothing was sent to the ledger: it has no currency that trades can be priced in. "
            "Please add one in the ledger first."
        ),
        RecordEnding.CANCELLED: "Dropped, as you said: nothing was sent to the ledger.",
        RecordEnding.STOPPED: (
            "Nothing was sent to the ledger: what you said reports only things the ledger "
            "does not record ({reason})."
        ),
        RecordEnding.NO_TRADE: (
            "Nothing was sent to the ledger: no trade was found in what you said."
        ),
        RecordEnding.REFUSED: (
            "Nothing was sent to the ledger: what you said was not read, because {reason}."
        ),
        RecordEnding.MODEL_FAILED: (
            "Nothing was sent to the ledger: the model failed while reading what you said "
            "({reason}). Please try again."
        ),
        RecordEnding.LEDGER_FAILED: (
            "Nothing was sent to the ledger: it could not be asked ({reason}). Please try again."
        ),
    }
)

LEFT_OUT_WORDS: Mapping[LeftOut, str] = MappingProxyType(
    {
        LeftOut.SKIPPED: "Trade {number} was left out, as you said.",
        LeftOut.CANNOT_RECORD: "Trade {number} was not sent: it cannot be recorded ({reason}).",
        LeftOut.DAY_ONLY: (
            "Trade {number} ({code}) was not sent: it has no time of day. Please say this "
            "trade again, with the time it was made."
        ),
        LeftOut.NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no asset {code} yet. "
            "Please add it in the ledger first."
        ),
        LeftOut.MONEY_TRADED: (
            "Trade {number} was not sent: {code} is a currency in the ledger, and the "
            "assistant does not record an exchange of currencies. Please record it in the "
            "ledger itself."
        ),
        LeftOut.QUOTE_CANNOT_PRICE: (
            "Trade {number} was not sent: the ledger does not price trades in {code}."
        ),
        LeftOut.MONEY_NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no currency {code} yet, so this "
            "trade cannot be recorded. Please add it in the ledger first."
        ),
        LeftOut.FEE_MONEY_NOT_IN_LEDGER: (
            "Trade {number} was not sent: its fee was taken in {code}, and the ledger has no "
            "currency {code} yet, so this trade cannot be recorded. Please add it in the "
            "ledger first."
        ),
        LeftOut.SAME_CODE: "Trade {number} was not sent: {reason}",
        LeftOut.NAME_NOT_IN_LEDGER: (
            "Trade {number} was not sent: the ledger has no asset {code} yet (you said "
            '"{reason}"). Please add it in the ledger first, then say it again.'
        ),
        LeftOut.QUANTITY_IN_OTHER_UNIT: (
            "Trade {number} was not sent: its quantity was said as {quantity} {unit}, and "
            "{unit} is not {asset}. If {quantity} {unit} is what you paid or got in all, "
            "please say the trade again with it as the total, for example "
            "'... for {quantity} {unit} in total'."
        ),
    }
)

# The line for an asset the model picked from the ledger's list: the user's
# words and the asset (``named_asset``); the model matched it, so it is said.
PICKED_WORDS = (
    'Took "{said}" as {named} from the ledger\'s list of assets. '
    "The model matched it, not the program, so please check it before you confirm."
)

# The line for an asset the program matched to a name said, by where it took it
# from: its table of company names, or the day of the user's earlier answer.
NAMED_WORDS: Mapping[PickedBy, str] = MappingProxyType(
    {
        PickedBy.TABLE: (
            'Took "{said}" as {named} from the program\'s table of common company '
            "names. Please check it before you confirm."
        ),
        PickedBy.ANSWER: (
            'Took "{said}" as {named} from your answer on {day}. Please check it '
            "before you confirm."
        ),
    }
)

# The line for a trade sent whose money was guessed from the ledger's last
# trade of its asset: one for the pricing money alone, one for it and the
# fee's, one for the fee's alone. A money is guessed only for a cell that holds
# a vague word ("美金", "刀"), so each line says the money said may be either,
# and "This is a guess" is in each (2026-11-28; the word itself is not kept
# once the money is guessed, so it is not quoted).
GUESSED_WORDS: Mapping[frozenset[Inferred], str] = MappingProxyType(
    {
        frozenset({Inferred.QUOTE}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money}, the currency of the last {asset} trade in the ledger. This is "
            "a guess; check it before you confirm."
        ),
        frozenset({Inferred.QUOTE, Inferred.FEE_COIN}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money} and its fee is taken in {money}, the currency of the last "
            "{asset} trade in the ledger. This is a guess; check it before you confirm."
        ),
        frozenset({Inferred.FEE_COIN}): (
            "Trade {number}: the money you said for the fee may mean USDT or the US dollar, "
            "so it is taken in {money}, the currency of the last {asset} trade in the ledger. "
            "This is a guess; check it before you confirm."
        ),
    }
)

# The same lines for a money guessed from the asset's own currency in the
# ledger, its last trade having used neither USDT nor the US dollar
# (2026-11-27). "own currency" and "This is a guess" are in each.
OWN_MONEY_WORDS: Mapping[frozenset[Inferred], str] = MappingProxyType(
    {
        frozenset({Inferred.QUOTE}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money}, {asset}'s own currency in the ledger (its last trade used "
            "{last_money}). This is a guess; check it before you confirm."
        ),
        frozenset({Inferred.QUOTE, Inferred.FEE_COIN}): (
            "Trade {number}: the money you said may mean USDT or the US dollar, so it is "
            "priced in {money} and its fee is taken in {money}, {asset}'s own currency in the "
            "ledger (its last trade used {last_money}). This is a guess; check it before you "
            "confirm."
        ),
        frozenset({Inferred.FEE_COIN}): (
            "Trade {number}: the money you said for the fee may mean USDT or the US dollar, "
            "so it is taken in {money}, {asset}'s own currency in the ledger (its last trade "
            "used {last_money}). This is a guess; check it before you confirm."
        ),
    }
)

# The lines for a trade paid in another money than its asset's own. The keywords
# tests look for: "without any FX fee", "This is a guess", "was not compared
# with one", "is far from".
RATE_WORDS = (
    "Trade {number}: paid in {paid}; {asset} is priced in {money}, so the rate {rate} "
    "({money} for 1 {paid}) was worked out from the {said} {money} {each} you said."
)
WITHOUT_FX_FEE = (
    "The {paid} amount is taken as the money for the {things} alone, without any FX fee; "
    "the FX fee is recorded as the fee."
)
RATE_GUESS_WORDS = (
    "Trade {number}: the price you said was taken as {money}, the currency of the last "
    "{asset} trade in the ledger. This is a guess; check it before you confirm."
)
OWN_RATE_GUESS_WORDS = (
    "Trade {number}: the price you said was taken as {money}, {asset}'s own currency in the "
    "ledger (its last trade used {last_money}). This is a guess; check it before you confirm."
)
NO_REFERENCE_WORDS = (
    "Trade {number}: the ledger has no earlier trade paid in {paid} for an asset priced in "
    "{money}, so the rate {rate} was not compared with one."
)
FAR_RATE_WORDS = (
    "Trade {number}: the rate {rate} is far from {reference}, the rate of the {paid} trade "
    "on {day}. It is marked suspicious; check the {paid} amount before you confirm."
)
SAID_FAR_WORDS = (
    "Trade {number}: the {said} {money} {each} you said is far from the market price of "
    "{asset} in the ledger, {market} {money}{day} (about {times} times {way}). The rate is "
    "marked suspicious; check it before you confirm."
)
# The lines on what the rate was compared with, when the ledger has a tool for its
# exchange rates. "compared with the ledger's exchange rate", "has no exchange
# rate between", "could not be read" and "is close to" are the words to look for.
LEDGER_RATE_WORDS = (
    "Trade {number}: the rate {rate} was compared with the ledger's exchange rate of {day} "
    "({source}): 1 {base} = {stored} {quote}, which is {converted} {money} for 1 {paid}. "
    "They are {percent}% apart{when}."
)
LEDGER_RATE_FAR_WORDS = (
    "Trade {number}: the rate {rate} was compared with the ledger's exchange rate of {day} "
    "({source}): 1 {base} = {stored} {quote}, which is {converted} {money} for 1 {paid}. "
    "They are {percent}% apart, more than {limit}%{when}. The rate is marked suspicious; "
    "check the {paid} amount before you confirm."
)
NO_LEDGER_RATE_WORDS = (
    "Trade {number}: the ledger has no exchange rate between {paid} and {money} up to "
    "{day}{when}, so the rate goes by the last trade paid in {paid}, when there is one."
)
OLDER_LEDGER_RATE_WORDS = (
    "Trade {number}: the ledger's latest exchange rate between {paid} and {money} is of "
    "{ledger_day}, older than the {paid} trade on {trade_day}, so it was not used: the rate "
    "goes by that trade."
)
LEDGER_RATE_NOT_READ_WORDS = (
    "Trade {number}: the ledger's exchange rates could not be read{why}, so this time the "
    "rate goes by the last trade paid in {paid}, when there is one."
)
LEDGER_RATE_REFUSED_WORDS = (
    "Trade {number}: the ledger did not hand back its exchange rates ({message}), so this "
    "time the rate goes by the last trade paid in {paid}, when there is one."
)
CLOSE_RATE_WORDS = (
    "Trade {number}: the rate {rate} is close to {reference}, the rate of the {paid} trade "
    "on {day}."
)
DROPPED_WORDS = (
    "Trade {number}: the {dropped} {paid} {each} you said was not used: the price is the "
    "total ÷ the quantity."
)

# The line for a trade sent whose price was compared with the ledger's market
# price, or could not be; None where nothing is said. "far from the market
# price" and "not compared with the market price" are the words to look for.
PRICE_WORDS: Mapping[PriceVerdict, str | None] = MappingProxyType(
    {
        PriceVerdict.FAR: (
            "Trade {number}: the price {price} {money} is far from the market price of "
            "{asset} in the ledger, {market} {market_money}{day} (about {times} times "
            "{way}). It is marked suspicious; check it before you confirm."
        ),
        PriceVerdict.WITHIN: None,
        PriceVerdict.NO_MARKET_PRICE: None,
        PriceVerdict.OTHER_MONEY: (
            "Trade {number}: the price was not compared with the market price: the trade is "
            "in {money}, the ledger's market price of {asset} is in {market_money}, and the "
            "two are never taken as one money."
        ),
        PriceVerdict.NO_MONEY: (
            "Trade {number}: the price was not compared with the market price: the money "
            "it was paid in is not settled yet."
        ),
        PriceVerdict.NO_PRICE: None,
        PriceVerdict.NOT_ASKED: (
            "Trade {number}: the price was not compared with the market price: the ledger "
            "could not be asked for it ({failure})."
        ),
    }
)

# Why a price was not compared with the market price, in a few words; None
# for the two outcomes that were compared.
NOT_CHECKED_WORDS: Mapping[PriceVerdict, str | None] = MappingProxyType(
    {
        PriceVerdict.FAR: None,
        PriceVerdict.WITHIN: None,
        PriceVerdict.NO_MARKET_PRICE: "no market price in the ledger",
        PriceVerdict.OTHER_MONEY: (
            "the market price is in {market_money} and the trade in {money}, never taken as "
            "one money"
        ),
        PriceVerdict.NO_MONEY: "the money the trade used is not settled yet",
        PriceVerdict.NO_PRICE: "the price is left empty",
        PriceVerdict.NOT_ASKED: "the ledger could not be asked for its market prices ({failure})",
    }
)

# The line for a card sent with cells left empty; "with empty fields" is the
# word to look for. The cells are said in the card's own words for them
# ("the fee and the fee's money", ``cell_words.cell_names``).
EMPTY_WORDS = (
    "Trade {number} was sent with empty fields: {fields}. It waits on the ledger's pending "
    "list; fill them in on the ledger's own page before you save it."
)

# The line for what the ledger found in the cells given of a card, its own words.
LEDGER_PROBLEM_WORDS = "Trade {number}: the ledger says: {message}"

# The ledger's code for a card whose total is not quantity times price.
MISMATCH_CODE = "TOTAL_VALUE_MISMATCH"

# The program's own line for a card the ledger took with that code, said before
# the ledger's own words; "cannot be saved yet" is the word to look for.
FIX_FIGURES_WORDS = (
    "Trade {number}: quantity × price does not match the total. The ledger took it, but it "
    "cannot be saved yet: on the ledger's page, choose Edit, put the figures right, then save it."
)

# The line for a card the ledger found nothing wrong with while some cell it
# would check is empty: never said as nothing found (72C1, 2026-11-25).
NOT_CHECKED_YET_WORDS = (
    "Trade {number}: the ledger cannot check it in full while {fields} {verb} empty; it checks "
    "again when you save."
)

# Added for a sell: whether enough was held is checked only once it is filled in.
SELL_NOT_CHECKED_WORDS = (
    " Whether you held enough to sell can be checked only once they are filled in."
)

# The line for three amounts that do not agree: the three figures, that they
# were sent as said, and that the program does not guess which is wrong.
DISAGREE_WORDS = (
    "Trade {number}: you said {quantity} at {price} for a total of {total}, but quantity × "
    "price is {product}. All three were sent as you said and all three are marked "
    "suspicious; the program does not guess which is wrong."
)

# The line for any other cell marked suspicious for being wrong, with its reason.
DOUBT_WORDS = "Trade {number}: {field} is marked suspicious: {reason}."

# The line for a trade whose time was said with another zone named; "was not
# converted" is the word to look for.
OTHER_ZONE_WORDS = (
    'Trade {number}: you said "{words}", another time zone. The time is written as said, '
    "in {zone}, the ledger's zone; it was not converted. Check it before you confirm."
)

# The cells whose emptiness keeps the ledger from checking a card in full:
# the day, the amounts and the money used (72C1, "the holdings cannot be checked").
_CHECKED_ONLY_WHEN_GIVEN = ("occurredDate", "quantity", "price", "totalValue", "quoteAssetId")

# The endings after which a guessed money is said: a trade waits, or may.
_SAYS_GUESSES = frozenset({RecordEnding.SENT, RecordEnding.PARTLY_SENT, RecordEnding.MAYBE_SENT})

# The kinds of reminder the assistant says once recording ends: every kind
# the Record page says, for now. Take a kind off this list to stop saying
# it, for example the numbers no trade used, which a "一" such as that of
# "一股是69.75美金" or "再买一个65000" still raises.
SPOKEN_REMINDERS: frozenset[IssueKind] = REMINDER_KINDS

# The endings after which the reminders are said: a proposal was sent,
# the ledger turned it down, or nothing was sent.
_SAYS_REMINDERS = frozenset(
    {
        RecordEnding.SENT,
        RecordEnding.PARTLY_SENT,
        RecordEnding.LEDGER_REFUSED,
        RecordEnding.MAYBE_SENT,
        RecordEnding.NOTHING_TO_SEND,
    }
)


def reply_for(recorded: Recorded, *, begun: bool = False) -> str:
    """What the program tells the user about ``recorded``.

    ``begun`` says this is the reply that begins the recording; the assets
    picked from the ledger's list are said then, and once it ends.
    """
    first = ENDING_WORDS[recorded.ending].format(
        question=_question(recorded), code=recorded.missing_money or "", reason=_reason(recorded)
    )
    lines = [
        first,
        *_guessed(recorded),
        *_rated(recorded),
        *_fee_money(recorded),
        *_other_zone(recorded),
        *_priced(recorded),
        *_cards(recorded),
    ]
    if begun or recorded.ending is not RecordEnding.ASKING:
        lines.extend(_named(recorded))
        lines.extend(_picked(recorded))
    lines.extend(_left_out(trade) for trade in recorded.left_out)
    lines.extend(_waiting(recorded))
    lines.extend(_turned_down(recorded))
    lines.extend(_reminders(recorded))
    return "\n".join(lines)


def _guessed(recorded: Recorded) -> list[str]:
    """One line for each trade sent whose money was guessed; none for a trade turned down."""
    if recorded.ending not in _SAYS_GUESSES:
        return []
    passed = (
        [check.outcome is CheckOutcome.PASSED for check in recorded.checks]
        if recorded.checks
        else [True] * len(recorded.numbers)
    )
    trades = recorded.progress.trades
    lines: list[str] = []
    for number, waits in zip(recorded.numbers, passed, strict=True):
        state = trades[number - 1]
        record = state.record if state.record is not None else state.card
        if not waits or record is None or record.inferred_from is None:
            continue
        source = record.inferred_from
        inferred = record.inferred
        if state.card is not None:
            # A guessed money sent empty is not said as used.
            sent = recorded.trades[recorded.numbers.index(number)]
            inferred = frozenset(
                one
                for one in inferred
                if (sent.quote if one is Inferred.QUOTE else sent.fee_asset) is not None
            )
        if inferred not in GUESSED_WORDS:
            continue
        words = GUESSED_WORDS if source.own_money is None else OWN_MONEY_WORDS
        lines.append(
            words[inferred].format(
                number=number, money=source.guessed, asset=source.asset, last_money=source.money
            )
        )
    return lines


def _cards(recorded: Recorded) -> list[str]:
    """The lines for each card waiting: its empty cells, what the ledger found, its doubts."""
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        card = recorded.trades[place]
        check = recorded.checks[place] if len(recorded.checks) == len(recorded.trades) else None
        lines.extend(_card_lines(recorded, number, card, check))
    return lines


def _card_lines(
    recorded: Recorded, number: int, card: TradeCard, check: TradeCheck | None
) -> list[str]:
    lines: list[str] = []
    state = recorded.progress.trades[number - 1]
    found = state.card
    if found is not None:
        doubts = [(mark, Doubt.of(mark.reason or "")) for mark in found.doubts]
        if any(doubt is Doubt.DISAGREE for _, doubt in doubts):
            lines.append(_disagree_line(number, state.draft, found.quote))
        for mark, doubt in doubts:
            reason = mark.reason or ""
            if doubt is Doubt.DISAGREE or reason.startswith(FAR_REASON_START):
                continue
            lines.append(
                DOUBT_WORDS.format(
                    number=number, field=cell_names((mark.field.value,)), reason=reason
                )
            )
    problem = check.problem if check is not None else None
    if card.complete:
        if problem is not None:
            lines.extend(_problem_lines(number, problem))
        return lines
    lines.append(EMPTY_WORDS.format(number=number, fields=cell_names(card.missing)))
    if problem is not None:
        lines.extend(_problem_lines(number, problem))
        return lines
    unchecked = [name for name in card.missing if name in _CHECKED_ONLY_WHEN_GIVEN]
    if unchecked:
        words = NOT_CHECKED_YET_WORDS.format(
            number=number, fields=cell_names(unchecked), verb="is" if len(unchecked) == 1 else "are"
        )
        if card.side is Side.SELL:
            words += SELL_NOT_CHECKED_WORDS
        lines.append(words)
    return lines


def _problem_lines(number: int, problem: LedgerProblem) -> list[str]:
    """What the ledger found in a card it took: the program's own line first for a total
    that does not agree, chosen by the ledger's code alone; then the ledger's own words."""
    lines = []
    if problem.code == MISMATCH_CODE:
        lines.append(FIX_FIGURES_WORDS.format(number=number))
    lines.append(LEDGER_PROBLEM_WORDS.format(number=number, message=problem.message))
    return lines


def _disagree_line(number: int, draft: TradeDraft, quote: str | None) -> str:
    """The three figures said that do not agree, and quantity times price, in ``quote``.

    The figures are the cells' reason's (``card_record.disagree_figures``),
    so the reply and the card say the same product. A draft doubted for
    three amounts that disagree has all three said.
    """
    if draft.quantity is None or draft.price is None or draft.total is None:
        raise ValueError("three amounts disagree only when all three were said")
    figures = disagree_figures(draft.quantity, draft.price, draft.total, quote)
    return DISAGREE_WORDS.format(
        number=number,
        quantity=figures.quantity,
        price=figures.price,
        total=figures.total,
        product=figures.product,
    )


def _waiting_trades(recorded: Recorded) -> list[tuple[int, int]]:
    """Each trade sent that waits in the ledger, or may: its place among those sent, its number."""
    if recorded.ending not in _SAYS_GUESSES:
        return []
    passed = (
        [check.outcome is CheckOutcome.PASSED for check in recorded.checks]
        if recorded.checks
        else [True] * len(recorded.numbers)
    )
    return [
        (place, number)
        for place, (number, waits) in enumerate(zip(recorded.numbers, passed, strict=True))
        if waits
    ]


def _rated(recorded: Recorded) -> list[str]:
    """The lines for each trade waiting that was paid in another money than its asset's own."""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        note = recorded.marked[place].rate
        if note is not None:
            lines.extend(rate_lines(number, recorded.trades[place].asset, note))
    return lines


def _fee_money(recorded: Recorded) -> list[str]:
    """One line for each trade waiting whose fee's money is not the money it was paid in."""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        mark = recorded.marked[place].marks.on(Field.FEE_ASSET_ID)
        if mark is None or mark.kind is not MarkKind.SUSPICIOUS or mark.reason is None:
            continue
        if FEE_MONEY_REASON_START not in mark.reason:
            continue
        field = cell_names((mark.field.value,))
        lines.append(DOUBT_WORDS.format(number=number, field=field, reason=mark.reason))
    return lines


def _other_zone(recorded: Recorded) -> list[str]:
    """One line for each trade waiting whose time is marked for another zone said."""
    if len(recorded.marked) != len(recorded.numbers):
        return []
    words = recorded.progress.other_zone
    if words is None:
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        marks = recorded.marked[place].marks
        mark = marks.on(Field.OCCURRED_TIME) or marks.on(Field.OCCURRED_DATE)
        if mark is None or mark.kind is not MarkKind.SUSPICIOUS or mark.reason is None:
            continue
        if f'{OTHER_ZONE_REASON_START} "{words}"' not in mark.reason:
            continue
        zone = recorded.progress.setting.zone
        lines.append(OTHER_ZONE_WORDS.format(number=number, words=words, zone=zone))
    return lines


def rate_lines(number: int, asset: str, note: RateNote) -> list[str]:
    """The lines about trade ``number``, paid in another money than ``asset``'s own."""
    said = note.said
    fields: dict[str, object] = {
        "number": number,
        "asset": asset,
        "paid": said.paid,
        "money": said.money,
        "rate": written(note.rate),
        "said": written(said.amount),
        "each": note.each,
        "things": "shares" if note.each == "a share" else asset,
    }
    lines = [RATE_WORDS.format(**fields), WITHOUT_FX_FEE.format(**fields)]
    source = said.guessed_from
    if source is not None and source.own_money is not None:
        lines.append(OWN_RATE_GUESS_WORDS.format(**fields, last_money=source.money))
    elif source is not None:
        lines.append(RATE_GUESS_WORDS.format(**fields))
    ledger = note.ledger
    if ledger is not None and ledger.outcome is LedgerRateOutcome.COMPARED:
        lines.append(_compared_line(fields, ledger))
    else:
        lines.extend(_reference_lines(fields, note))
    market = note.market
    if market is not None and market.verdict is PriceVerdict.FAR and market.market is not None:
        shown = market.market
        lines.append(
            SAID_FAR_WORDS.format(
                **fields,
                market=written(shown.price.amount),
                day=f" on {shown.day.isoformat()}" if shown.day else "",
                times=format(market.times, "f") if market.times is not None else "",
                way="higher" if market.higher else "lower",
            )
        )
    if note.dropped_disagrees and said.dropped is not None:
        lines.append(DROPPED_WORDS.format(**fields, dropped=written(said.dropped)))
    return lines


def _reference_lines(fields: Mapping[str, object], note: RateNote) -> list[str]:
    """The lines on the rate compared with the last trade paid the same way, or with none;
    first, when the ledger has a tool for its exchange rates, why not with the ledger's."""
    lines: list[str] = []
    ledger = note.ledger
    asked = ledger is not None and ledger.outcome is not LedgerRateOutcome.NO_TOOL
    if ledger is not None and asked:
        lines.append(_not_the_ledgers_line(fields, ledger, note))
    reference = note.reference
    if reference is None:
        lines.append(NO_REFERENCE_WORDS.format(**fields))
    elif note.reference_far:
        day = reference.day.isoformat()
        lines.append(FAR_RATE_WORDS.format(**fields, reference=written(reference.rate), day=day))
    elif asked:
        day = reference.day.isoformat()
        lines.append(CLOSE_RATE_WORDS.format(**fields, reference=written(reference.rate), day=day))
    return lines


def _not_the_ledgers_line(
    fields: Mapping[str, object], ledger: LedgerRateNote, note: RateNote
) -> str:
    """Why the rate was not compared with the ledger's own exchange rate."""
    outcome = ledger.outcome
    if outcome is LedgerRateOutcome.OLDER_THAN_TRADE:
        assert ledger.picked is not None and note.reference is not None
        return OLDER_LEDGER_RATE_WORDS.format(
            **fields,
            ledger_day=ledger.picked.day.isoformat(),
            trade_day=note.reference.day.isoformat(),
        )
    if outcome is LedgerRateOutcome.NOT_READ:
        why = f" ({ledger.why})" if ledger.why else ""
        return LEDGER_RATE_NOT_READ_WORDS.format(**fields, why=why)
    if outcome is LedgerRateOutcome.REFUSED:
        message = (ledger.message or "").rstrip(".")
        return LEDGER_RATE_REFUSED_WORDS.format(**fields, message=message)
    return NO_LEDGER_RATE_WORDS.format(
        **fields, day=ledger.day.isoformat(), when=_no_day_words(ledger)
    )


def _compared_line(fields: Mapping[str, object], ledger: LedgerRateNote) -> str:
    """The line on a rate compared with the ledger's own exchange rate."""
    picked = ledger.picked
    assert picked is not None and ledger.gap is not None
    row = picked.row
    when = ""
    if ledger.long_ago:
        when += f"; the ledger's rate is {ledger.days_apart} days older than the trade"
    when += _no_day_words(ledger)
    shown = {
        **fields,
        "day": picked.day.isoformat(),
        "source": row.where_from,
        "base": row.base_code,
        "stored": row.rate,
        "quote": row.quote_code,
        "converted": written(picked.converted),
        "percent": format(gap_in_a_hundred(ledger.gap), "f"),
        "limit": written(ledger.limit) if ledger.limit is not None else "",
        "when": when,
    }
    words = LEDGER_RATE_FAR_WORDS if ledger.far else LEDGER_RATE_WORDS
    return words.format(**shown)


def _no_day_words(ledger: LedgerRateNote) -> str:
    """The words for a trade that said no day, compared as of today; none otherwise."""
    if ledger.day_said:
        return ""
    return f"; no day was said for this trade, so it was compared as of today, {ledger.day}"


def _priced(recorded: Recorded) -> list[str]:
    """One line for each trade waiting whose price was far, or was not compared.

    A trade paid in another money than its asset's own says nothing of its
    price in the money paid against a market price in another money: the
    price said in the asset's own money was compared instead.
    """
    if len(recorded.marked) != len(recorded.numbers):
        return []
    lines: list[str] = []
    for place, number in _waiting_trades(recorded):
        trade = recorded.trades[place]
        marked = recorded.marked[place]
        if marked.rate is not None and marked.price.verdict is PriceVerdict.OTHER_MONEY:
            continue
        line = price_line(number, trade.asset, recorded.marked[place].price)
        if line is not None:
            lines.append(line)
    return lines


def price_line(number: int, asset: str, check: PriceCheck) -> str | None:
    """The line about trade ``number``'s price against the market price; ``None`` for none."""
    words = PRICE_WORDS[check.verdict]
    return None if words is None else words.format(**_price_fields(number, asset, check))


def _price_fields(number: int, asset: str, check: PriceCheck) -> dict[str, object]:
    """What the words about ``check`` are filled in with."""
    market = check.market
    return {
        "number": number,
        "asset": asset,
        "price": format(check.price, "f") if check.price is not None else "",
        "money": check.money or "",
        "market": format(market.price.amount, "f") if market is not None else "",
        "market_money": market.price.currency if market is not None else "",
        "day": f" on {market.day.isoformat()}" if market is not None and market.day else "",
        "times": format(check.times, "f") if check.times is not None else "",
        "way": "higher" if check.higher else "lower",
        "failure": check.failure or "",
    }


def not_checked_words(check: PriceCheck) -> str | None:
    """Why the price was not compared, in a few words; ``None`` when it was."""
    words = NOT_CHECKED_WORDS[check.verdict]
    return None if words is None else words.format(**_price_fields(0, "", check))


def price_check_words(check: PriceCheck) -> str:
    """What came of comparing the price, in a few words.

    Example: "far from the market price: 64880 USDT on 2026-11-24, about 68
    times lower"; "not compared: the ledger could not be asked ...".
    """
    if check.verdict.compared:
        start = "far from" if check.verdict is PriceVerdict.FAR else "within reach of"
        fields = _price_fields(0, "", check)
        return (
            f"{start} the market price: {fields['market']} {fields['market_money']}"
            f"{fields['day']}, about {fields['times']} times {fields['way']}"
        )
    if check.verdict is PriceVerdict.NO_MARKET_PRICE:
        return NOT_CHECKED_WORDS[check.verdict] or ""
    return f"not compared: {not_checked_words(check)}"


def _named(recorded: Recorded) -> list[str]:
    """One line for each name the program matched itself, saying where it took it from."""
    progress = recorded.progress
    lines: list[str] = []
    for outcome in progress.names:
        found = outcome.found
        if not isinstance(found, NameMatched):
            continue
        named = named_asset(found.code, _name_of(progress, found.code))
        day = found.source.day.isoformat() if found.source.day is not None else ""
        words = NAMED_WORDS[found.source.by]
        lines.append(words.format(said=outcome.word, named=named, day=day))
    return lines


def _picked(recorded: Recorded) -> list[str]:
    """One line for each asset the model picked from the ledger's list."""
    progress = recorded.progress
    lines: list[str] = []
    for found in progress.picks:
        if found.code is None:
            continue
        named = named_asset(found.code, _name_of(progress, found.code))
        said = (found.said or found.word).strip()
        lines.append(PICKED_WORDS.format(said=said, named=named))
    return lines


def _name_of(progress: Progress, code: str) -> str | None:
    """The name the asset table gives ``code``; ``None`` when it has none."""
    coin = progress.setting.assets.find(code)
    return coin.name if coin is not None else None


def _question(recorded: Recorded) -> str:
    question = recorded.question
    if question is None:
        return ""
    again = f"(Asked again: {question.again}) " if question.again is not None else ""
    return "\n".join((again + question.text, *question.choices, *question.notes))


def _reason(recorded: Recorded) -> str:
    progress = recorded.progress
    if recorded.failure is not None:
        return recorded.failure.message
    if recorded.ending is RecordEnding.STOPPED:
        return "; ".join(
            report.kind.value + (f": {report.evidence}" if report.evidence else "")
            for report in progress.stopped
        )
    if recorded.ending is RecordEnding.REFUSED and progress.refused is not None:
        return progress.refused.value
    failure = progress.failure
    if recorded.ending is RecordEnding.MODEL_FAILED and failure is not None:
        detail = str(failure.error) if failure.error is not None else ", ".join(failure.problems)
        return f"{failure.step.value}: {detail}"
    return ""


def _left_out(trade: LeftOutTrade) -> str:
    quantity = format(trade.quantity, "f") if trade.quantity is not None else ""
    return LEFT_OUT_WORDS[trade.why].format(
        number=trade.number,
        code=" or ".join(trade.codes) if trade.codes else trade.code or "",
        reason=trade.reason or "",
        quantity=quantity,
        unit=trade.unit or "",
        asset=trade.code or "the asset traded",
    )


def _reminders(recorded: Recorded) -> list[str]:
    """One line for each reminder to say, once recording ended with a proposal or none."""
    ledger = recorded.progress.setting.assets.from_ledger
    return [
        f"Reminder: {reminder_text(issue, ledger=ledger)}" for issue in spoken_reminders(recorded)
    ]


def spoken_reminders(recorded: Recorded) -> tuple[Issue, ...]:
    """The reminders the reply for ``recorded`` says, in the order said; none for most endings."""
    if recorded.ending not in _SAYS_REMINDERS:
        return ()
    return tuple(
        issue
        for issue in recorded.progress.reminders
        if issue.kind in SPOKEN_REMINDERS and not _held_by(issue, recorded.left_out)
    )


def _held_by(issue: Issue, left_out: tuple[LeftOutTrade, ...]) -> bool:
    """Whether ``issue`` is the reminder that held a trade back, said in that trade's line."""
    return issue.kind is IssueKind.UNIT_NOT_THE_COIN and any(
        trade.why is LeftOut.QUANTITY_IN_OTHER_UNIT and issue.draft == trade.number - 1
        for trade in left_out
    )


def _waiting(recorded: Recorded) -> list[str]:
    """When only part was taken, one line for each trade that waits in the ledger."""
    if recorded.ending is not RecordEnding.PARTLY_SENT:
        return []
    return [
        f"Trade {number} waits in the ledger to be confirmed ({check.proposal_id})."
        for number, check in zip(recorded.numbers, recorded.checks, strict=True)
        if check.outcome is CheckOutcome.PASSED
    ]


def _turned_down(recorded: Recorded) -> list[str]:
    """One line for each trade the ledger's check turned down, with the ledger's sentence."""
    if not recorded.checks:
        return []
    return [
        f"Trade {number}: {check.message}"
        for number, check in zip(recorded.numbers, recorded.checks, strict=True)
        if check.outcome is CheckOutcome.FAILED
    ]
