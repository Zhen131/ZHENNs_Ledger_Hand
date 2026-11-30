"""这个文件是守卫：真包里 `extraction/`（把一段话变成买卖草稿）的边界，用第二种办法查。

分层检查已经通过它的表管着这些边界。这里不用表，直接查源码，所以只改表就放不开它们。
查四件事：只导入标准库、`core` 和 `ports`；完全不导入 `time` 模块；
不调读时钟或本机时区的方法；不碰环境变量。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

EXTRACTION_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand" / "extraction"
ALLOWED_PARTS = {"core", "ports", "extraction"}
CLOCK_CALLS = {"now", "utcnow", "today", "timestamp", "fromtimestamp", "from_file"}
ENVIRONMENT_NAMES = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}


def extraction_files() -> list[Path]:
    """返回 `extraction/` 里所有 .py 文件；这个文件夹不存在就让测试失败。"""
    files = sorted(EXTRACTION_DIR.rglob("*.py"))
    assert files, "extraction is expected to exist"
    return files


def imported_modules(path: Path) -> set[str]:
    """返回 `path` 导入的所有模块名；遇到相对引用就让测试失败。"""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative imports are not expected here"
            found.add(node.module or "")
    return found


def test_extraction_imports_only_the_standard_library_the_core_and_the_ports() -> None:
    """`extraction/` 每个文件导入的，不是标准库（但不含 `time`），
    就是本包的 `core`、`ports`、`extraction`。
    """
    for path in extraction_files():
        for module in imported_modules(path):
            top, _, rest = module.partition(".")
            if top == "ledger_hand":
                assert rest.split(".")[0] in ALLOWED_PARTS, (path.name, module)
            else:
                assert top in sys.stdlib_module_names, (path.name, module)
                assert top != "time", (path.name, module)


def test_extraction_calls_nothing_that_reads_the_clock_or_the_machines_zone() -> None:
    """`extraction/` 里没有对任何东西调 `.now()`、`.utcnow()`、`.today()`、
    `.timestamp()`、`.fromtimestamp()`、`.from_file()`；每次调 `.astimezone()` 都带了参数。
    也没有内容正好是 "localtime" 的字符串。
    """
    for path in extraction_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                name = node.func.attr
                assert name not in CLOCK_CALLS, (path.name, node.lineno, name)
                if name == "astimezone":
                    assert node.args or node.keywords, (path.name, node.lineno)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value != "localtime", (path.name, node.lineno)


def test_extraction_names_no_environment_variable() -> None:
    """`extraction/` 的每个文件，都不把 `environ`、`getenv` 这类名字当变量名或属性用。
    字符串里、注释里的不算。
    """
    for path in extraction_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ENVIRONMENT_NAMES, (path.name, node.lineno)
            if isinstance(node, ast.Name):
                assert node.id not in ENVIRONMENT_NAMES, (path.name, node.lineno)
