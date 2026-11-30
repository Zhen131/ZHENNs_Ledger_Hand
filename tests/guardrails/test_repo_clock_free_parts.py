"""这个文件是守卫：真包里的 `asking/` 和 `flows/` 不读时钟，也不读本机时区。

记一段话的每一步，当前时刻和时区都由外面递进来，分层检查已经这样管着这两层。
这里是第二道关：不用分层表，直接查源码，所以只改表就放不开它。
查它们不导入 `time` 模块、不调读时钟或本机时区的方法、不碰环境变量。
也不许有内容正好是 "localtime" 的字符串；注释里的、"/etc/localtime" 不算。
`asking/` 另外只许导入标准库、`core` 和 `ports`。
判断时钟和时区的函数是 `clock_problems`，同一文件夹里另有一份测试直接测它。
"""

from __future__ import annotations

import ast
import enum
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "ledger_hand"
PARTS = ("asking", "flows")
CLOCK_CALLS = {"now", "utcnow", "today", "timestamp", "fromtimestamp", "from_file"}
# 就算只是提到、没有调用，也等于把时钟交给以后调用它的人。
# 它们属于哪几个类，和分层检查里一样。
CLOCK_METHODS = {"now", "utcnow", "today"}
CLOCK_OWNERS = {"datetime", "date"}
ENVIRONMENT_NAMES = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}
ASKING_MAY_IMPORT = {"core", "ports", "asking"}


class Rule(enum.Enum):
    """守卫的两条规则：一个问题违反的是哪一条。"""

    TIME_MODULE = "imports the time module"
    CLOCK_OR_ZONE = "reads the clock or the machine's zone"


@dataclass(frozen=True)
class Problem:
    """守卫在一段源码里找到的一个问题。"""

    line: int
    rule: Rule
    detail: str


def clock_problems(source: str) -> list[Problem]:
    """返回 `source` 里每一处导入 `time` 模块、读时钟或本机时区的写法。

    一处都没有，就返回空清单。
    """
    tree = ast.parse(source)
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    problems: list[Problem] = []
    for node in ast.walk(tree):
        for rule, detail in (
            (Rule.TIME_MODULE, _time_module_import(node)),
            (Rule.CLOCK_OR_ZONE, _clock_or_zone_read(node, called)),
        ):
            if detail is not None:
                problems.append(Problem(getattr(node, "lineno", 1), rule, detail))
    return problems


def _time_module_import(node: ast.AST) -> str | None:
    if isinstance(node, ast.Import):
        modules = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        if node.level:
            # 光看文字，看不出相对引用引到了哪里。
            return "relative imports are not expected here"
        modules = [node.module or ""]
    else:
        return None
    if any(module.partition(".")[0] == "time" for module in modules):
        return "imports the time module"
    return None


def _clock_or_zone_read(node: ast.AST, called: set[int]) -> str | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        name = node.func.attr
        if name in CLOCK_CALLS:
            return f"calls .{name}()"
        if name == "astimezone" and _zone_given(node) is None:
            return "astimezone() without a zone uses the machine's zone"
    if (
        isinstance(node, ast.Attribute)
        and node.attr in CLOCK_METHODS
        and id(node) not in called
        and _last_name(node.value) in CLOCK_OWNERS
    ):
        return f"hands over .{node.attr} of {_last_name(node.value)} without calling it"
    if isinstance(node, ast.Constant) and node.value == "localtime":
        return 'names the zone "localtime"'
    return None


def _zone_given(call: ast.Call) -> ast.expr | None:
    """递给 `astimezone` 的时区；没给，或给的就是 `None`，返回 `None`。"""
    zone: ast.expr | None = call.args[0] if call.args else None
    for keyword in call.keywords:
        if keyword.arg == "tz":
            zone = keyword.value
    if isinstance(zone, ast.Constant) and zone.value is None:
        return None
    return zone


def _last_name(node: ast.expr) -> str | None:
    """`a.b.c` 或 `c` 里最后一个名字；别的写法返回 `None`。"""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def problems_in(path: Path, rule: Rule) -> list[Problem]:
    """读出文件 `path`，返回其中违反 `rule` 的问题。"""
    return [
        problem
        for problem in clock_problems(path.read_text(encoding="utf-8"))
        if problem.rule is rule
    ]


def files_of(part: str) -> list[Path]:
    """返回真包里 `part` 这一层的所有 .py 文件；这一层不存在就让测试失败。"""
    files = sorted((PACKAGE_DIR / part).rglob("*.py"))
    assert files, f"{part} is expected to exist"
    return files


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


@pytest.mark.parametrize("part", PARTS)
def test_the_part_does_not_import_the_time_module(part: str) -> None:
    """`asking/` 和 `flows/` 的每个文件，都不导入 `time` 模块。"""
    for path in files_of(part):
        assert problems_in(path, Rule.TIME_MODULE) == [], path.name


def test_asking_imports_only_the_standard_library_the_core_and_the_ports() -> None:
    """`asking/` 每个文件导入的，不是标准库，就是本包的 `core`、`ports`、`asking`。"""
    for path in files_of("asking"):
        for module in imported(path):
            top, _, rest = module.partition(".")
            if top == "ledger_hand":
                assert rest.split(".")[0] in ASKING_MAY_IMPORT, (path.name, module)
            else:
                assert top in sys.stdlib_module_names, (path.name, module)


@pytest.mark.parametrize("part", PARTS)
def test_the_part_calls_nothing_that_reads_the_clock_or_the_machines_zone(part: str) -> None:
    """`asking/` 和 `flows/` 的每个文件，都不调读时钟、读本机时区的方法。
    也不把 `datetime`、`date` 的 `now` 这类方法不调用就递出去。
    也没有内容正好是 "localtime" 的字符串。
    """
    for path in files_of(part):
        assert problems_in(path, Rule.CLOCK_OR_ZONE) == [], path.name


@pytest.mark.parametrize("part", PARTS)
def test_the_part_names_no_environment_variable(part: str) -> None:
    """`asking/` 和 `flows/` 的每个文件，都不把 `environ`、`getenv` 这类名字当变量名或属性用。
    字符串里、注释里的不算。
    """
    for path in files_of(part):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ENVIRONMENT_NAMES, (path.name, node.lineno)
            if isinstance(node, ast.Name):
                assert node.id not in ENVIRONMENT_NAMES, (path.name, node.lineno)
