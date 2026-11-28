"""Measure asking the ledger: each question of the ask set, from what is said to the end.

    .venv/bin/python -m evals.ask_run
    .venv/bin/python -m evals.ask_run --model qwen2.5:7b
    .venv/bin/python -m evals.ask_run --set evals/sets/asks_times.json

Run from the top of the repository. ``--set`` names another set of the same
shape (``evals/sets/asks_times.json``); the default is ``evals/sets/asks.json``.
Each group of the set is one chat with
the whole assistant (``flows.conversation.say``): the real model, the
system prompt a turn uses by default (``flows.assisting.DEFAULT_PROMPT``),
the fake ledger with its invented book, and the set's fixed moment and
zone. Each sentence is run until it stops, and the last lookup of its turn
is judged against the gold answers (``ask_set``). The model is the one the
settings name unless ``--model`` names another, with the settings'
parameters; the steps a turn may take are the settings' too. Only the
local plug is used, since the run asks Ollama for the model's fingerprint.

The results go into ``evals/tool_results/``. The first line records the
conditions: the set file and its fingerprint, the prompt and the
fingerprint of its words and its file, the fingerprint of the tools, the
commit and whether the work tree was clean, the model, its fingerprint, the
Ollama version, every parameter, the steps allowed, the moment and zone,
and when the run began. One line follows for each sentence, then an
``end`` line with the counts and the pass lines. The table is printed at the end.

A set may name two keys at its top. ``"book": "exam"`` holds the exam
book (``exam_book``) in place of the invented one, and leaves out the
pass line about Q1 to Q6, which such a set does not hold.
``"half": "hidden"`` writes and prints the count of each verdict alone,
never a sentence, leaves out the pass line about Q1 to Q6 whatever the
book, and adds the run to the hidden-run log (``run_file.HIDDEN_LOG``). A set
naming neither runs, writes and prints as before. What the run writes,
prints and leaves when it fails goes through ``run_file``.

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

Names defined here: ``found_in``, ``run``, ``measure_said`` and ``main``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from evals.ask_set import (
    ASK_SET,
    FIRST_SIX,
    AskSentence,
    AskSet,
    Found,
    Verdict,
    judge_answer,
    load_ask_set,
    passes,
    totals,
)
from evals.ask_set import markdown as ask_markdown
from evals.exam_book import exam_ledger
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
from ledger_hand.assistant.outcome import Ending
from ledger_hand.assistant.tools import tool_specs
from ledger_hand.flows import assisting
from ledger_hand.flows.conversation import ASSISTANT_EXTRACT_PROMPT, AssistantChat, Said, say
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ModelError
from ledger_hand.settings import SettingsError, load_assistant_steps


def _ledger(ask_set: AskSet) -> FakeLedger:
    """A fresh fake ledger: the exam book for a set that names it, else the invented book."""
    return exam_ledger() if ask_set.book == "exam" else FakeLedger()


def found_in(said: Said) -> Found:
    """What one thing said came to: its last lookup, or the program's own words."""
    turn = said.turn
    if turn is None:
        return Found(program_words=said.reply)
    if not turn.lookups:
        words = turn.reply if turn.ending is Ending.ANSWERED_BY_PROGRAM else None
        return Found(program_words=words)
    lookup = turn.lookups[-1]
    conditions = lookup.conditions
    period = conditions.period if conditions is not None else None
    return Found(
        tool=lookup.tool.value,
        first_day=period.first_day if period is not None else None,
        last_day=period.last_day if period is not None else None,
        asset=conditions.asset if conditions is not None else None,
        side=conditions.side.value if conditions is not None and conditions.side else None,
    )


def _words_by(said: Said) -> str:
    turn = said.turn
    if turn is None or said.recorded is not None or turn.ending is not Ending.ANSWERED:
        return "the program"
    if turn.withheld is not None:
        return f"the program (withheld: {turn.withheld.reason})"
    return "the model"


def _conditions(
    backend: Backend, started: datetime, set_file: Path, steps: int
) -> dict[str, object]:
    prompt = assisting.DEFAULT_PROMPT
    ask_set = load_ask_set(set_file)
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
        "now": ask_set.now.isoformat(),
        "zone": ask_set.zone,
        "started_at": started.isoformat(timespec="seconds"),
        **named(ask_set.book, ask_set.half),
    }


def _calls(said: Said) -> list[list[dict[str, object]]]:
    if said.turn is None:
        return []
    return [
        [{"name": call.call.name, "arguments": dict(call.call.arguments)} for call in step.calls]
        for step in said.turn.steps
    ]


def _line(sentence: AskSentence, said: Said, verdict: Verdict, seconds: float) -> dict[str, object]:
    found = found_in(said)
    turn = said.turn
    return {
        "record": "sentence",
        "id": sentence.id,
        "route": said.route.name,
        "ending": turn.ending.value if turn is not None else None,
        "steps": _calls(said),
        "found": {
            "tool": found.tool,
            "from": found.first_day.isoformat() if found.first_day else None,
            "to": found.last_day.isoformat() if found.last_day else None,
            "asset": found.asset,
            "side": found.side,
        },
        "not_narrowed": [
            line
            for lookup in (turn.lookups if turn is not None else ())
            for line in (lookup.conditions.not_narrowed if lookup.conditions else ())
        ],
        "reply": said.reply,
        "model_words": turn.steps[-1].text if turn is not None and turn.steps else None,
        "words_by": _words_by(said),
        "verdict": verdict.name,
        "seconds": round(seconds, 1),
    }


def run(
    backend: Backend,
    set_file: Path,
    path: Path,
    max_steps: int,
    *,
    file: ResultsFile | None = None,
) -> list[tuple[AskSentence, Found, Verdict, str]]:
    """Run every group of the set, one chat each, handing each sentence's line to the file.

    ``file`` is the results file ``main`` opened at ``path``; called
    without one, the set file says whether it is locked (``is_locked``).
    """
    file = file if file is not None else ResultsFile(path, locked=is_locked(set_file))
    ask_set = load_ask_set(set_file)
    rows: list[tuple[AskSentence, Found, Verdict, str]] = []
    for group in ask_set.groups:
        state = AssistantChat()
        for sentence in group.sentences:
            began = time.monotonic()
            said = say(
                state,
                sentence.text,
                model=backend.model,
                ledger=_ledger(ask_set),
                now=ask_set.now,
                zone=ask_set.zone,
                max_steps=max_steps,
            )
            state = said.state
            verdict = judge_answer(sentence, found_in(said))
            rows.append((sentence, found_in(said), verdict, _words_by(said)))
            file.add(_line(sentence, said, verdict, time.monotonic() - began))
    return rows


def main(arguments: Sequence[str] = (), *, out: TextIO = sys.stdout) -> int:
    """Run the measure; print the table."""
    parser = argparse.ArgumentParser(prog="evals.ask_run")
    parser.add_argument("--model", default=None)
    parser.add_argument("--set", default=str(ASK_SET), help="the set of questions to run")
    options = parser.parse_args(arguments)
    set_file = Path(options.set).resolve()
    return keep(
        out,
        locked=is_locked(set_file),
        measure=lambda keeping: measure_said(
            keeping,
            set_file,
            out,
            start=lambda: (local_backend(options.model), load_assistant_steps()),
            folder=TOOL_RESULTS_DIR,
            conditions=_conditions,
            run=run,
            finish=_finish,
        ),
    )


def measure_said(
    keeping: Keeping,
    set_file: Path,
    out: TextIO,
    *,
    start: Callable[[], tuple[Backend, int]],
    folder: Path,
    conditions: Callable[[Backend, datetime, Path, int], dict[str, object]],
    run: Callable[..., Sequence[tuple[object, ...]]],
    finish: Callable[..., None],
) -> int:
    """One run of a set of questions or of changes, its results file opened through ``keeping``.

    This measure and ``edit_run`` run alike and hand their own parts:
    ``start`` gives the model and the steps a turn may take (an error of
    the settings or the model means the run cannot start), ``folder`` the
    results folder, ``conditions`` the first line, ``run`` and ``finish``
    the sentences and the end. Handed at the call, so a test that patches
    one measure's names is obeyed.
    """
    with keeping.starting(SettingsError, ModelError):
        backend, steps = start()
    started = datetime.now(UTC)
    parts = [set_file.stem, assisting.DEFAULT_PROMPT.name]
    path = folder / results_name("run", started, parts, locked=keeping.locked)
    head = conditions(backend, started, set_file, steps)
    hidden = HiddenLine(
        set_file=set_file,
        extraction_prompt=ASSISTANT_EXTRACT_PROMPT.name,
        prompt=str(head["prompt"]),
    )
    file = keeping.begin(ResultsFile(path, locked=keeping.locked, hidden=hidden), head)
    rows = run(backend, set_file, path, steps, file=file)
    finish(rows, head, set_file, file, out)
    return 0


def _finish(
    rows: Sequence[tuple[AskSentence, Found, Verdict, str]],
    head: dict[str, object],
    set_file: Path,
    file: ResultsFile,
    out: TextIO,
) -> None:
    """The end line, then the table; for a hidden half, the totals alone and the log's line."""
    ask_set = load_ask_set(set_file)
    first = () if file.locked or ask_set.book is not None else FIRST_SIX
    verdicts = {sentence.id: verdict for sentence, _, verdict, _ in rows}
    end = {
        "record": "end",
        "right": sum(verdict is Verdict.RIGHT for verdict in verdicts.values()),
        "of": len(rows),
        "passes": passes(verdicts, first),
    }
    counts = totals(verdicts)
    file.end(end, {**counts, "of": len(rows)})
    show(
        out,
        [f"results: {file.path.relative_to(REPO_ROOT).as_posix()}"],
        locked=file.locked,
        sentences=lambda: ask_markdown(rows, head, first),
        totals=lambda: hidden_totals(counts, head),
    )


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
