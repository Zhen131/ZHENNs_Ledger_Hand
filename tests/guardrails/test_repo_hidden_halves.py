"""Gate: a hidden half is read and written only through the one place that keeps a run.

Since 2026-11-28 a hidden half keeps its totals alone (``evals/run_file.py``).
That holds only while every measure goes through that one place, so this
gate reads the source of ``evals/*.py`` and checks four rules:

1. the five measures that can run a hidden half (``KEEPERS``) never open,
   write or print anything themselves, nor so much as name a function that
   writes (``Path.write_text`` kept under another name is caught too),
   nor log (no ``logging``, and no import made at run time with
   ``__import__`` or ``importlib``, which could bring it in unseen):
   ``run_file`` does;
2. a measure (a module with ``main``) that reaches a reader of a set that
   can be a hidden half is one of the five, however it reaches it: by
   name (``from evals.spoken_set import load_spoken_set``), or through its
   module (``import evals.spoken_set as ss`` and ``ss.load_spoken_set``);
3. a measure that takes a set file on the command line (``--set`` with no
   fixed choices) asks ``run_file`` before reading it: one of the five
   asks ``is_locked``, any other ``refuses_locked``;
4. no code in ``evals/`` but ``run_file`` holds "-hidden" or "-locked" in
   a string, so no measure names a hidden set's path of its own.

What it cannot see: scripts outside ``evals/`` (``scripts/``, drafts under
``data/``); a path pieced together from parts at run time; a measure that
reads a set some other way and takes no ``--set``; and the results files
of the measures not among the five, which they still write themselves
(none of them can read a hidden set: rule 3 refuses one).
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[2] / "evals"
KEEPERS = frozenset({"spoken_run", "ask_run", "edit_run", "name_run", "name_table_run"})
# The readers of the sets that can be a hidden half.
READERS = frozenset({"load_spoken_set", "load_ask_set", "load_edit_set", "load_name_set"})
# The modules those readers live in.
SET_MODULES = frozenset({"spoken_set", "ask_set", "edit_set", "name_set"})
# What a measure may not call, or name, to write or print on its own.
WRITERS = frozenset({"open", "write_text", "write_bytes", "write", "writelines", "dump"})
PRINTERS = frozenset({"print", "open", "__import__"})
# Modules a measure may not import: a log may reach the screen or a file unseen.
LOGGERS = frozenset({"logging", "importlib"})


def _modules() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(EVALS.glob("*.py")):
        yield path.stem, ast.parse(path.read_text(encoding="utf-8"))


def _has_main(tree: ast.Module) -> bool:
    return any(isinstance(node, ast.FunctionDef) and node.name == "main" for node in tree.body)


def _called(tree: ast.Module) -> set[str]:
    """The names of everything called in ``tree``: a plain name, or an attribute's last part."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


def _writes(tree: ast.Module) -> set[str]:
    """Every writer ``tree`` names: an attribute among ``WRITERS``, a name among ``PRINTERS``,
    or a module among ``LOGGERS`` imported."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in WRITERS:
            names.add(node.attr)
        elif isinstance(node, ast.Name) and node.id in PRINTERS:
            names.add(node.id)
        elif isinstance(node, ast.Import):
            names |= {one.name for one in node.names if one.name.split(".")[0] in LOGGERS}
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in LOGGERS:
            names.add(str(node.module))
    return names


def _reaches_a_reader(tree: ast.Module) -> bool:
    """Whether ``tree`` reaches a reader of a set that can be hidden, by name or by its module."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = (node.module or "").removeprefix("evals.")
            names = {alias.name for alias in node.names}
            if (
                names & READERS
                or module in SET_MODULES
                or (module == "evals" and names & SET_MODULES)
            ):
                return True
        elif isinstance(node, ast.Import):
            if any(alias.name.removeprefix("evals.") in SET_MODULES for alias in node.names):
                return True
        elif isinstance(node, ast.Attribute) and node.attr in READERS:
            return True
    return False


def _takes_a_set_file(tree: ast.Module) -> bool:
    """Whether the module adds a ``--set`` argument with no fixed choices: a path."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and any(isinstance(one, ast.Constant) and one.value == "--set" for one in node.args)
            and not any(keyword.arg == "choices" for keyword in node.keywords)
        ):
            return True
    return False


def _docstrings(tree: ast.Module) -> set[int]:
    """The ids of the docstring nodes of the module, its classes and its functions."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def _fail(rule: str, broken: list[str]) -> None:
    if broken:
        pytest.fail(f"{rule}: {', '.join(sorted(broken))}", pytrace=False)


def test_the_five_measures_write_and_print_only_through_run_file() -> None:
    broken = [
        f"{name} calls {call}"
        for name, tree in _modules()
        if name in KEEPERS
        for call in sorted(_writes(tree))
    ]
    _fail("a measure that can run a hidden half writes or prints through run_file", broken)


def test_a_measure_reading_a_set_that_can_be_hidden_is_one_of_the_five() -> None:
    broken = [
        name
        for name, tree in _modules()
        if _has_main(tree) and _reaches_a_reader(tree) and name not in KEEPERS
    ]
    _fail("a measure reading a set that can be hidden keeps its run through run_file", broken)


def test_a_measure_taking_a_set_file_asks_run_file_first() -> None:
    broken = []
    for name, tree in _modules():
        if not (_has_main(tree) and _takes_a_set_file(tree)):
            continue
        asks = "is_locked" if name in KEEPERS else "refuses_locked"
        if asks not in _called(tree):
            broken.append(f"{name} (should call {asks})")
    _fail("a measure taking a set file asks run_file whether it is a hidden half", broken)


def test_no_code_but_run_file_names_a_hidden_sets_path() -> None:
    broken = []
    for name, tree in _modules():
        if name == "run_file":
            continue
        skipped = _docstrings(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in skipped
                and ("-hidden" in node.value or "-locked" in node.value)
            ):
                broken.append(f"{name} line {node.lineno}")
    _fail("no code but run_file writes a hidden set's path", broken)
