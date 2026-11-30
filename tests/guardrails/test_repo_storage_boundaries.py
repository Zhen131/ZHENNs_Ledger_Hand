"""这个文件是守卫：真包里存储那一层（`storage/`，把买卖存进小账）的边界，用第二种办法查。

分层检查已经通过表管着这些边界。这里不用表，直接查源码，所以只改表就放不开它们。
只有 `storage/` 导入 `sqlite3`；`storage/` 引用本包时，只许引用 `core`、`ports`、`settings`
和它自己；`ports.py` 导入的本包内容，仍然只来自 `core`。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"
STORAGE_MAY_IMPORT = {"core", "ports", "settings", "storage"}


def imported(path: Path) -> set[str]:
    """返回 `path` 导入的所有模块名；遇到相对引用就让测试失败。"""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative imports are not expected here"
            found.add(node.module or "")
    return found


def relative(path: Path) -> str:
    """返回 `path` 相对包根的路径，用 `/` 分隔。"""
    return path.relative_to(PACKAGE_DIR).as_posix()


def test_only_the_storage_plug_imports_sqlite3() -> None:
    """导入 `sqlite3` 的文件至少有一个，而且全都在 `storage/` 里。"""
    importers = [
        relative(path)
        for path in sorted(PACKAGE_DIR.rglob("*.py"))
        if any(module.partition(".")[0] == "sqlite3" for module in imported(path))
    ]

    assert importers, "the storage plug is expected to use sqlite3"
    assert all(name.startswith("storage/") for name in importers), importers


def test_the_storage_plug_imports_only_the_core_the_ports_the_settings_and_itself() -> None:
    """`storage/` 每个文件导入的，不是标准库，
    就是本包的 `core`、`ports`、`settings`、`storage`。
    """
    files = sorted((PACKAGE_DIR / "storage").rglob("*.py"))
    assert files, "storage is expected to exist"
    for path in files:
        for module in imported(path):
            top, _, rest = module.partition(".")
            if top == "ledger_hand":
                assert rest.split(".")[0] in STORAGE_MAY_IMPORT, (relative(path), module)
            else:
                assert top in sys.stdlib_module_names, (relative(path), module)


def test_the_ports_file_names_the_storage_shapes_from_the_core_only() -> None:
    """`ports.py` 导入本包的内容，只来自 `core`。
    其余只能是 `__future__`、`enum`、`collections.abc`、`dataclasses`、`typing` 这 5 个标准库模块。
    """
    for module in imported(PACKAGE_DIR / "ports.py"):
        top, _, rest = module.partition(".")
        if top == "ledger_hand":
            assert rest.startswith("core."), module
        else:
            assert module in {"__future__", "enum", "collections.abc", "dataclasses", "typing"}
