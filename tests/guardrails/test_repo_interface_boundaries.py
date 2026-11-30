"""这个文件是守卫：真包里界面（`ui/`）的边界，用第二种办法查。

分层检查已经通过表管着这些引用。这里不用表，直接查源码，所以只改表就放不开它们。
只有 `ui/` 导入 Streamlit；`ui/` 除 Streamlit 外不导入别的第三方库，
Streamlit 顺带装上的 `pandas`、`numpy` 也不行；
Streamlit 重新运行页面后还留着的状态 `session_state`，只有 `ui/` 里提到它。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"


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


def package_files() -> list[Path]:
    """返回真包里所有 .py 文件，排好序。"""
    return sorted(PACKAGE_DIR.rglob("*.py"))


def names_session_state(path: Path) -> bool:
    """`path` 里有没有提到 `session_state`：当属性、当名字，或当导入的名字。"""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Attribute) and node.attr == "session_state":
            return True
        if isinstance(node, ast.Name) and node.id == "session_state":
            return True
        if isinstance(node, ast.alias) and node.name == "session_state":
            return True
    return False


def test_only_the_interface_imports_streamlit() -> None:
    """导入 Streamlit 的文件至少有一个，而且全都在 `ui/` 里。"""
    importers = [
        relative(path)
        for path in package_files()
        if any(module.partition(".")[0] == "streamlit" for module in imported(path))
    ]

    assert importers, "the interface is expected to use Streamlit"
    assert all(name.startswith("ui/") for name in importers), importers


def test_the_interface_imports_nothing_third_party_but_streamlit() -> None:
    """`ui/` 每个文件导入的，不是标准库，就是 `ledger_hand`，或 `streamlit`。"""
    files = sorted((PACKAGE_DIR / "ui").rglob("*.py"))
    assert files, "ui is expected to exist"
    for path in files:
        for module in imported(path):
            top = module.partition(".")[0]
            allowed = top in sys.stdlib_module_names or top in {"ledger_hand", "streamlit"}
            assert allowed, (relative(path), module)


def test_what_lasts_between_reruns_is_named_only_in_the_interface() -> None:
    """提到 `session_state` 的文件至少有一个，而且全都在 `ui/` 里。
    只算当属性、名字或导入的名字用的，字符串里、注释里的不算。
    """
    namers = [relative(path) for path in package_files() if names_session_state(path)]

    assert namers, "the interface is expected to keep its state"
    assert all(name.startswith("ui/") for name in namers), namers
