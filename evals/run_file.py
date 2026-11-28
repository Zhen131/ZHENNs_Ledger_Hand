"""What one run of a measure keeps: its results file, its hidden-run line, its printout.

Five measures can run a hidden half: ``spoken_run``, ``ask_run``,
``edit_run``, ``name_run`` and ``name_table_run``. Each of them keeps a
run through this module and nowhere else:

- whether the set is a hidden half (``is_locked``): judged once, where the
  measure starts, before the set is read; the answer is handed down,
  never judged again further in;
- the results file's name (``results_name``): a hidden half's always
  holds "hidden";
- the results file itself (``ResultsFile``): the conditions line first, one
  line a sentence for a practice half, the ``end`` line once, and for a
  hidden half the run's line in the hidden-run log (``add_hidden_line``);
- what is printed (``show``): the lines every run prints, then the rows of
  each sentence for a practice half, or the totals for a hidden one;
- what a failure leaves (``keep``).

Since 2026-11-28 a hidden half keeps its totals alone: its results file
holds two lines, the conditions and the ``end`` line with the counts, and
nothing of any sentence reaches the file or the screen. The owner asked
that only the totals be kept from then on: the hidden half is an exam no
one has seen, and its sentence by sentence results, once in the public
repository, would let anyone tune the program to it.

What a failure leaves, for a hidden half: an error before the first line
is written (the set read, the settings read) prints ``cannot start:``
and the error's kind alone (``cannot start: ValueError``), writes no file
and adds no line, and exits 2. An error, or Ctrl+C, once the first line is
written and before the ``end`` line writes the end line as
``{"record": "end", "stopped": "<kind>"}``, adds the log's line with the
same, prints one line naming the kind, and exits 3; once the end line is
written, it prints that line and exits 3, and the file keeps its two
lines. The error's words and where it was raised are never printed, since
they may hold a sentence or its identifier; nor is how far the run got. A
practice half's failure is as it always was: a settings or model error
met while starting prints ``cannot start:`` and the error's words and
exits 2, and any other error is raised as it comes, with every sentence
written before it left in the file.

One thing the totals cannot hide: the log's ``at`` less the file's
``started_at`` says how long a stopped run went, and so roughly how many
sentences it got through.

Three other measures take a set file but never run a hidden half
(``stock_run``, ``cash_run``, ``cash_balances_run``); each asks
``refuses_locked`` before it reads the set, and a hidden one is refused.

The hidden-run log (``HIDDEN_LOG``, ``evals/tool_results/hidden-runs.log``)
holds one line for each run of a hidden half, only ever added to: when,
at which commit, the set file, the extraction and system prompt
versions, the results file, and the totals alone. Nothing in it is
changed or taken out, so it shows how many times a hidden half was
looked at, and with what; a test sees that every results file of a
hidden half has its line, and every line its file (``logged_results``).

The top of the repository and the log are read when a function is
called, never when it is defined: a test that points ``REPO_ROOT`` or
``HIDDEN_LOG`` here elsewhere is obeyed. (Until 2026-11-28 the log's
writer fixed its file when it was defined, so pointing the log elsewhere
still wrote into the real one.)

Names defined here: ``REPO_ROOT``, ``TOOL_RESULTS_DIR``, ``HIDDEN_LOG``,
``sha256``, ``is_locked``, ``refuses_locked``, ``results_name``,
``named``, ``HiddenLine``, ``ResultsFile``, ``add_hidden_line``,
``logged_results``, ``Keeping``, ``keep``, ``show`` and ``hidden_totals``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from evals.tool_run import REPO_ROOT, TOOL_RESULTS_DIR, _git

__all__ = [
    "HIDDEN_LOG",
    "REPO_ROOT",
    "TOOL_RESULTS_DIR",
    "HiddenLine",
    "Keeping",
    "ResultsFile",
    "add_hidden_line",
    "hidden_totals",
    "is_locked",
    "keep",
    "logged_results",
    "named",
    "refuses_locked",
    "results_name",
    "sha256",
    "show",
]

# The log of every run of a hidden half; read when called, never when defined.
HIDDEN_LOG = TOOL_RESULTS_DIR / "hidden-runs.log"

# The words that mark a set file's own name as a hidden half's.
_LOCKED_WORDS = ("hidden", "locked")


def sha256(data: bytes) -> str:
    """The SHA-256 fingerprint of ``data``, as the conditions line writes it."""
    return hashlib.sha256(data).hexdigest()


def is_locked(set_file: Path, *, half: str | None = None) -> bool:
    """Whether a run is of a hidden half, judged once where a measure starts.

    The two names measures hand the half chosen on the command line
    (``half``), since their one set file holds both halves: ``locked`` is
    the hidden one. Every other measure hands its set file, which is
    locked when either says so: the file's own name, in any case, holds
    "hidden" or "locked" (``spoken-r70-hidden.json``), or the ``half``
    named at its top is anything but ``"practice"`` or none at all
    (``"hidden"``, and a misspelt ``"hiden"`` too). Only the name is
    looked at, never the folders above it, and only the top of the file
    is read, never a sentence. A file whose top cannot be read is taken
    as locked. This is the one rule of what is locked: every measure, and
    every way into one, asks it here.

    Why either: before 2026-11-28 the measures went by the top alone,
    while the results file's name went by the set file's; when the two
    disagree, locking too much loses nothing, and too little shows a
    hidden half. Why not the folders: a test's own folder may be named
    after the test, "hidden" and all.
    """
    if half is not None:
        return half == "locked"
    name = set_file.name.lower()
    if any(word in name for word in _LOCKED_WORDS):
        return True
    try:
        top = json.loads(set_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(top, dict):
        return True
    half_named = top.get("half")
    return not (half_named is None or half_named == "practice")


def refuses_locked(set_file: Path, out: TextIO) -> bool:
    """Whether a measure that never runs a hidden half must refuse ``set_file``, saying so.

    A measure taking any set file but not keeping its run through this
    module calls this before it reads the set; ``True`` means it prints
    one line and exits 2, the set unread. The line says what is so: the
    file cannot be read (``cannot start: the set file cannot be read:
    FileNotFoundError``), its top is not a set's, or it is a hidden half.
    Only the error's kind is printed, never its words, since they may
    quote the file.
    """
    try:
        top = json.loads(set_file.read_text(encoding="utf-8"))
    except OSError as error:
        why = f"the set file cannot be read: {type(error).__name__}"
    except ValueError as error:
        why = f"the set file is not JSON: {type(error).__name__}"
    else:
        if not is_locked(set_file):
            return False
        why = (
            "this measure does not run a hidden half"
            if isinstance(top, dict)
            else "the set file's top is not a set"
        )
    print(f"cannot start: {why}", file=out)
    return True


def results_name(
    prefix: str,
    started: datetime,
    parts: Sequence[str],
    *,
    half: str | None = None,
    locked: bool,
) -> str:
    """The results file's name: the prefix, when the run began, the parts and the half, if any.

    A locked run's name always holds "hidden", so the hidden-run log's own
    check finds it: its half is written "hidden", and a name with no half
    and no "hidden" in its parts ends with it.

    Example: ``results_name("run", 2026-11-28 12:00 UTC, ["stock_names",
    "asset-pick-1", "direct"], half="locked", locked=True)`` is
    ``run-20261128T120000Z-stock_names-asset-pick-1-direct-hidden.jsonl``.
    """
    words = [prefix, started.strftime("%Y%m%dT%H%M%SZ"), *parts]
    if locked and (half is not None or "hidden" not in "-".join(words)):
        half = "hidden"
    if half is not None:
        words.append(half)
    return "-".join(words) + ".jsonl"


def named(book: str | None, half: str | None) -> dict[str, object]:
    """The book and half a set names, for the conditions line; nothing when it names neither."""
    if book is None and half is None:
        return {}
    return {"book": book, "half": half}


@dataclass(frozen=True)
class HiddenLine:
    """What a hidden half's line in the hidden-run log names, beside the results and totals."""

    set_file: Path
    extraction_prompt: str | None
    prompt: str


def add_hidden_line(
    set_file: Path,
    results: Path,
    totals: Mapping[str, object],
    *,
    extraction_prompt: str | None,
    prompt: str,
    log: Path | None = None,
) -> None:
    """Add the line of one run of a hidden half to ``log``, ``HIDDEN_LOG`` when none is given.

    The line has seven keys: ``at`` (UTC), ``commit``, ``set_file`` (from
    the top of the repository), ``extraction_prompt``, ``prompt``,
    ``results`` (the results file's name) and ``totals``.
    """
    line = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD"),
        "set_file": set_file.resolve().relative_to(REPO_ROOT).as_posix(),
        "extraction_prompt": extraction_prompt,
        "prompt": prompt,
        "results": results.name,
        "totals": dict(totals),
    }
    with (HIDDEN_LOG if log is None else log).open("a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(line, ensure_ascii=False) + "\n")


def logged_results(log: Path | None = None) -> list[str]:
    """The results file named by each line of ``log`` (``HIDDEN_LOG`` when none), in order."""
    log = HIDDEN_LOG if log is None else log
    if not log.exists():
        return []
    return [
        str(json.loads(line)["results"])
        for line in log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@dataclass
class ResultsFile:
    """One run's results file: the conditions line, each sentence, the end line once.

    ``locked`` is the answer ``is_locked`` gave where the measure started:
    a locked file is never handed a sentence's line, so it holds the
    conditions and the end line alone. ``hidden`` names the hidden-run
    line a hidden half adds once its end line is written; a file handed
    none adds no line.
    """

    path: Path
    locked: bool
    hidden: HiddenLine | None = None
    ended: bool = field(default=False, init=False)

    def start(self, head: Mapping[str, object]) -> None:
        """Write the conditions line, as the file's first, into a folder made if need be."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(head, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )

    def add(self, line: Mapping[str, object]) -> None:
        """Add one sentence's line; a locked file keeps nothing of it."""
        if self.locked:
            return
        self._append(line)

    def end(self, end: Mapping[str, object], totals: Mapping[str, object]) -> None:
        """Write the end line, once; a hidden half then adds its line, ``totals``, to the log."""
        if self.ended:
            raise RuntimeError("a results file's end line is written once")
        self._append(end)
        self.ended = True
        if self.locked and self.hidden is not None:
            add_hidden_line(
                self.hidden.set_file,
                self.path,
                dict(totals),
                extraction_prompt=self.hidden.extraction_prompt,
                prompt=self.hidden.prompt,
            )

    def stop(self, kind: str) -> None:
        """End a run that failed with an error of ``kind``: that kind alone, in file and log."""
        stopped = {"stopped": kind}
        self.end({"record": "end", **stopped}, stopped)

    def _append(self, line: Mapping[str, object]) -> None:
        with self.path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            out.flush()


class _CannotStartError(Exception):
    """An error met while a measure started, of a kind it answers with ``cannot start``."""

    def __init__(self, error: BaseException) -> None:
        super().__init__(type(error).__name__)
        self.error = error


class Keeping:
    """One run as ``keep`` watches it: whether it is locked, and its results file once opened."""

    def __init__(self, *, locked: bool) -> None:
        self.locked = locked
        self.file: ResultsFile | None = None

    @contextmanager
    def starting(self, *errors: type[BaseException]) -> Iterator[None]:
        """Within this, an error of one of ``errors`` means the run cannot start."""
        try:
            yield
        except errors as error:
            raise _CannotStartError(error) from error

    def begin(self, file: ResultsFile, head: Mapping[str, object]) -> ResultsFile:
        """Start ``file`` with the conditions line; from now on the run has begun."""
        file.start(head)
        self.file = file
        return file


def keep(out: TextIO, *, locked: bool, measure: Callable[[Keeping], int]) -> int:
    """Run ``measure`` and give its exit status; what is left when it fails is decided here.

    For a practice half, an error ``measure`` named as one of starting
    prints ``cannot start:`` and the error's words, and gives 2; any other
    error is raised. For a hidden half, every error but ``SystemExit``
    (Ctrl+C too) is caught and only its kind is kept (the module's text
    says what is left at each point); 2 before the first line, else 3.
    """
    keeping = Keeping(locked=locked)
    try:
        return measure(keeping)
    except SystemExit:
        raise
    except _CannotStartError as cannot:
        if keeping.locked:
            return _stopped(out, keeping, type(cannot.error).__name__)
        print(f"cannot start: {cannot.error}", file=out)
        return 2
    except BaseException as error:
        if not keeping.locked:
            raise
        return _stopped(out, keeping, type(error).__name__)


def _stopped(out: TextIO, keeping: Keeping, kind: str) -> int:
    """What a hidden half that failed with an error of ``kind`` leaves; its exit status."""
    file = keeping.file
    if file is None:
        print(f"cannot start: {kind}", file=out)
        return 2
    words = f"a hidden half stopped: {kind}; nothing of any sentence was kept"
    if not file.ended:
        try:
            file.stop(kind)
        except Exception as again:  # noqa: BLE001 - its words may hold a sentence too
            words += f"; the stop could not be written: {type(again).__name__}"
    print(words, file=out)
    return 3


def show(
    out: TextIO,
    always: Sequence[str],
    *,
    locked: bool,
    sentences: Callable[[], str],
    totals: Callable[[], str] | None = None,
) -> None:
    """Print ``always``, then a practice half's rows of each sentence or a hidden half's totals.

    ``sentences`` is called only for a practice half, so a hidden half's
    rows are never even made; ``totals``, when given, only for a hidden one.
    """
    for text in always:
        print(text, file=out)
    if not locked:
        print(sentences(), file=out)
    elif totals is not None:
        print(totals(), file=out)


def hidden_totals(counts: Mapping[str, int], head: Mapping[str, object]) -> str:
    """The counts of each verdict alone, for a hidden half: no sentence, no identifier.

    Example: ``{"RIGHT": 5, "WRONG": 1}`` prints a table of two columns, 5 and 1.
    """
    names = " | ".join(counts)
    values = " | ".join(str(count) for count in counts.values())
    return (
        f"Model `{head['model']}`, prompt `{head['prompt']}`, the hidden half: totals only.\n\n"
        f"| {names} |\n|{' --- |' * len(counts)}\n| {values} |"
    )
