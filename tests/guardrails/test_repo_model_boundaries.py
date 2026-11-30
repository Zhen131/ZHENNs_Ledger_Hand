"""这个文件是守卫：真包里模型那一层（`llm/`）和设置的边界，用第二种办法查。

分层检查已经通过表管着这些边界。这里不用表，直接查源码，所以只改表就放不开它们。
只有 `llm/` 导入 `httpx`（发网络请求的库）；`ports.py` 不导入第三方库；
只有 `settings.py` 读环境变量。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"
ENVIRONMENT_NAMES = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}


def package_files() -> list[Path]:
    """返回真包里所有 .py 文件，排好序。"""
    return sorted(PACKAGE_DIR.rglob("*.py"))


def top_level_imports(path: Path) -> set[str]:
    """返回 `path` 导入的模块的顶层名字（点号前的部分）；相对引用不算。"""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


def reads_the_environment(path: Path) -> bool:
    """`path` 有没有读环境变量：取 `environ`、`getenv` 这类属性，或从 `os` 导入它们（含 `*`）。"""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Attribute) and node.attr in ENVIRONMENT_NAMES:
            return True
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "os"
            and any(alias.name in ENVIRONMENT_NAMES | {"*"} for alias in node.names)
        ):
            return True
    return False


def relative(path: Path) -> str:
    """返回 `path` 相对包根的路径，用 `/` 分隔。"""
    return path.relative_to(PACKAGE_DIR).as_posix()


def test_only_the_model_plugs_import_httpx() -> None:
    """导入 `httpx` 的文件至少有一个，而且全都在 `llm/` 里。"""
    importers = [relative(path) for path in package_files() if "httpx" in top_level_imports(path)]

    assert importers, "the model plug is expected to use httpx"
    assert all(name.startswith("llm/") for name in importers), importers


def test_the_ports_file_imports_only_the_standard_library_and_the_core() -> None:
    """`ports.py` 导入的顶层模块，不是标准库，就是本包 `ledger_hand`。"""
    imports = top_level_imports(PACKAGE_DIR / "ports.py")

    assert imports <= set(sys.stdlib_module_names) | {"ledger_hand"}, imports


def test_only_the_settings_module_reads_the_environment() -> None:
    """真包里读环境变量的文件，只有 `settings.py` 一个。"""
    readers = [relative(path) for path in package_files() if reads_the_environment(path)]

    assert readers == ["settings.py"]
