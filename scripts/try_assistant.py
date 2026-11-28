"""Try the assistant by hand: say one or more things, see every step it takes.

    .venv/bin/python scripts/try_assistant.py "我现在手里有哪些币"
    .venv/bin/python scripts/try_assistant.py "我10月一共买了多少钱的币" "那9月呢"
    .venv/bin/python scripts/try_assistant.py "What do I hold?" "And which assets are there?"
    .venv/bin/python scripts/try_assistant.py "今天下午OKX 25U买了点ETH" "下午3点" "手续费0.01 USDT"
    .venv/bin/python scripts/try_assistant.py --save "Bought 0.02 BTC at 94900 at 9:40, fee 2 USDT."
    .venv/bin/python scripts/try_assistant.py --clock "What do I hold?"
    .venv/bin/python scripts/try_assistant.py --names-file /tmp/names.json "买了2股小可" "KO"
    .venv/bin/python scripts/try_assistant.py --help

Each argument is one thing the user says, in order, in one chat. They are
sent to the model the settings name (by default ``qwen2.5:7b`` on this
machine's Ollama), with the fake ledger and its demo book behind the tools
(``ledger.demo_book``: the invented book with more assets, among them
shares with Chinese names, and buys in August 2026), and its cash
(``ledger.demo_cash``: opening amounts of USDT and US dollars that every
trade then moves), with a euro and the money each of the demo book's own
assets is priced in (``ledger.demo_euro``), so a share bought for euros
goes with its rate. For each thing said
it prints which way it went (the model chose the
tools, it was taken as the answer to the question waiting, or the program
took over after two wrong steps), after a line "read as: ..." when the
words were tidied first (number words and a time said in Chinese written
in digits, as the assistant reads them); for each step, what the model asked for
and with what, and what was handed back, or why the call was a wrong step,
or that it was not run because its step went to recording. A read tool's
call is followed by the table the program laid out of what the ledger
found: the header first (the days, the asset and the side it was looked up
with, and anything the model asked for that was not used), then one line a
row, every figure as the ledger gave it. When a trade is
recorded, it prints how many times the recording asked the model (counted
apart from the steps), then, when recording began, one line for each name
of an asset handed to the model to pick from the ledger's list ("asset
picked: ..." with the code taken, or "asset not picked: ..." with why),
the table of the trades sent, laid out from the
proposal itself, each trade followed by where its two moneys came from
("money: price said, fee said"; "said" when the user said it, "inferred
from <trade> on <day>" when the program guessed it from the ledger's last
trade of the asset, "own currency of <asset> (last trade <trade> on <day>
used <money>)" when that trade used neither USDT nor US dollars and the
program took the asset's own currency in the ledger, "only money" when
no word for money was said and the ledger prices in one money; a fee of
zero is in the price's money and says the same), and one line from the
program saying what reached the ledger ("sent to the ledger: nothing" when
nothing did). Each trade's
money line is followed by its marks ("marks: price: suspicious (...);
totalValue: computed (...)", or "marks: none") and what came of comparing
its price with the ledger's market price ("price check: far from ...",
"within reach of ...", "no market price in the ledger" or "not compared:
..."), and, for a trade paid in another money than its asset's own, the
rate sent ("rate: 1.0859375 USD for 1 EUR, from the 69.5 USD a share
said (2 × 69.5 ÷ 128); compared with: ..."); then who wrote
the last words ("words by: the model", or the program, and when the
model's words were withheld, why), the assistant's last words and how it
ended; a change or a deletion sent prints, after the last words, the trade
before and after or the trade to delete (``edit_words.change_lines``),
which the page shows as a table and the reply no longer says; just
before the ending, when a question waits for its answer, what it asks
about ("asked about: time", the cell's name; "new-coin" when it asks
whether a word is a coin; "which-cell" when it asks which value is
wrong; "price-in-USD" when it asks the price of one share in the asset's own
money). After the steps, when it came up, a line for money moved that is
recorded by hand ("money moved, to record by hand: deposits"), and what
the ledger said of its cash: "cash balances: counted up to <day>" with one
line a money as the ledger gave it, or that it has no tool for them, or
could not be asked.
``LEDGER_HAND_ASSISTANT_STEPS``
says how many times the model may be asked in one turn (six by default),
``LEDGER_HAND_PRICE_GAP_TIMES`` how many times apart a price and the
market price are far (five by default), and ``LEDGER_HAND_RATE_GAP_PERCENT``
how far apart, in a hundred, a rate and the last such rate are (ten by
default).
When a question waits, the next argument is its answer.

"Now" is the invented book's fixed moment, 24 November 2026, 23:55 in
Budapest, since the demo book's trades are written against it; ``--clock`` takes the
machine's clock and zone instead. Which "now" is used is printed first.
``--save`` or ``--reject`` saves or rejects, once everything is said, every
proposal still pending in the fake ledger, as the person would on the
ledger's own page, and prints how many trades the book holds before and
after, the trades added, and each trade changed (before and after) or
deleted. The options come before the sentences.
``--names-file PATH`` reads and keeps the user's answers to "which asset"
in the file at PATH (the same plain JSON the assistant page keeps in the
data folder, read as the demo ledger's answers): a name answered with a
code is matched at once the next time. Without it no such file is read or
written. ``LEDGER_HAND_NAME_TABLE`` says whether a name is matched by the
program's table of common company names (off by default).
``--help`` or ``-h``, given alone, prints this text and does nothing else.

The assistant runs on whichever plug the settings choose: with the cloud
or the deepseek plug, what is said and what the tools hand back (taken
from the demo ledger) is sent to that service, and the model line names
the model asked there. Nothing is written to disk but the file
``--names-file`` names.

Exit status: 0 everything said was done, or the user was told why not (the
model answered, a question waits, a proposal was sent, or nothing was sent
and the program said why), or this text was printed; 1 something said was
not: the model or the ledger failed, the step limit was reached, or the
program took over and still could not do it; 2 the script could not start:
nothing to say, an option given twice or both of ``--save`` and
``--reject``, ``--names-file`` with no path after it, a setting is wrong
or does not fit the plug it chooses (a cloud plug without its key, say),
or the machine's zone is not a zone name the program takes.
"""

from __future__ import annotations

import enum
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import TextIO

import tzlocal

from ledger_hand.assistant.edit_words import change_lines
from ledger_hand.assistant.lookups import lookup_lines
from ledger_hand.assistant.outcome import (
    Chat,
    Ending,
    NotRunCall,
    RefusedCall,
    Step,
    TurnResult,
)
from ledger_hand.assistant.results import not_done_text
from ledger_hand.core.arithmetic import written
from ledger_hand.core.card_record import CardRecord
from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.followup import AskCell, AskSaidPrice, ConfirmCoin
from ledger_hand.core.ledger_rate import LedgerRateOutcome
from ledger_hand.core.ledger_records import TradeFacts, TradeFilter
from ledger_hand.core.marks import TradeMarks
from ledger_hand.core.proposals import ProposalStatus, TradeCheck
from ledger_hand.core.trade import Inferred, InferredFrom, TradeRecord
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.core.zones import is_zone_name
from ledger_hand.extraction.asset_picking import AssetPick
from ledger_hand.flows.asset_names import NamesFile
from ledger_hand.flows.cell_words import EMPTY_CELL, cell_names, with_money
from ledger_hand.flows.conversation import AssistantChat, Route, Said, say
from ledger_hand.flows.progress import DEFAULT_TUNING, Asked, TradeState, Tuning
from ledger_hand.flows.record_words import price_check_words
from ledger_hand.flows.recorded import Recorded
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro_rates
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.connect import connect_model
from ledger_hand.ports import ModelPort
from ledger_hand.settings import (
    DEFAULT_PRICE_GAP_TIMES,
    DEFAULT_RATE_GAP_PERCENT,
    SettingsError,
    effective_settings,
    load_assistant_steps,
    load_model_settings,
    load_name_table,
    load_price_gap_times,
    load_rate_gap_percent,
)

_ASKING_FOR_HELP = frozenset({"--help", "-h"})
_CLOCK = "--clock"
_NAMES_FILE = "--names-file"


class Afterwards(enum.Enum):
    """What is done, once everything is said, with the proposals still pending."""

    SAVE = "--save"
    REJECT = "--reject"


_OPTIONS = frozenset({_CLOCK, _NAMES_FILE, *(option.value for option in Afterwards)})


def main(
    arguments: Sequence[str],
    *,
    out: TextIO = sys.stdout,
    model: ModelPort | None = None,
    ledger: FakeLedger | None = None,
    max_steps: int | None = None,
    price_gap: Decimal | None = None,
    rate_gap: Decimal | None = None,
    name_table: bool | None = None,
) -> int:
    """Run the script; the keyword arguments stand in for the outside world in tests."""
    if len(arguments) == 1 and arguments[0] in _ASKING_FOR_HELP:
        print((__doc__ or "usage: scripts/try_assistant.py sentence...").strip(), file=out)
        return 0
    parsed = _options(arguments, out)
    if parsed is None:
        return 2
    on_the_clock, afterwards, sentences, names_place = parsed
    moment = _moment(out) if on_the_clock else (INVENTED_NOW, INVENTED_ZONE, "the invented book's")
    if moment is None:
        return 2
    now, zone, whose = moment
    given = _Given(model, max_steps, price_gap, rate_gap, name_table)
    taken = given if model is not None and max_steps is not None else _with_settings(given, out)
    if taken is None or taken.model is None or taken.max_steps is None:
        return 2
    model, max_steps = taken.model, taken.max_steps
    # The demo ledger takes cards with cells left empty, as the real one does now,
    # has the ledger's tool for cash balances (``demo_cash``), a euro and two made-up
    # exchange rates (``demo_euro``).
    ledger = ledger or demo_ledger_with_euro_rates()
    print(f"now:    {now.isoformat()} in {zone} ({whose} moment)", file=out)
    print(f"model:  {getattr(model, 'name', None) or _model_name()}", file=out)
    print(f"ledger: {type(ledger).__name__}; at most {max_steps} steps a turn", file=out)
    state = AssistantChat()
    all_well = True
    for words in sentences:
        said = say(
            state,
            words,
            model=model,
            ledger=ledger,
            now=now,
            zone=zone,
            max_steps=max_steps,
            tuning=taken.tuning,
            price_gap=taken.price_gap or DEFAULT_PRICE_GAP_TIMES,
            rate_gap=taken.rate_gap or DEFAULT_RATE_GAP_PERCENT,
            name_table=taken.name_table,
            names=NamesFile(names_place, LedgerKind.DEMO) if names_place is not None else None,
        )
        show_said(words, said, out)
        all_well = all_well and said.well_ended
        state = said.state
    if afterwards is not None:
        _then(afterwards, state.chat, ledger, out)
    return 0 if all_well else 1


@dataclass(frozen=True)
class _Given:
    """The parts a test hands in, or the settings give; ``None`` where neither has yet."""

    model: ModelPort | None
    max_steps: int | None
    price_gap: Decimal | None
    rate_gap: Decimal | None
    name_table: bool | None
    tuning: Tuning = DEFAULT_TUNING


def _with_settings(given: _Given, out: TextIO) -> _Given | None:
    """``given``, each part not handed in taken from the settings; ``None`` when refused."""
    built = _model_and_steps(out)
    if built is None:
        return None
    return _Given(
        model=given.model or built[0],
        max_steps=given.max_steps or built[1],
        tuning=built[2],
        price_gap=given.price_gap if given.price_gap is not None else built[3],
        rate_gap=given.rate_gap if given.rate_gap is not None else built[4],
        name_table=given.name_table if given.name_table is not None else built[5],
    )


def _options(
    arguments: Sequence[str], out: TextIO
) -> tuple[bool, Afterwards | None, list[str], Path | None] | None:
    """The options at the front, then the sentences; ``None`` when they cannot be taken."""
    given: list[str] = []
    names_place: Path | None = None
    taken = 0
    while taken < len(arguments) and arguments[taken] in _OPTIONS:
        given.append(arguments[taken])
        if arguments[taken] == _NAMES_FILE:
            if taken + 1 >= len(arguments):
                print(f"{_NAMES_FILE} needs the path of a file after it", file=out)
                return None
            names_place = Path(arguments[taken + 1])
            taken += 1
        taken += 1
    sentences = list(arguments[taken:])
    afterwards = [option for option in Afterwards if option.value in given]
    if len(set(given)) != len(given) or len(afterwards) > 1:
        print(
            f"give each option once, and only one of {Afterwards.SAVE.value} and "
            f"{Afterwards.REJECT.value}",
            file=out,
        )
        return None
    if not sentences:
        print("nothing to say: give one or more sentences", file=out)
        return None
    return _CLOCK in given, (afterwards[0] if afterwards else None), sentences, names_place


def _moment(out: TextIO) -> tuple[datetime, str, str] | None:
    """The machine's clock and zone, if the program takes the zone's name as it stands."""
    try:
        name = tzlocal.get_localzone_name()
    except (LookupError, OSError, ValueError):
        name = None
    if name is None or not is_zone_name(name):
        print("cannot tell the machine's time zone by a name the program takes", file=out)
        return None
    return datetime.now(timezone.utc), name, "the machine's"


def _model_and_steps(
    out: TextIO,
) -> tuple[ModelPort, int, Tuning, Decimal, Decimal, bool] | None:
    try:
        settings = effective_settings(load_model_settings())
        steps = load_assistant_steps()
        gap = load_price_gap_times()
        rates = load_rate_gap_percent()
        table = load_name_table()
        model = connect_model(settings)
    except SettingsError as error:
        print(f"setting refused: {error}", file=out)
        return None
    return model, steps, tuning_from(settings), gap, rates, table


def _model_name() -> str:
    """The model the settings name, or a word saying it is not known."""
    try:
        return effective_settings(load_model_settings()).model
    except SettingsError:
        return "unknown"


def show_said(words: str, said: Said, out: TextIO) -> None:
    """Print one thing said: the way it went, each step, the recording, the last words."""
    print(f"\nyou said: {words}", file=out)
    if said.read_as is not None and said.read_as.changed:
        print(f"read as: {said.read_as.text}", file=out)
    print(f"route: {said.route.value}", file=out)
    turn = said.turn
    for number, step in enumerate(turn.steps if turn is not None else (), start=1):
        _show_step(number, step, out)
    for line in cash_lines(said):
        print(line, file=out)
    recorded = said.recorded
    if recorded is not None:
        _show_recording(said, recorded, out)
    failure = turn.failure if turn is not None else None
    if recorded is not None and recorded.failure is not None:
        failure = recorded.failure
    if failure is not None:
        print(f"failure: {type(failure).__name__}: {failure}", file=out)
    if said.edited is not None and said.edited.failure is not None:
        failure = said.edited.failure
        print(f"failure: {type(failure).__name__}: {failure}", file=out)
    _show_end(said, out)


def _show_recording(said: Said, recorded: Recorded, out: TextIO) -> None:
    """Print the recording: its calls, the names picked, and each trade sent with its marks."""
    asked = len(recorded.progress.calls)
    print(
        f"recording: {asked} call(s) to the model for this passage so far, apart from the steps",
        file=out,
    )
    if said.route is not Route.ANSWER:
        for found in recorded.progress.picks:
            print(f"  {pick_line(found)}", file=out)
    marked = recorded.marked if len(recorded.marked) == len(recorded.trades) else ()
    for place, (number, trade) in enumerate(zip(recorded.numbers, recorded.trades, strict=True)):
        print(f"  trade {number}: {trade_line(trade)}", file=out)
        print(f"    {money_line(recorded.progress.trades[number - 1])}", file=out)
        if marked:
            print(f"    {marks_line(marked[place].marks)}", file=out)
            print(f"    price check: {price_check_words(marked[place].price)}", file=out)
            note = marked[place].rate
            if note is not None:
                print(f"    {rate_line(note)}", file=out)
        check = recorded.checks[place] if len(recorded.checks) == len(recorded.trades) else None
        empty = empty_line(trade, check)
        if empty is not None:
            print(f"    {empty}", file=out)


def cash_lines(said: Said) -> list[str]:
    """The money moved said that is recorded by hand, and the ledger's cash balances laid out.

    For example "cash balances: counted up to 2026-11-24", then one line a
    money, "  USDT (Tether): 140080.18724 USDT", as the ledger gave it.
    """
    lines: list[str] = []
    if said.manual is not None:
        kinds = ", ".join(kind.value for kind in said.manual.kinds)
        beside = "; a trade was spoken of beside it" if said.manual.with_trade else ""
        lines.append(f"money moved, to record by hand: {kinds}{beside}")
    seen = said.cash_seen
    if seen is None:
        return lines
    if seen.tool is False:
        lines.append("cash balances: the ledger has no tool for them")
    elif seen.failure is not None:
        lines.append(f"cash balances: the ledger could not be asked ({seen.failure.code})")
    elif seen.balances is not None and seen.shown:
        lines.append(f"cash balances: counted up to {seen.balances.day.isoformat()}")
        lines += [
            f"  {row.code} ({row.name}): {format(row.balance, 'f')} {row.code}"
            for row in seen.balances.balances
        ]
    else:
        lines.append("cash balances: the ledger has a tool for them")
    return lines


def pick_line(found: AssetPick) -> str:
    """One name handed to the model to pick an asset: what was taken, or why nothing was."""
    if found.code is not None:
        return f'asset picked: "{found.word}" -> {found.code} (the model picked out "{found.said}")'
    return f'asset not picked: "{found.word}" ({found.miss.value if found.miss else "no reason"})'


def _show_end(said: Said, out: TextIO) -> None:
    """Print what reached the ledger, who wrote the last words, them, the ending, what is asked."""
    turn, recorded = said.turn, said.recorded
    sent = said.sent
    to_ledger = f"{sent.proposal}, {sent.trades} trade(s)" if sent is not None else "nothing"
    edit_sent = said.edit_sent
    if edit_sent is not None:
        to_ledger = f"{edit_sent.proposal}, {edit_sent.kind.value} of {edit_sent.trade}"
    print(f"sent to the ledger: {to_ledger}", file=out)
    by_the_model = recorded is None and said.edited is None and turn is not None
    print(f"words by: {_words_by(turn) if by_the_model else 'the program'}", file=out)
    print(f"assistant: {said.reply or '-'}", file=out)
    edited = said.edited
    if edit_sent is not None and edited is not None and edited.before is not None:
        for line in change_lines(edited.before, edited.after):
            print(line, file=out)
    question = recorded.question if recorded is not None else None
    if question is not None:
        print(f"asked about: {asked_about(question.asked)}", file=out)
    print(f"ending: {_ending(said)}", file=out)


def asked_about(asked: Asked) -> str:
    """What a question asks about, in one word: a cell's name, ``new-coin`` or ``which-cell``.

    The price of one unit in the asset's own money, for a trade paid in
    another money, is ``price-in-USD`` (its money named).
    """
    if isinstance(asked, AskCell):
        return asked.cell.value
    if isinstance(asked, ConfirmCoin):
        return "new-coin"
    if isinstance(asked, AskSaidPrice):
        return f"price-in-{asked.money}"
    return "which-cell"


def show_turn(said: str, result: TurnResult, out: TextIO) -> None:
    """Print one turn of the model alone: what was said, each step, the last words, the end."""
    print(f"\nyou said: {said}", file=out)
    for number, step in enumerate(result.steps, start=1):
        _show_step(number, step, out)
    if result.failure is not None:
        print(f"failure: {type(result.failure).__name__}: {result.failure}", file=out)
    print(f"words by: {_words_by(result)}", file=out)
    print(f"assistant: {result.reply or '-'}", file=out)
    print(f"ending: {result.ending.value}", file=out)


def _show_step(number: int, step: Step, out: TextIO) -> None:
    if not step.calls:
        print(f"step {number}: the model answered", file=out)
        return
    print(f"step {number}: the model asked for {len(step.calls)} tool(s)", file=out)
    for handled in step.calls:
        arguments = json.dumps(dict(handled.call.arguments), ensure_ascii=False)
        print(f"  {handled.call.name} {arguments}", file=out)
        if isinstance(handled, RefusedCall):
            print(
                f"    wrong step ({handled.misstep.kind.value}): {handled.misstep.detail}",
                file=out,
            )
        elif isinstance(handled, NotRunCall):
            if handled.result == not_done_text():
                print("    not run: one change or deletion at a time", file=out)
            else:
                print("    not run: its step went to recording", file=out)
        else:
            if handled.dropped:
                print(f"    dropped, unread: {', '.join(handled.dropped)}", file=out)
            print(f"    handed back: {handled.result}", file=out)
            if handled.lookup is not None:
                print("    table:", file=out)
                for line in lookup_lines(handled.lookup):
                    print(f"      {line}", file=out)


def _words_by(result: TurnResult) -> str:
    """Who wrote the last words of a turn: the model, or the program, and why."""
    if result.ending is not Ending.ANSWERED:
        return "the program"
    if result.withheld is not None:
        return f"the program (the model's words were withheld: {result.withheld.reason})"
    return "the model"


def _ending(said: Said) -> str:
    turn, recorded = said.turn, said.recorded
    if said.edited is not None:
        if said.route is Route.TAKEOVER and turn is not None:
            return f"{turn.ending.value}, taken over: {said.edited.ending.value}"
        return said.edited.ending.value
    if said.route is Route.TAKEOVER and turn is not None and recorded is not None:
        return f"{turn.ending.value}, taken over: {recorded.ending.value}"
    if recorded is not None:
        return recorded.ending.value
    return turn.ending.value if turn is not None else "-"


def trade_line(trade: TradeFacts | TradeCard) -> str:
    """One trade on one line, every figure as the proposal holds it, written out in full.

    A cell a card leaves empty is written ``EMPTY_CELL``; a figure with its
    money is said by ``with_money``.
    """
    price, total, fee = (
        with_money(_shown(value), money)
        for value, money in (
            (trade.price, trade.quote),
            (trade.total, trade.quote),
            (trade.fee, trade.fee_asset),
        )
    )
    return (
        f"{_when(trade)} {trade.side.value} {_shown(trade.quantity) or EMPTY_CELL} {trade.asset} "
        f"at {price}, total {total}, "
        f"fee {fee}, platform {trade.platform or '-'}, "
        f"note {trade.note or '-'}"
    )


def _shown(value: Decimal | None) -> str | None:
    return format(value, "f") if value is not None else None


def _when(trade: TradeFacts | TradeCard) -> str:
    """The trade's moment in full, its day alone when only the day is known, or ``EMPTY_CELL``."""
    if trade.occurred is None:
        return EMPTY_CELL
    return trade.occurred.date().isoformat() if trade.date_only else trade.occurred.isoformat()


def empty_line(card: TradeCard, check: TradeCheck | None) -> str | None:
    """The cells a card was sent with empty, and what the ledger said of it; ``None`` when whole.

    Example: "empty: fee, feeAssetId; the ledger: cannot be saved yet".
    """
    if card.complete:
        return None
    said = ""
    if check is not None and check.ready is not None:
        said = "; the ledger: " + ("can be saved" if check.ready else "cannot be saved yet")
        if check.problem is not None:
            said += f", it found {check.problem.code} ({check.problem.message})"
    return f"empty: {cell_names(card.missing)}{said}"


def money_line(trade: TradeState) -> str:
    """Where a trade's two moneys came from: said, guessed from the ledger, or the only one.

    A card's money left empty is ``empty``.
    """
    record = trade.record
    card = trade.card
    if record is None and card is not None:
        price = "empty" if card.quote is None else _card_source(card, Inferred.QUOTE)
        fee = "empty" if card.fee_coin is None else _card_source(card, Inferred.FEE_COIN)
        return f"money: price {price}, fee {fee}"
    if record is None:
        return "money: -"
    price = _money_source(record, Inferred.QUOTE)
    if price is None:
        price = "only money" if trade.draft.quote is None else "said"
    fee = _money_source(record, Inferred.FEE_COIN)
    if fee is None:
        fee = price if record.fee.is_zero() else "said"
    return f"money: price {price}, fee {fee}"


def rate_line(note: RateNote) -> str:
    """The rate a trade paid in another money was sent with, what it came from and was compared
    with.

    Example: "rate: 1.0859375 USD for 1 EUR, from the 69.5 USD a share said (2 × 69.5 ÷ 128);
    compared with: none in the ledger".
    """
    said = note.said
    guess = " (its money a guess)" if said.guessed_from is not None else ""
    reference = note.reference
    ledger = note.ledger
    if ledger is not None and ledger.outcome is LedgerRateOutcome.COMPARED:
        assert ledger.picked is not None
        far = ", far" if ledger.far else ""
        compared = (
            f"the ledger's rate {written(ledger.picked.converted)} of {ledger.picked.day} "
            f"({ledger.picked.row.where_from}){far}"
        )
    elif reference is None:
        compared = "none in the ledger"
    else:
        far = ", far" if note.reference_far else ""
        compared = f"{written(reference.rate)} of {reference.trade_id} on {reference.day}{far}"
    return (
        f"rate: {written(note.rate)} {said.money} for 1 {said.paid}, from the "
        f"{written(said.amount)} {said.money} {note.each} said{guess} "
        f"({written(note.quantity)} × {written(said.amount)} ÷ {written(note.total)}); "
        f"compared with: {compared}"
    )


def marks_line(marks: TradeMarks) -> str:
    """Every mark of one trade sent, cell by cell, with its reason; ``marks: none`` for none."""
    if not marks.marks:
        return "marks: none"
    said = [
        f"{mark.field.value}: {mark.kind.value}" + (f" ({mark.reason})" if mark.reason else "")
        for mark in marks.marks
    ]
    return "marks: " + "; ".join(said)


def _card_source(card: CardRecord, mark: Inferred) -> str:
    source = card.inferred_from
    if mark not in card.inferred or source is None:
        return "said"
    return _guessed_from(source)


def _money_source(record: TradeRecord, mark: Inferred) -> str | None:
    source = record.inferred_from
    if mark not in record.inferred or source is None:
        return None
    return _guessed_from(source)


def _guessed_from(source: InferredFrom) -> str:
    """Where a guessed money came from: the asset's last trade, or its own currency.

    Example: "own currency of KO (last trade t-ko on 2026-11-20 used EUR)".
    """
    day = source.occurred.date().isoformat()
    if source.own_money is not None:
        return (
            f"own currency of {source.asset} (last trade {source.trade_id} on {day} used "
            f"{source.money})"
        )
    return f"inferred from {source.trade_id} on {day}"


def _then(afterwards: Afterwards, chat: Chat, ledger: FakeLedger, out: TextIO) -> None:
    """Save or reject every proposal still pending, and show the book before and after."""
    before = ledger.list_trades(TradeFilter()).trades
    print(f"\nthen: {afterwards.value}", file=out)
    for proposal in (one for sent in chat.proposals for one in sent):
        status = ledger.proposal_status(proposal).status
        if status is not ProposalStatus.PENDING:
            print(f"{proposal}: {status.value}, left as it is", file=out)
            continue
        if afterwards is Afterwards.SAVE:
            ledger.save(proposal)
        else:
            ledger.reject(proposal)
        print(f"{proposal}: pending -> {ledger.proposal_status(proposal).status.value}", file=out)
    after = ledger.list_trades(TradeFilter()).trades
    print(f"trades in the fake ledger: {len(before)} before, {len(after)} after", file=out)
    known = {trade.id for trade in before}
    added = [trade for trade in after if trade.id not in known]
    for trade in added:
        print(f"  added {trade.id}: {trade_line(trade.facts)}", file=out)
    if not added:
        print("  added: none", file=out)
    now = {trade.id: trade.facts for trade in after}
    for trade in before:
        if trade.id not in now:
            print(f"  deleted {trade.id}: {trade_line(trade.facts)}", file=out)
        elif now[trade.id] != trade.facts:
            print(f"  changed {trade.id}, before: {trade_line(trade.facts)}", file=out)
            print(f"  changed {trade.id}, after:  {trade_line(now[trade.id])}", file=out)


if __name__ == "__main__":
    # Words the terminal cannot show are still shown, escaped.
    sys.stdout.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))
