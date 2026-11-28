"""Tests that a hidden half keeps its totals alone, through every measure that can run one.

Every set here is a stand-in: a practice half copied into a folder of the
test's own, its top marked ``"half": "hidden"`` and its name made
``fake-…-hidden.json`` (the practice halves are public, so nothing here
is an exam no one has seen), or a few invented sentences for the names
measures. Every model is a stand-in whose replies carry a mark
(``ZZ-REPLY-MARK``). The results folder, the top of the repository and
the hidden-run log all point into ``tmp_path``; no real hidden set is
read and no real model is called.

A hidden half's results file holds two lines, the conditions and the end
line; its name holds "hidden"; the log gains one line; on an error only
the error's kind is kept. Nothing of any sentence (its identifier, its
words, a piece of its gold answer with a letter in it, the model's reply)
appears in a file written or in anything printed. Pieces with no letter
in them ("2026", "0.5") are not looked for, since a fingerprint, a commit
or a moment in the conditions line may hold them by chance. A failed
check says how many pieces leaked, never which.
"""

from __future__ import annotations

import io
import json
import logging
import shutil
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

import evals.ask_run as ask_run
import evals.cash_balances_run as cash_balances_run
import evals.cash_run as cash_run
import evals.edit_run as edit_run
import evals.name_run as name_run
import evals.name_table_run as name_table_run
import evals.run_file as run_file
import evals.spoken_run as spoken_run
import evals.stock_run as stock_run
from evals.exam_book import exam_ledger
from evals.name_set import NameSentence, load_name_set
from evals.run import Backend
from evals.spoken_set import load_spoken_set
from ledger_hand.flows import conversation
from ledger_hand.flows.progress import DEFAULT_TUNING
from ledger_hand.ports import ChatItem, ModelParameters, ToolCall, ToolReply, ToolResult, ToolSpec
from tests.fakes.scripted_model import ScriptedModel, scripted_record

SETS = Path(__file__).resolve().parents[2] / "evals" / "sets"
SPOKEN = SETS / "spoken"
MARK = "ZZ-REPLY-MARK"
SEVEN_KEYS = {"at", "commit", "set_file", "extraction_prompt", "prompt", "results", "totals"}


class _SameEveryTurn:
    """A stand-in model: one tool call, then, once its result is back, a few marked words."""

    def __init__(self, call: ToolCall) -> None:
        self._call = call

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        if items and isinstance(items[-1], ToolResult):
            return ToolReply(text=f"Here it is. {MARK}", calls=(), record=scripted_record())
        return ToolReply(text="", calls=(self._call,), record=scripted_record())


class _WordsOnly:
    """A stand-in model that answers every turn in marked words."""

    def chat_with_tools(
        self, items: object, tools: object, *, parameters: object = None
    ) -> ToolReply:
        return ToolReply(text=f"Noted. {MARK}", calls=(), record=scripted_record())


def _backend(model: object) -> Backend:
    return Backend(
        model=model,  # type: ignore[arg-type]
        name="stand-in",
        fingerprint="-",
        server_version="-",
        base_url="-",
        parameters={},
    )


@dataclass(frozen=True)
class _Place:
    """Where one test's stand-in repository, results and hidden-run log are, under ``top``.

    ``made`` lists the stand-in set files the test itself wrote: the only
    files the leak check passes over.
    """

    top: Path
    root: Path
    results: Path
    log: Path
    made: list[Path] = field(default_factory=list)

    @property
    def sets(self) -> Path:
        return self.root / "evals" / "sets"

    def written(self) -> list[Path]:
        return sorted(self.results.glob("*")) if self.results.exists() else []


def _place(tmp_path: Path) -> _Place:
    root = tmp_path / "repo"
    (root / "evals" / "sets").mkdir(parents=True)
    return _Place(tmp_path, root, root / "evals" / "tool_results", tmp_path / "hidden-runs.log")


def _point(module: ModuleType, place: _Place, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the measure's results folder, the top of the repository and the log into the test."""
    monkeypatch.setattr(module, "REPO_ROOT", place.root)
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)
    monkeypatch.setattr(run_file, "REPO_ROOT", place.root)
    monkeypatch.setattr(run_file, "HIDDEN_LOG", place.log)


def _copy(
    place: _Place,
    practice: Path,
    name: str,
    *,
    half: str | None = "hidden",
    change: Callable[[dict], None] | None = None,
) -> Path:
    """A practice set copied under ``name``, its top's half made ``half`` (none: left out)."""
    data = json.loads(practice.read_text(encoding="utf-8"))
    if half is None:
        data.pop("half", None)
    else:
        data["half"] = half
    if change is not None:
        change(data)
    path = place.sets / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    place.made.append(path)
    return path


# --- the three measures of sentences said ---------------------------------------------


def _ask_model() -> object:
    return _SameEveryTurn(ToolCall(name="get_positions", arguments={}))


def _edit_model() -> object:
    return _SameEveryTurn(ToolCall(name="propose_trade_delete", arguments={"asset": "SOL"}))


MEASURES: dict[str, tuple[ModuleType, str, Callable[[], object]]] = {
    "spoken": (spoken_run, "spoken-r70-practice.json", _WordsOnly),
    "ask": (ask_run, "spoken-asks-practice.json", _ask_model),
    "edit": (edit_run, "spoken-edits-practice.json", _edit_model),
}


def _measure(
    kind: str, set_file: Path, place: _Place, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, str]:
    module, _, model = MEASURES[kind]
    _point(module, place, monkeypatch)
    backend = _backend(model())
    monkeypatch.setattr(module, "local_backend", lambda _name: backend)
    monkeypatch.setattr(module, "load_assistant_steps", lambda: 6)
    out = io.StringIO()
    status = module.main(["--set", str(set_file)], out=out)
    return status, out.getvalue()


def _entries(set_file: Path) -> list[dict]:
    data = json.loads(set_file.read_text(encoding="utf-8"))
    groups = data.get("groups")
    return [entry for group in groups for entry in group] if groups else data["sentences"]


def _pieces(kind: str, set_file: Path) -> set[str]:
    """What of a set's sentences must never be written or printed for a hidden half."""
    pieces = {MARK}
    for entry in _entries(set_file):
        pieces |= {str(entry["id"]), str(entry["text"])}
    if kind == "spoken":
        for sentence in load_spoken_set(set_file).sentences:
            for trade in sentence.gold.trades:
                for cell in trade.cells.values():
                    pieces |= {piece for piece in cell.said if len(piece) >= 4}
    return {piece for piece in pieces if any(letter.isalpha() for letter in piece)}


def _leaks(
    pieces: Iterable[str], place: _Place, printed: str, capfd: pytest.CaptureFixture[str]
) -> int:
    """How many pieces appear in anything printed, logged, or in any file under the test's folder.

    Every file there is looked in but the stand-in set files the test wrote
    itself (``_Place.made``), each by its own path: a sentence written
    beside them, beside the results folder or anywhere else counts. What
    is printed counts on the standard output and the standard error, and
    so does every record logged (``_heard``), which pytest would otherwise
    keep from the standard error. A file is read as UTF-8, and as GBK too,
    so a sentence written in either is found. Never says which pieces.
    """
    captured = capfd.readouterr()
    texts = [printed, captured.out, captured.err, *_HEARD]
    made = {path.resolve() for path in place.made}
    for path in sorted(place.top.rglob("*")):
        if path.is_file() and path.resolve() not in made:
            data = path.read_bytes()
            texts += [data.decode("utf-8", errors="replace"), data.decode("gbk", errors="replace")]
    return sum(1 for piece in set(pieces) if any(piece in text for text in texts))


# Every record logged while a test of this file runs, as its message reads.
_HEARD: list[str] = []


class _Hearing(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        _HEARD.append(record.getMessage())
        if record.exc_info:
            _HEARD.append(logging.Formatter().formatException(record.exc_info))


@pytest.fixture(autouse=True)
def _heard() -> Iterator[None]:
    """Hear every record logged at any level while the test runs, for the leak check."""
    _HEARD.clear()
    root = logging.getLogger()
    hearing, level = _Hearing(logging.DEBUG), root.level
    root.addHandler(hearing)
    root.setLevel(logging.DEBUG)
    yield
    root.removeHandler(hearing)
    root.setLevel(level)
    _HEARD.clear()


def test_the_leak_check_looks_beside_the_stand_in_sets_and_hears_what_is_logged(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    place = _place(tmp_path)
    _copy(place, SPOKEN / "spoken-r70-practice.json", "fake-spoken-r70-hidden.json")
    assert _leaks({"ZZ-STRAY-MARK"}, place, "", capfd) == 0

    (place.sets / "stray.txt").write_text("ZZ-STRAY-MARK", encoding="gbk")
    beside = _leaks({"ZZ-STRAY-MARK"}, place, "", capfd)
    (place.sets / "stray.txt").unlink()
    logging.getLogger("zz").debug("ZZ-STRAY-MARK")
    logged = _leaks({"ZZ-STRAY-MARK"}, place, "", capfd)

    assert (beside, logged) == (1, 1)


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _only_numbers(value: object) -> bool:
    if isinstance(value, dict):
        return all(_only_numbers(one) for one in value.values())
    return isinstance(value, bool | int | float) or (isinstance(value, str) and _numeral(value))


def _numeral(text: str) -> bool:
    return text.replace(".", "", 1).isdigit()


def _logged(place: _Place) -> list[dict]:
    if not place.log.exists():
        return []
    return [json.loads(line) for line in place.log.read_text(encoding="utf-8").splitlines()]


def _two_lines_and_one_log_line(place: _Place) -> tuple[Path, list[dict], dict]:
    (results,) = place.written()
    lines = _lines(results)
    (logged,) = _logged(place)
    assert [line["record"] for line in lines] == ["run", "end"]
    assert "hidden" in results.name
    assert set(logged) == SEVEN_KEYS
    assert logged["results"] == results.name
    return results, lines, logged


@pytest.mark.parametrize("kind", sorted(MEASURES))
def test_a_hidden_half_writes_two_lines_logs_one_and_leaks_nothing(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, "fake-" + practice.name.replace("-practice", "-hidden"))

    status, printed = _measure(kind, set_file, place, monkeypatch)

    assert status == 0
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert _only_numbers(logged["totals"])
    leaks = _leaks(_pieces(kind, set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"
    # The practice half is run after the leak check: its files hold every sentence.
    practice_status, practice_end = _measure_practice(kind, tmp_path, monkeypatch)
    assert practice_status == 0
    assert set(lines[1]) == set(practice_end)


def _measure_practice(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[int, dict]:
    """The same measure on the practice half, in a place of its own; its end line's keys."""
    place = _place(tmp_path / "practice")
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, practice.name, half="practice")
    status, _ = _measure(kind, set_file, place, monkeypatch)
    (results,) = place.written()
    return status, _lines(results)[-1]


@pytest.mark.parametrize(("kind", "line"), [("ask", "Q1 to Q6"), ("edit", "E1 to E3")])
def test_a_hidden_half_naming_no_book_leaves_out_the_line_of_named_sentences(
    kind: str, line: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    name = "fake-" + practice.name.replace("-practice", "-hidden")
    set_file = _copy(place, practice, name, half=None, change=lambda data: data.pop("book"))

    status, _ = _measure(kind, set_file, place, monkeypatch)

    assert status == 0
    _, lines, _ = _two_lines_and_one_log_line(place)
    assert not any(line in key for key in lines[1]["passes"])


def _raising_at_the_second(
    texts: Sequence[str], real: Callable[..., object]
) -> Callable[..., object]:
    """``real``, but raising ``RuntimeError`` with the words of the second sentence it is handed."""
    seen: list[str] = []

    def said(state: object, words: str, **options: object) -> object:
        if words in texts and words not in seen:
            seen.append(words)
            if len(seen) == 2:
                raise RuntimeError(words)
        return real(state, words, **options)

    return said


@pytest.mark.parametrize("kind", sorted(MEASURES))
def test_a_hidden_half_that_fails_midway_keeps_the_errors_kind_alone(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    place = _place(tmp_path)
    practice = SPOKEN / MEASURES[kind][1]
    set_file = _copy(place, practice, "fake-" + practice.name.replace("-practice", "-hidden"))
    module = MEASURES[kind][0]
    texts = [str(entry["text"]) for entry in _entries(set_file)]
    monkeypatch.setattr(module, "say", _raising_at_the_second(texts, module.say))

    status, printed = _measure(kind, set_file, place, monkeypatch)

    assert status == 3
    assert printed.count("\n") == 1 and "RuntimeError" in printed
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert lines[1] == {"record": "end", "stopped": "RuntimeError"}
    assert logged["totals"] == {"stopped": "RuntimeError"}
    leaks = _leaks(_pieces(kind, set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_hidden_ask_set_that_cannot_be_read_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    place = _place(tmp_path)

    def broken(data: dict) -> None:
        data["groups"][0][0]["gold"][0]["tool"] = "zz_no_such_tool"

    set_file = _copy(
        place, SPOKEN / "spoken-asks-practice.json", "fake-asks-hidden.json", change=broken
    )

    status, printed = _measure("ask", set_file, place, monkeypatch)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    leaks = _leaks(_pieces("ask", set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_hidden_half_whose_log_line_fails_keeps_its_two_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)
    practice = SPOKEN / "spoken-r70-practice.json"
    set_file = _copy(place, practice, "fake-spoken-r70-hidden.json")

    def failing(*arguments: object, **options: object) -> None:
        raise OSError("the disk is full")

    status, printed = _measure_with(
        "spoken",
        set_file,
        place,
        monkeypatch,
        lambda: monkeypatch.setattr(run_file, "add_hidden_line", failing),
    )

    assert status == 3
    assert printed.splitlines()[-1].endswith("OSError; nothing of any sentence was kept")
    (results,) = place.written()
    lines = _lines(results)
    assert [line["record"] for line in lines] == ["run", "end"]
    assert "stopped" not in lines[1]
    assert not place.log.exists()


def _measure_with(
    kind: str,
    set_file: Path,
    place: _Place,
    monkeypatch: pytest.MonkeyPatch,
    then: Callable[[], None],
) -> tuple[int, str]:
    """``_measure``, with ``then`` patching something more once the place is pointed to."""
    module, _, model = MEASURES[kind]
    _point(module, place, monkeypatch)
    then()
    backend = _backend(model())
    monkeypatch.setattr(module, "local_backend", lambda _name: backend)
    monkeypatch.setattr(module, "load_assistant_steps", lambda: 6)
    out = io.StringIO()
    status = module.main(["--set", str(set_file)], out=out)
    return status, out.getvalue()


@pytest.mark.parametrize("name", ["fake-spoken-r70-hidden.json", "fake-spoken-r70-LOCKED.json"])
def test_a_set_whose_own_name_says_hidden_or_locked_is_locked_whatever_its_top_says(
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    place = _place(tmp_path)
    set_file = _copy(place, SPOKEN / "spoken-r70-practice.json", name, half="practice")

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert status == 0
    _two_lines_and_one_log_line(place)
    assert "| Sentence |" not in printed
    leaks = _leaks(_pieces("spoken", set_file), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


@pytest.mark.parametrize(
    ("top", "expected"),
    [
        ({"half": "practice"}, False),
        ({}, False),
        ({"half": None}, False),
        ({"half": "hidden"}, True),
        ({"half": "hiden"}, True),
        ({"half": "HIDDEN"}, True),
        ({"half": "Practice"}, True),
        ({"half": ""}, True),
        ({"half": 1}, True),
        ({"half": ["practice"]}, True),
    ],
)
def test_a_half_at_the_top_other_than_practice_or_none_is_locked(
    top: dict, expected: object, tmp_path: Path
) -> None:
    set_file = tmp_path / "fake-set.json"
    set_file.write_text(json.dumps({"tier": "r70", **top}), encoding="utf-8")

    assert run_file.is_locked(set_file) is expected


def test_a_set_whose_half_is_misspelt_cannot_start_and_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    place = _place(tmp_path)
    set_file = _copy(place, SPOKEN / "spoken-r70-practice.json", "fake-r70.json", half="hiden")

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    # The set cannot be read as it is, so its pieces are taken from the practice half it copies.
    pieces = _pieces("spoken", SPOKEN / "spoken-r70-practice.json")
    leaks = _leaks(pieces, place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_sentence_run_handed_no_results_file_asks_the_one_rule_of_what_is_locked(
    tmp_path: Path,
) -> None:
    place = _place(tmp_path)
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "fake-spoken-r70-hidden.json", half="practice"
    )
    spoken = load_spoken_set(set_file)
    results = tmp_path / "out.jsonl"
    results.write_text("", encoding="utf-8")
    ports = spoken_run.Ports(
        model=_WordsOnly(),  # type: ignore[arg-type]
        ledger_of=exam_ledger,
        steps=6,
        tuning=DEFAULT_TUNING,
    )

    spoken_run.run(spoken, ports, results, wait=lambda: None)

    assert results.read_text(encoding="utf-8") == ""


# --- the two names measures ----------------------------------------------------------------


def _name(number: int, group: str, text: str, words: str, gold: str | None) -> dict:
    return {
        "id": f"ZZ-N-0{number}",
        "group": group,
        "kind": "plain",
        "half": "locked",
        "text": text,
        "words": words,
        "gold": gold,
    }


INVENTED = [
    _name(1, "on_list", "买了两股子丑公司", "子丑公司", "AAPL"),
    _name(2, "off_list", "卖了三股寅卯公司", "寅卯公司", None),
    _name(3, "on_list", "买了一股辰巳 Corp", "辰巳 Corp", "MSFT"),
]
NAMES: dict[str, ModuleType] = {"pick": name_run, "table": name_table_run}


def _names(
    kind: str, place: _Place, monkeypatch: pytest.MonkeyPatch, sentences: list[dict] = INVENTED
) -> tuple[int, str]:
    """The names measure run directly on the locked half of a set of ``sentences`` alone."""
    module = NAMES[kind]
    real = load_name_set()
    names = place.sets / "fake-stock_names.json"
    whole = {"now": real.now.isoformat(), "zone": real.zone, "sentences": sentences}
    names.write_text(json.dumps(whole, ensure_ascii=False), encoding="utf-8")
    place.made.append(names)
    monkeypatch.setattr(module, "NAMES_SET", names)
    monkeypatch.setattr(module, "load_name_set", lambda path=None: load_name_set(names))
    _point(module, place, monkeypatch)
    monkeypatch.setattr(module, "local_backend", lambda _name: _backend(ScriptedModel([MARK] * 9)))
    monkeypatch.setattr(name_run.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(conversation, "ASSISTANT_PICK_PROMPT", conversation.ASSISTANT_PICK_PROMPT)
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", conversation.ASSISTANT_PICKS_ASSETS)
    out = io.StringIO()
    status = module.main(["--direct", "--half", "locked"], out=out)
    return status, out.getvalue()


def _name_pieces(sentences: list[dict] = INVENTED) -> set[str]:
    return {MARK} | {str(one[key]) for one in sentences for key in ("id", "text", "words")}


@pytest.mark.parametrize("kind", sorted(NAMES))
def test_a_names_locked_half_writes_two_lines_logs_one_and_leaks_nothing(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    place = _place(tmp_path)

    status, printed = _names(kind, place, monkeypatch)

    assert status == 0
    results, _, logged = _two_lines_and_one_log_line(place)
    assert results.name.endswith("-hidden.jsonl")
    assert _only_numbers(logged["totals"])
    leaks = _leaks(_name_pieces(), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


@pytest.mark.parametrize("kind", sorted(NAMES))
def test_a_names_locked_half_that_fails_midway_keeps_the_errors_kind_alone(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    place = _place(tmp_path)
    module = NAMES[kind]
    real = module.direct_assets
    seen: list[str] = []

    def failing(sentence: NameSentence, *rest: object) -> object:
        seen.append(sentence.id)
        if len(seen) == 2:
            raise RuntimeError(sentence.text)
        return real(sentence, *rest)

    monkeypatch.setattr(module, "direct_assets", failing)

    status, printed = _names(kind, place, monkeypatch)

    assert status == 3
    assert printed.count("\n") == 1 and "RuntimeError" in printed
    _, lines, logged = _two_lines_and_one_log_line(place)
    assert lines[1] == {"record": "end", "stopped": "RuntimeError"}
    assert logged["totals"] == {"stopped": "RuntimeError"}
    leaks = _leaks(_name_pieces(), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


def test_a_names_set_that_cannot_be_read_says_only_the_errors_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    place = _place(tmp_path)
    broken = [_name(9, "off_list", "卖了一股午未公司", "午未公司", "AAPL")]

    status, printed = _names("pick", place, monkeypatch, broken)

    assert (status, printed) == (2, "cannot start: ValueError\n")
    assert place.written() == [] and not place.log.exists()
    leaks = _leaks(_name_pieces(broken), place, printed, capfd)
    assert leaks == 0, f"{leaks} pieces leaked"


# --- the measures that never run a hidden half ------------------------------------------------

REFUSING: dict[str, tuple[ModuleType, Path]] = {
    "stock": (stock_run, SETS / "stocks.json"),
    "cash": (cash_run, SETS / "cash.json"),
    "cash_balances": (cash_balances_run, SETS / "cash" / "cash-balances.json"),
}


@pytest.mark.parametrize("kind", sorted(REFUSING))
def test_a_measure_that_never_runs_a_hidden_half_refuses_one_unread(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)
    module, own = REFUSING[kind]
    set_file = place.sets / f"fake-{own.stem}-hidden.json"
    shutil.copyfile(own, set_file)
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)

    def unreached(_name: object) -> None:
        raise AssertionError("the model was asked for")

    monkeypatch.setattr(module, "local_backend", unreached)
    out = io.StringIO()

    status = module.main(["--set", str(set_file)], out=out)

    assert status == 2
    assert out.getvalue() == "cannot start: this measure does not run a hidden half\n"
    assert place.written() == []


@pytest.mark.parametrize("kind", sorted(REFUSING))
@pytest.mark.parametrize(
    ("text", "said"),
    [
        (None, "the set file cannot be read: FileNotFoundError"),
        ("ZZ-NOT-JSON {", "the set file is not JSON: JSONDecodeError"),
        ('["ZZ-NOT-A-SET"]', "the set file's top is not a set"),
    ],
)
def test_a_set_file_that_cannot_be_read_is_refused_saying_so_and_nothing_of_it(
    kind: str, text: str | None, said: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)
    module, _ = REFUSING[kind]
    set_file = place.sets / "plain-set.json"
    if text is not None:
        set_file.write_text(text, encoding="utf-8")
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", place.results)
    out = io.StringIO()

    status = module.main(["--set", str(set_file)], out=out)

    assert (status, out.getvalue()) == (2, f"cannot start: {said}\n")
    assert place.written() == []


# --- what a practice half does, as before ------------------------------------------------------


def test_a_practice_set_in_a_folder_named_hidden_is_a_practice_half(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path / "a-hidden-folder")
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "spoken-r70-practice.json", half="practice"
    )

    status, printed = _measure("spoken", set_file, place, monkeypatch)

    assert status == 0
    (results,) = place.written()
    sentences = load_spoken_set(set_file).sentences
    assert len(_lines(results)) == len(sentences) + 2
    assert f"| {sentences[0].id} |" in printed
    assert not place.log.exists()


def test_a_practice_half_that_fails_midway_raises_and_keeps_what_it_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)
    set_file = _copy(
        place, SPOKEN / "spoken-r70-practice.json", "spoken-r70-practice.json", half="practice"
    )
    texts = [str(entry["text"]) for entry in _entries(set_file)]
    monkeypatch.setattr(spoken_run, "say", _raising_at_the_second(texts, spoken_run.say))

    with pytest.raises(RuntimeError):
        _measure("spoken", set_file, place, monkeypatch)

    (results,) = place.written()
    assert [line["record"] for line in _lines(results)] == ["run", "sentence"]


def test_a_practice_set_that_cannot_be_read_is_answered_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = _place(tmp_path)

    def unknown(data: dict) -> None:
        data["sentences"][0]["gold"]["expect"] = "zz"

    spoken = _copy(
        place,
        SPOKEN / "spoken-r70-practice.json",
        "spoken-r70-practice.json",
        half="practice",
        change=unknown,
    )

    def no_tool(data: dict) -> None:
        data["groups"][0][0]["gold"][0]["tool"] = "zz_no_such_tool"

    asks = _copy(
        place,
        SPOKEN / "spoken-asks-practice.json",
        "spoken-asks-practice.json",
        half="practice",
        change=no_tool,
    )

    assert _measure("spoken", spoken, place, monkeypatch) == (
        2,
        "cannot start: unknown gold answer: 'zz'\n",
    )
    with pytest.raises(ValueError, match="is not a read tool"):
        _measure("ask", asks, place, monkeypatch)
