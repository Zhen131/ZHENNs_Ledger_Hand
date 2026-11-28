"""Measure changing and deleting: each sentence of the edit set, from what is said to the end.

    .venv/bin/python -m evals.edit_run
    .venv/bin/python -m evals.edit_run --model qwen2.5:7b

Run from the top of the repository. Each sentence is said in a chat of its
own to the whole assistant (``flows.conversation.say``): the real model,
the system prompt a turn uses by default (``flows.assisting.DEFAULT_PROMPT``),
a fresh fake ledger with its invented book, and the set's fixed moment and
zone. When the program asks which trade and the gold answer has a pick,
the ruler says the pick; when it asks which amount follows and the gold
answer has a choice, the ruler names that amount; it answers nothing else.
What came of it is judged against the gold answer (``edit_set``). The model
is the one the settings name unless ``--model`` names another, with the
settings' parameters; the steps a turn may take are the settings' too.

The results go into ``evals/tool_results/``: a first line with the
conditions (as ``ask_run`` writes them), one line for each sentence, and
an ``end`` line with the counts and the pass lines. The table is printed
at the end.

A set may name ``"book": "exam"`` and ``"half"`` at its top, as for
``ask_run``: the exam book is held and the gold answers' trades are its
own, the line about E1 to E3 is left out, and a hidden half writes and
prints its totals alone, leaves out the line about E1 to E3 whatever the
book, and is logged. A set naming neither runs as before. What the run
writes, prints and leaves when it fails goes through ``run_file``.

A hidden half is one whose set file says so at its top or holds
"hidden" or "locked" in its own name (``run_file.is_locked``). Since
2026-11-28 its results file holds the conditions and the ``end`` line
alone, never a sentence: the owner asked that a hidden half keep its
totals alone, since its sentence by sentence results, once in the public
repository, would let anyone tune the program to it.

Exit status: 0 the run finished; 2 it could not start (for a hidden
half, only the error's kind is printed); 3 a hidden half stopped on an
error, of which only the kind is kept, in the end line, the log and the
one line printed.

Names defined here: ``outcome_of``, ``run`` and ``main``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from evals.edit_set import (
    EDIT_SET,
    FIRST_THREE,
    EditSentence,
    EditSet,
    Outcome,
    Verdict,
    judge_edit,
    load_edit_set,
    passes,
)
from evals.edit_set import markdown as edit_markdown
from evals.exam_book import EXAM_TRADES, exam_ledger
from evals.hidden_runs import log_hidden_run
from evals.run import Backend, cloud_conditions, local_backend
from evals.run_file import (
    HiddenLine,
    Keeping,
    ResultsFile,
    hidden_totals,
    is_locked,
    keep,
    named,
    results_name,
    sha256,
    show,
)
from evals.tool_run import REPO_ROOT, TOOL_RESULTS_DIR, _git
from ledger_hand.assistant.tools import tool_specs
from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.flows import assisting
from ledger_hand.flows.conversation import ASSISTANT_EXTRACT_PROMPT, AssistantChat, Said, say
from ledger_hand.flows.editing import EditEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_TRADES
from ledger_hand.ports import ModelError, ModelPort
from ledger_hand.settings import SettingsError, load_assistant_steps


def _ledger(edit_set: EditSet) -> FakeLedger:
    """A fresh fake ledger: the exam book for a set that names it, else the invented book."""
    return exam_ledger() if edit_set.book == "exam" else FakeLedger()


def _book(edit_set: EditSet) -> dict[str, TradeFacts]:
    """The trades the gold answers of ``edit_set`` name, by identifier."""
    return dict(EXAM_TRADES if edit_set.book == "exam" else INVENTED_TRADES)


def outcome_of(saids: Sequence[Said]) -> Outcome:
    """What came of a sentence and the ruler's answers after it."""
    endings = [said.edited.ending for said in saids if said.edited is not None]
    sent = next((said for said in saids if said.edit_sent is not None), None)
    return Outcome(
        asked_pick=EditEnding.PICKING in endings,
        asked_choose=EditEnding.CHOOSING in endings,
        sent_kind=sent.edit_sent.kind.value if sent and sent.edit_sent else None,
        sent_trade=sent.edit_sent.trade if sent and sent.edit_sent else None,
        after=sent.edited.after if sent and sent.edited else None,
        ending=endings[-1].value if endings else None,
    )


def _came(saids: Sequence[Said]) -> str:
    """What came of it, in a few words for the table."""
    parts = []
    for said in saids:
        if said.edited is None:
            turn = said.turn
            ending = turn.ending.value if turn is not None else "-"
            parts.append(f"no change taken on ({ending}): {said.reply[:80]!r}")
            continue
        sent = said.edit_sent
        if sent is not None:
            parts.append(f"sent: {sent.kind.value} of {sent.trade}")
        else:
            parts.append(said.edited.ending.value)
    return "; then ".join(parts).replace("|", "/")


def _one(
    sentence: EditSentence,
    model: ModelPort,
    steps: int,
    now: datetime,
    zone: str,
    ledger: FakeLedger | None = None,
) -> list[tuple[str, Said]]:
    """One sentence, in a chat of its own, with the ruler's answers when the gold has them.

    Each answer is said once at most: a question asked again is not answered again.
    ``ledger`` is the fake ledger to hold; the invented book's when none is given.
    """
    ledger = ledger if ledger is not None else FakeLedger()
    gold = sentence.gold
    pending = {EditEnding.PICKING: gold.pick, EditEnding.CHOOSING: gold.choose}
    state = AssistantChat()
    words: str | None = sentence.text
    saids: list[tuple[str, Said]] = []
    while words is not None:
        said = say(state, words, model=model, ledger=ledger, now=now, zone=zone, max_steps=steps)
        saids.append((words, said))
        state = said.state
        waiting = said.edited is not None and state.editing is not None
        words = pending.pop(said.edited.ending, None) if waiting and said.edited else None
    return saids


def _calls(said: Said) -> list[list[dict[str, object]]]:
    if said.turn is None:
        return []
    return [
        [{"name": call.call.name, "arguments": dict(call.call.arguments)} for call in step.calls]
        for step in said.turn.steps
    ]


def _line(
    sentence: EditSentence, said: Sequence[tuple[str, Said]], verdict: Verdict, seconds: float
) -> dict[str, object]:
    saids = [one for _, one in said]
    outcome = outcome_of(saids)
    return {
        "record": "sentence",
        "id": sentence.id,
        "said": [words for words, _ in said],
        "routes": [said.route.name for said in saids],
        "endings": [said.edited.ending.value if said.edited else None for said in saids],
        "steps": [_calls(said) for said in saids],
        "replies": [said.reply for said in saids],
        "sent": {"kind": outcome.sent_kind, "trade": outcome.sent_trade},
        "verdict": verdict.name,
        "seconds": round(seconds, 1),
    }


def _conditions(
    backend: Backend, started: datetime, set_file: Path, steps: int
) -> dict[str, object]:
    prompt = assisting.DEFAULT_PROMPT
    edit_set = load_edit_set(set_file)
    tools = json.dumps(
        [[spec.name, spec.description, dict(spec.parameters)] for spec in tool_specs()],
        ensure_ascii=False,
    )
    results = TOOL_RESULTS_DIR.relative_to(REPO_ROOT).as_posix()
    return {
        "record": "run",
        "set_file": set_file.resolve().relative_to(REPO_ROOT).as_posix(),
        "set_sha256": sha256(set_file.read_bytes()),
        "prompt": prompt.name,
        "prompt_words_sha256": sha256(prompt.words.encode("utf-8")),
        "tools_sha256": sha256(tools.encode("utf-8")),
        "commit": _git("rev-parse", "HEAD"),
        "worktree_clean": not _git("status", "--porcelain", "--", ".", f":(exclude){results}"),
        "model": backend.name,
        "model_fingerprint": backend.fingerprint,
        "server_version": backend.server_version,
        "base_url": backend.base_url,
        "parameters": dict(backend.parameters),
        **cloud_conditions(backend),
        "max_steps": steps,
        "now": edit_set.now.isoformat(),
        "zone": edit_set.zone,
        "started_at": started.isoformat(timespec="seconds"),
        **named(edit_set.book, edit_set.half),
    }


def run(
    backend: Backend,
    set_file: Path,
    path: Path,
    max_steps: int,
    *,
    file: ResultsFile | None = None,
) -> list[tuple[EditSentence, Outcome, Verdict, str]]:
    """Run every sentence of the set, handing each sentence's line to the results file.

    ``file`` is the results file ``main`` opened at ``path``; called
    without one, the set file says whether it is locked (``is_locked``).
    """
    file = file if file is not None else ResultsFile(path, locked=is_locked(set_file))
    edit_set = load_edit_set(set_file)
    rows: list[tuple[EditSentence, Outcome, Verdict, str]] = []
    for sentence in edit_set.sentences:
        began = time.monotonic()
        said = _one(
            sentence, backend.model, max_steps, edit_set.now, edit_set.zone, _ledger(edit_set)
        )
        saids = [one for _, one in said]
        outcome = outcome_of(saids)
        verdict = judge_edit(sentence.gold, outcome, _book(edit_set))
        rows.append((sentence, outcome, verdict, _came(saids)))
        file.add(_line(sentence, said, verdict, time.monotonic() - began))
    return rows


def main(arguments: Sequence[str] = (), *, out: TextIO = sys.stdout) -> int:
    """Run the measure; print the table."""
    parser = argparse.ArgumentParser(prog="evals.edit_run")
    parser.add_argument("--model", default=None)
    parser.add_argument("--set", default=str(EDIT_SET), help="the set of sentences to run")
    options = parser.parse_args(arguments)
    set_file = Path(options.set).resolve()
    return keep(
        out,
        locked=is_locked(set_file),
        measure=lambda keeping: _measure(keeping, set_file, options.model, out),
    )


def _measure(keeping: Keeping, set_file: Path, model: str | None, out: TextIO) -> int:
    """One run of the set, its results file opened through ``keeping``."""
    with keeping.starting(SettingsError, ModelError):
        backend = local_backend(model)
        steps = load_assistant_steps()
    started = datetime.now(UTC)
    parts = [set_file.stem, assisting.DEFAULT_PROMPT.name]
    path = TOOL_RESULTS_DIR / results_name("run", started, parts, locked=keeping.locked)
    head = _conditions(backend, started, set_file, steps)
    hidden = HiddenLine(
        set_file=set_file,
        extraction_prompt=ASSISTANT_EXTRACT_PROMPT.name,
        prompt=str(head["prompt"]),
        write=log_hidden_run,
    )
    file = keeping.begin(ResultsFile(path, locked=keeping.locked, hidden=hidden), head)
    rows = run(backend, set_file, path, steps, file=file)
    _finish(rows, head, set_file, file, out)
    return 0


def _finish(
    rows: Sequence[tuple[EditSentence, Outcome, Verdict, str]],
    head: dict[str, object],
    set_file: Path,
    file: ResultsFile,
    out: TextIO,
) -> None:
    """The end line, then the table; for a hidden half, the totals alone and the log's line."""
    edit_set = load_edit_set(set_file)
    first = () if file.locked or edit_set.book is not None else FIRST_THREE
    verdicts = {sentence.id: verdict for sentence, _, verdict, _ in rows}
    end = {
        "record": "end",
        "right": sum(verdict is Verdict.RIGHT for verdict in verdicts.values()),
        "of": len(rows),
        "silently_wrong": sum(verdict is Verdict.SILENTLY_WRONG for verdict in verdicts.values()),
        "passes": passes(verdicts, first),
    }
    counts = {verdict.name: sum(one is verdict for one in verdicts.values()) for verdict in Verdict}
    file.end(end, {**counts, "of": len(rows)})
    show(
        out,
        [f"results: {file.path.relative_to(REPO_ROOT).as_posix()}"],
        locked=file.locked,
        sentences=lambda: edit_markdown(rows, head, first),
        totals=lambda: hidden_totals(counts, head),
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
