"""What one run of a measure keeps: its results file, its hidden-run line, its printout.

Five measures can run a hidden half: ``spoken_run``, ``ask_run``,
``edit_run``, ``name_run`` and ``name_table_run``. Each of them keeps a
run through this module and nowhere else:

- whether the set is a hidden half (``is_locked``): judged once, where the
  measure starts, from the top of the set file alone, before the set is
  read; the answer is handed down, never judged again further in;
- the results file's name (``results_name``);
- the results file itself (``ResultsFile``): the conditions line first, one
  line a sentence, the ``end`` line once, and for a hidden half the run's
  line in the hidden-run log (``hidden_runs``);
- what is printed (``show``): the lines every run prints, then the rows of
  each sentence for a practice half, or the totals for a hidden one;
- what a failure leaves (``keep``): a settings or model error met while
  starting prints ``cannot start: …`` and exits 2; any other error is
  raised as it comes.

The results folder and the top of the repository are read when a function
is called, never when it is defined, so a test that points a measure's
own ``TOOL_RESULTS_DIR`` or ``REPO_ROOT`` elsewhere is obeyed.

Names defined here: ``REPO_ROOT``, ``TOOL_RESULTS_DIR``, ``sha256``,
``is_locked``, ``results_name``, ``named``, ``HiddenLine``,
``ResultsFile``, ``Keeping``, ``keep``, ``show`` and ``hidden_totals``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TextIO

from evals.tool_run import REPO_ROOT, TOOL_RESULTS_DIR

__all__ = [
    "REPO_ROOT",
    "TOOL_RESULTS_DIR",
    "HiddenLine",
    "Keeping",
    "ResultsFile",
    "hidden_totals",
    "is_locked",
    "keep",
    "named",
    "results_name",
    "sha256",
    "show",
]


def sha256(data: bytes) -> str:
    """The SHA-256 fingerprint of ``data``, as the conditions line writes it."""
    return hashlib.sha256(data).hexdigest()


def is_locked(set_file: Path, *, half: str | None = None) -> bool:
    """Whether a run is of a hidden half, judged once where a measure starts.

    The two names measures hand the half chosen on the command line
    (``half``), since their one set file holds both halves: ``locked`` is
    the hidden one. Every other measure hands its set file, and only the
    ``half`` named at the top of the file is read: ``"hidden"`` is the
    hidden half. A file that cannot be read is left to the reading of
    the set, which says what is wrong.
    """
    if half is not None:
        return half == "locked"
    try:
        top = json.loads(set_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(top, dict) and top.get("half") == "hidden"


def results_name(
    prefix: str, started: datetime, parts: Sequence[str], *, half: str | None = None
) -> str:
    """The results file's name: the prefix, when the run began, the parts and the half, if any.

    Example: ``results_name("run", 2026-11-28 12:00 UTC, ["spoken-asks-practice",
    "assistant-5"])`` is ``run-20261128T120000Z-spoken-asks-practice-assistant-5.jsonl``.
    """
    words = [prefix, started.strftime("%Y%m%dT%H%M%SZ"), *parts]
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
    """What a hidden half's line in the hidden-run log names, and the function that adds it."""

    set_file: Path
    extraction_prompt: str | None
    prompt: str
    write: Callable[..., None]


@dataclass
class ResultsFile:
    """One run's results file: the conditions line, each sentence, the end line once.

    ``locked`` is the answer ``is_locked`` gave where the measure started.
    ``hidden`` names the hidden-run line a hidden half adds once its end
    line is written; a file handed none adds no line.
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
        """Add one sentence's line."""
        self._append(line)

    def end(self, end: Mapping[str, object], totals: Mapping[str, object]) -> None:
        """Write the end line, once; a hidden half then adds its line, ``totals``, to the log."""
        if self.ended:
            raise RuntimeError("a results file's end line is written once")
        self._append(end)
        self.ended = True
        if self.locked and self.hidden is not None:
            self.hidden.write(
                self.hidden.set_file,
                self.path,
                dict(totals),
                extraction_prompt=self.hidden.extraction_prompt,
                prompt=self.hidden.prompt,
            )

    def _append(self, line: Mapping[str, object]) -> None:
        with self.path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            out.flush()


class _CannotStartError(Exception):
    """An error met while a measure started, of a kind it answers with ``cannot start``."""

    def __init__(self, error: BaseException) -> None:
        super().__init__(str(error))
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

    def open(self, file: ResultsFile, head: Mapping[str, object]) -> ResultsFile:
        """Start ``file`` with the conditions line; from now on the run has begun."""
        file.start(head)
        self.file = file
        return file


def keep(out: TextIO, *, locked: bool, measure: Callable[[Keeping], int]) -> int:
    """Run ``measure`` and give its exit status; what is left when it fails is decided here.

    An error ``measure`` named as one of starting prints ``cannot start:``
    and the error's words, and gives 2; any other error is raised.
    """
    keeping = Keeping(locked=locked)
    try:
        return measure(keeping)
    except _CannotStartError as cannot:
        print(f"cannot start: {cannot.error}", file=out)
        return 2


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
