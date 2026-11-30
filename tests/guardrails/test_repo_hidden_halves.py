"""这个文件是守卫：锁起来的那一半考题，只能通过 `evals/run_file.py` 这一处保存成绩。

2026-11-28 起，锁起来的那一半只保存合计，逐句成绩不写进文件，也不打印。
每个量分程序都经过 `run_file`，这条才成立。所以守卫读 `evals/*.py` 的源码，查四条规矩。
能跑锁起来那一半的 5 个程序，自己不打开文件、不写、不打印、不记日志；
有 `main`、碰得到这类考题读取函数的程序，是这 5 个之一；从命令行收考题文件的先问 `run_file`；
除 `run_file` 外，代码的字符串里不含 "-hidden"、"-locked"（说明文字不算）。
它看不到 `evals/` 外面的脚本、运行时拼出来的路径，和不带 `--set` 另想办法读考题的程序。
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[2] / "evals"
KEEPERS = frozenset({"spoken_run", "ask_run", "edit_run", "name_run", "name_table_run"})
# 读取「可能是锁起来那一半」的考题集的函数。
READERS = frozenset({"load_spoken_set", "load_ask_set", "load_edit_set", "load_name_set"})
# 这些读取函数所在的模块。
SET_MODULES = frozenset({"spoken_set", "ask_set", "edit_set", "name_set"})
# 量分程序不许自己调用、也不许提到的东西：它们会自己写文件或打印。
WRITERS = frozenset({"open", "write_text", "write_bytes", "write", "writelines", "dump"})
PRINTERS = frozenset({"print", "open", "__import__"})
# 量分程序不许导入的模块：日志可能悄悄写到屏幕或文件里。
LOGGERS = frozenset({"logging", "importlib"})


def _modules() -> Iterator[tuple[str, ast.Module]]:
    """依次给出 `evals/*.py` 里每个模块的名字和语法树。"""
    for path in sorted(EVALS.glob("*.py")):
        yield path.stem, ast.parse(path.read_text(encoding="utf-8"))


def _has_main(tree: ast.Module) -> bool:
    """模块顶层有没有叫 `main` 的函数。"""
    return any(isinstance(node, ast.FunctionDef) and node.name == "main" for node in tree.body)


def _called(tree: ast.Module) -> set[str]:
    """返回 `tree` 里调用过的所有名字：普通名字，或属性的最后一段。"""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


def _writes(tree: ast.Module) -> set[str]:
    """返回 `tree` 里提到的写入或打印手段。

    包括 `WRITERS` 里的属性、`PRINTERS` 里的名字，和导入的 `LOGGERS` 里的模块。
    """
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
    """`tree` 有没有碰到读取「可能锁起来」的考题集的函数：按名字，或经它所在的模块。"""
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
    """模块有没有加一个没有固定可选项的 `--set` 参数，也就是让人给一个文件路径。"""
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
    """返回模块、类、函数的说明文字节点的 id。"""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def _fail(rule: str, broken: list[str]) -> None:
    """有违反的，就让测试失败，信息是规矩加上排好序的违反清单。"""
    if broken:
        pytest.fail(f"{rule}: {', '.join(sorted(broken))}", pytrace=False)


def test_the_five_measures_write_and_print_only_through_run_file() -> None:
    """能跑锁起来那一半的 5 个量分程序，连 `open`、`print`、`write_text` 这类名字都不提。
    也不导入 `logging`、`importlib`，不用 `__import__`。这些事只交给 `run_file`。
    """
    broken = [
        f"{name} calls {call}"
        for name, tree in _modules()
        if name in KEEPERS
        for call in sorted(_writes(tree))
    ]
    _fail("a measure that can run a hidden half writes or prints through run_file", broken)


def test_a_measure_reading_a_set_that_can_be_hidden_is_one_of_the_five() -> None:
    """有 `main` 的量分程序，只要碰得到这类考题读取函数，就必须是这 5 个之一。"""
    broken = [
        name
        for name, tree in _modules()
        if _has_main(tree) and _reaches_a_reader(tree) and name not in KEEPERS
    ]
    _fail("a measure reading a set that can be hidden keeps its run through run_file", broken)


def test_a_measure_taking_a_set_file_asks_run_file_first() -> None:
    """从命令行收考题文件（`--set`，没有固定选项）的量分程序，要先问 `run_file`：
    这 5 个调 `is_locked`，别的调 `refuses_locked`。
    """
    broken = []
    for name, tree in _modules():
        if not (_has_main(tree) and _takes_a_set_file(tree)):
            continue
        asks = "is_locked" if name in KEEPERS else "refuses_locked"
        if asks not in _called(tree):
            broken.append(f"{name} (should call {asks})")
    _fail("a measure taking a set file asks run_file whether it is a hidden half", broken)


def test_no_code_but_run_file_names_a_hidden_sets_path() -> None:
    """除 `run_file` 外，`evals/` 里没有代码在字符串里写 "-hidden" 或 "-locked"。
    说明文字不算。
    """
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
