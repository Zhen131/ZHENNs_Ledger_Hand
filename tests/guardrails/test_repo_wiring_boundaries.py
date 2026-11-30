"""这个文件是守卫：真包里 `wiring.py`（把各个零件接在一起的模块）的边界，用第二种办法查。

分层检查已经通过表管着这些边界。这里不用表，直接查源码，所以只改表就放不开它们。
包里只有 `wiring.py` 导入 `tzlocal`（读本机时区的库）；只有 `ui/` 引用 `wiring.py`；
`flows/` 从不引用它，也不引用 `ui/`。
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"
WIRING = "ledger_hand.wiring"


def imported(path: Path) -> set[str]:
    """返回 `path` 导入的所有模块名，`from 包 import 名字` 另外记成「包.名字」。"""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative imports are not expected here"
            module = node.module or ""
            found.add(module)
            found.update(f"{module}.{alias.name}" for alias in node.names)
    return found


def relative(path: Path) -> str:
    """返回 `path` 相对包根的路径，用 `/` 分隔。"""
    return path.relative_to(PACKAGE_DIR).as_posix()


def package_files() -> list[Path]:
    """返回真包里所有 .py 文件，排好序。"""
    return sorted(PACKAGE_DIR.rglob("*.py"))


def test_only_the_wiring_module_imports_tzlocal() -> None:
    """真包里导入 `tzlocal` 的文件，恰好只有 `wiring.py` 一个。"""
    importers = [
        relative(path)
        for path in package_files()
        if any(module.partition(".")[0] == "tzlocal" for module in imported(path))
    ]

    assert importers == ["wiring.py"]


def test_only_the_interface_imports_the_wiring_module() -> None:
    """真包里引用 `wiring` 的文件，都在 `ui/` 里。"""
    importers = [
        relative(path)
        for path in package_files()
        if any(module == WIRING or module.startswith(WIRING + ".") for module in imported(path))
    ]

    assert all(name.startswith("ui/") for name in importers), importers


def test_the_flows_import_neither_the_wiring_module_nor_the_interface() -> None:
    """`flows/` 每个文件导入的模块，都不以 `ledger_hand.wiring` 或 `ledger_hand.ui` 开头。"""
    files = sorted((PACKAGE_DIR / "flows").rglob("*.py"))
    assert files, "flows is expected to exist"
    for path in files:
        for module in imported(path):
            assert not module.startswith((WIRING, "ledger_hand.ui")), (relative(path), module)
