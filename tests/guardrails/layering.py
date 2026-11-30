"""这个文件是「分层检查」：包里哪一层能引用哪一层，由它来查。

给它一个包的文件夹，它读里面每个 Python 文件，报告下面分层表不允许的每一处引用。
对 `core/` 还查：读时钟、读本机时区、调会碰到程序外面的内置函数、用浮点数。
对 `extraction/`、`asking/`、`flows/`、`ledger/`、`assistant/`，也查读时钟和读本机时区。
这几层可以为别的用途导入 `time` 模块，所以也查通过它读的。
除了 `settings.py`，哪里都查读环境变量。
它只读源码文字，不导入也不运行被查的包，也不评判给它的文件夹以外的东西。
"""

from __future__ import annotations

import ast
import enum
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


class Area(enum.Enum):
    """包的一层；值是它的文件夹名或模块名。"""

    ROOT = "__init__"
    CORE = "core"
    PORTS = "ports"
    EXTRACTION = "extraction"
    ASKING = "asking"
    EXPORT = "export"
    LLM = "llm"
    STORAGE = "storage"
    LEDGER = "ledger"
    ASSISTANT = "assistant"
    SETTINGS = "settings"
    FLOWS = "flows"
    WIRING = "wiring"
    UI = "ui"


class Reason(enum.Enum):
    """一行为什么被报告。"""

    UNPARSEABLE_FILE = "file cannot be parsed"
    UNKNOWN_AREA = "not in the layering table"
    INTERNAL_IMPORT = "imports a part of the package it may not use"
    STDLIB_IMPORT = "imports a standard-library module outside its allow-list"
    RESERVED_MODULE = "imports a module reserved for another part"
    THIRD_PARTY_IMPORT = "imports a third-party module nobody was granted"
    REPO_SIDE_IMPORT = "imports repository-side code"
    DYNAMIC_IMPORT = "imports by name at run time"
    CLOCK_READ = "reads the current time or date"
    LOCAL_ZONE_READ = "reads the machine's time zone"
    OUTSIDE_WORLD_BUILTIN = "calls a builtin that reaches outside the program"
    FLOAT_USE = "uses a floating-point number"
    ENVIRONMENT_READ = "touches environment variables outside the settings module"


@dataclass(frozen=True)
class Violation:
    """一处被报告的违规；`path` 从包的文件夹名开始。"""

    path: Path
    line: int
    reason: Reason
    detail: str

    def __str__(self) -> str:
        # 用 `as_posix()`：macOS 和 Linux 上文字不变，Windows 上也用 `/` 分隔。
        return f"{self.path.as_posix()}:{self.line}: {self.reason.value}: {self.detail}"


@dataclass(frozen=True)
class AreaRule:
    """一层除了自己，还能引用哪些层、哪些标准库模块。"""

    areas: frozenset[Area]
    stdlib: frozenset[str]


ANY_STDLIB = frozenset(sys.stdlib_module_names)

# 只做计算、从不碰外面世界的标准库模块。
# 文件、网络、数据库、进程、随机数和时钟，都不该出现在这里。
CORE_STDLIB = frozenset(
    {
        "__future__",
        "abc",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "fractions",
        "functools",
        "itertools",
        "math",
        "numbers",
        "operator",
        "re",
        "string",
        "typing",
        "unicodedata",
        "zoneinfo",
    }
)

# `ports.py` 只声明形状：类型标注和纯数据类型。
PORTS_STDLIB = frozenset({"__future__", "abc", "collections", "dataclasses", "enum", "typing"})

_EVERY_AREA = frozenset(Area)
_CORE_AND_PORTS = frozenset({Area.CORE, Area.PORTS})
_PLUG_IMPORTS = frozenset({Area.CORE, Area.PORTS, Area.SETTINGS})
# 一个个写出来，所以新加一层之后，要先在这里加上，`flows/` 才能引用它。
# `wiring.py` 读时钟和本机时区，并引用 `flows/`；`flows/` 从不反过来引用它。
_FLOWS_IMPORTS = frozenset(
    {
        Area.ROOT,
        Area.CORE,
        Area.PORTS,
        Area.EXTRACTION,
        Area.ASKING,
        Area.EXPORT,
        Area.LLM,
        Area.STORAGE,
        Area.LEDGER,
        Area.ASSISTANT,
        Area.SETTINGS,
    }
)

LAYERING_TABLE: dict[Area, AreaRule] = {
    Area.CORE: AreaRule(areas=frozenset(), stdlib=CORE_STDLIB),
    Area.PORTS: AreaRule(areas=frozenset({Area.CORE}), stdlib=PORTS_STDLIB),
    Area.EXTRACTION: AreaRule(areas=_CORE_AND_PORTS, stdlib=ANY_STDLIB),
    Area.ASKING: AreaRule(areas=_CORE_AND_PORTS, stdlib=ANY_STDLIB),
    Area.EXPORT: AreaRule(areas=_CORE_AND_PORTS, stdlib=ANY_STDLIB),
    Area.LLM: AreaRule(areas=_PLUG_IMPORTS, stdlib=ANY_STDLIB),
    Area.STORAGE: AreaRule(areas=_PLUG_IMPORTS, stdlib=ANY_STDLIB),
    Area.LEDGER: AreaRule(areas=_CORE_AND_PORTS, stdlib=ANY_STDLIB),
    Area.ASSISTANT: AreaRule(
        areas=frozenset({Area.CORE, Area.PORTS, Area.EXTRACTION}), stdlib=ANY_STDLIB
    ),
    Area.SETTINGS: AreaRule(areas=frozenset(), stdlib=ANY_STDLIB),
    Area.FLOWS: AreaRule(areas=_FLOWS_IMPORTS, stdlib=ANY_STDLIB),
    Area.WIRING: AreaRule(areas=_EVERY_AREA - {Area.UI}, stdlib=ANY_STDLIB),
    Area.UI: AreaRule(areas=_EVERY_AREA, stdlib=ANY_STDLIB),
    Area.ROOT: AreaRule(areas=frozenset(), stdlib=ANY_STDLIB),
}

# 这些模块只许写明的几层引用，不管那一层的其他规则怎么写。
# 集合为空，表示包里哪一层都不许引用它。
RESERVED_MODULES: dict[str, frozenset[Area]] = {
    "streamlit": frozenset({Area.UI}),
    "httpx": frozenset({Area.LLM}),
    "sqlite3": frozenset({Area.STORAGE}),
    "tzlocal": frozenset({Area.WIRING}),
}

# 这些顶层文件夹可以引用包，包永远不许反过来引用它们。
REPO_SIDE_DIRECTORIES = frozenset({"scripts", "evals", "tests"})

_AREA_BY_NAME = {area.value: area for area in Area}
_CLOCK_METHODS = frozenset({"now", "utcnow", "today"})
_CLOCK_OWNERS = frozenset({"datetime", "date"})
_OUTSIDE_WORLD_BUILTINS = frozenset(
    {"open", "input", "print", "breakpoint", "eval", "exec", "compile"}
)
_DYNAMIC_IMPORTERS = frozenset({"__import__", "import_module"})
# 按名字造时区的两种办法：带缓存的构造函数，和不带缓存的 `no_cache`。
_ZONE_CONSTRUCTORS = frozenset({"ZoneInfo", "no_cache"})
_FLOAT_MAKERS = frozenset({"float", "complex", "__float__", "__complex__", "from_float"})
# 设置只在一个地方读：只有 `settings` 这一层能碰环境变量。
ENVIRONMENT_AREAS = frozenset({Area.SETTINGS})
# 这几层由外面把当前时刻和时区递进来，自己从不去读本机。
CLOCK_FREE_AREAS = frozenset(
    {Area.CORE, Area.EXTRACTION, Area.ASKING, Area.FLOWS, Area.LEDGER, Area.ASSISTANT}
)
# 不读时钟的几层里，除 `core` 外，可以为别的用途导入 `time` 模块。
# 所以要查它们有没有通过这个模块读时钟和时区。
# `core` 根本不许导入这个模块，那一条按导入违规来报。
TIME_MODULE_AREAS = CLOCK_FREE_AREAS - {Area.CORE}
# `time` 模块里读时钟的那些名字；再下面一组，是读本机时区的那些名字。
_TIME_MODULE_CLOCK = frozenset(
    {
        "time",
        "time_ns",
        "monotonic",
        "monotonic_ns",
        "perf_counter",
        "perf_counter_ns",
        "process_time",
        "process_time_ns",
        "thread_time",
        "thread_time_ns",
        "clock_gettime",
        "clock_gettime_ns",
        "gmtime",
        "asctime",
    }
)
_TIME_MODULE_ZONE = frozenset(
    {"localtime", "ctime", "mktime", "strftime", "tzname", "timezone", "altzone", "daylight"}
)
# Python 代码碰环境变量的几种办法：映射、它的字节版本，
# 以及读、设、删一个变量的函数。
_ENVIRONMENT_NAMES = frozenset({"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"})
# 提供它们的模块：`os`，和它背后的平台模块。
_ENVIRONMENT_MODULES = frozenset({"os", "posix", "nt"})

_Found = tuple[int, Reason, str]


@dataclass(frozen=True)
class _SourceFile:
    package_dir: Path
    relative: Path
    area: Area

    @property
    def package_name(self) -> str:
        return self.package_dir.name

    @property
    def shown(self) -> Path:
        return Path(self.package_name) / self.relative

    @property
    def context(self) -> tuple[str, ...]:
        """这个文件里的相对引用，是按哪个包的位置来解析的。"""
        return (self.package_name, *self.relative.parts[:-1])


def check_package(package_dir: Path) -> list[Violation]:
    """这个函数返回 `package_dir` 下找到的每一处分层违规，按文件和行号排好。

    给的文件夹里没有 `__init__.py`，说明不是包，抛出 `ValueError`。
    """
    if not (package_dir / "__init__.py").is_file():
        raise ValueError(f"not a package directory: {package_dir}")
    violations: list[Violation] = []
    for path in package_dir.rglob("*.py"):
        violations.extend(_check_file(package_dir, path.relative_to(package_dir)))
    return sorted(violations, key=lambda found: (found.path, found.line, found.reason.name))


def _check_file(package_dir: Path, relative: Path) -> list[Violation]:
    shown = Path(package_dir.name) / relative
    area_name = relative.stem if len(relative.parts) == 1 else relative.parts[0]
    area = _AREA_BY_NAME.get(area_name)
    if area is None:
        detail = f"add a row for {area_name!r} before putting code there"
        return [Violation(shown, 1, Reason.UNKNOWN_AREA, detail)]
    try:
        tree = ast.parse((package_dir / relative).read_text(encoding="utf-8"))
    except (SyntaxError, ValueError) as error:
        return [Violation(shown, 1, Reason.UNPARSEABLE_FILE, str(error))]
    file = _SourceFile(package_dir, relative, area)
    found = [*_import_findings(file, tree), *_dynamic_import_findings(tree)]
    if area not in ENVIRONMENT_AREAS:
        found.extend(_environment_findings(tree))
    if area in CLOCK_FREE_AREAS:
        found.extend(_clock_findings(tree))
        found.extend(_local_zone_findings(tree))
    if area in TIME_MODULE_AREAS:
        found.extend(_time_module_findings(tree))
    if area is Area.CORE:
        found.extend(_outside_world_findings(tree))
        found.extend(_float_findings(tree))
    return [Violation(shown, line, reason, detail) for line, reason, detail in found]


def _import_findings(file: _SourceFile, tree: ast.AST) -> Iterator[_Found]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets = [tuple(alias.name.split(".")) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            targets = _from_import_targets(file, node)
        else:
            continue
        for target in targets:
            problem = _judge_import(file, target)
            if problem is not None:
                yield (node.lineno, *problem)


def _from_import_targets(file: _SourceFile, node: ast.ImportFrom) -> list[tuple[str, ...]]:
    """把 `from X import a, b` 解析成绝对的点号路径。

    空元组表示一条爬到了包外面去的相对引用。
    """
    module = tuple(node.module.split(".")) if node.module else ()
    if node.level:
        climbed = node.level - 1
        if climbed >= len(file.context):
            return [()]
        module = (*file.context[: len(file.context) - climbed], *module)
    if module != (file.package_name,):
        return [module]
    # `from 包 import 名字`：这个名字，要么是包的一块，
    # 要么是包自己的 `__init__` 里定义的东西。
    return [
        (*module, alias.name) if _is_part_of_package(file, alias.name) else module
        for alias in node.names
    ]


def _is_part_of_package(file: _SourceFile, name: str) -> bool:
    if name in _AREA_BY_NAME:
        return True
    return (file.package_dir / name).is_dir() or (file.package_dir / f"{name}.py").is_file()


def _judge_import(file: _SourceFile, target: tuple[str, ...]) -> tuple[Reason, str] | None:
    if not target:
        return Reason.INTERNAL_IMPORT, "relative import climbs out of the package"
    if target[0] == file.package_name:
        return _judge_internal_import(file, target)
    return _judge_external_import(file, target[0])


def _judge_internal_import(file: _SourceFile, target: tuple[str, ...]) -> tuple[Reason, str] | None:
    dotted = ".".join(target)
    target_name = target[1] if len(target) > 1 else Area.ROOT.value
    target_area = _AREA_BY_NAME.get(target_name)
    if target_area is None:
        return Reason.INTERNAL_IMPORT, f"{dotted}: {target_name!r} is not in the layering table"
    if target_area is file.area or target_area in LAYERING_TABLE[file.area].areas:
        return None
    return Reason.INTERNAL_IMPORT, f"{file.area.value} may not import {dotted}"


def _judge_external_import(file: _SourceFile, top: str) -> tuple[Reason, str] | None:
    here = file.area.value
    if top in REPO_SIDE_DIRECTORIES:
        return Reason.REPO_SIDE_IMPORT, f"the package may not import {top}"
    if top in RESERVED_MODULES:
        if file.area in RESERVED_MODULES[top]:
            return None
        owners = sorted(area.value for area in RESERVED_MODULES[top])
        where = ", ".join(owners) if owners else "code outside the package"
        return Reason.RESERVED_MODULE, f"{top} is reserved for {where}; found in {here}"
    if top in ANY_STDLIB:
        if top in LAYERING_TABLE[file.area].stdlib:
            return None
        return Reason.STDLIB_IMPORT, f"{here} may not import {top}"
    return Reason.THIRD_PARTY_IMPORT, f"{top} has not been granted to {here}"


def _dynamic_import_findings(tree: ast.AST) -> Iterator[_Found]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called_name(node) in _DYNAMIC_IMPORTERS:
            yield node.lineno, Reason.DYNAMIC_IMPORT, f"{_called_name(node)}() hides an import"


def _environment_findings(tree: ast.AST) -> Iterator[_Found]:
    """`os.environ`、`os.getenv()` 这类，写法不同也查：
    当作任何东西的属性、按名字导入、或用 `getattr` 取。"""
    for node in ast.walk(tree):
        name = _environment_name(node)
        if name is not None:
            detail = f"{name} reads the environment; read settings through the settings module"
            yield getattr(node, "lineno", 1), Reason.ENVIRONMENT_READ, detail


def _environment_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Attribute) and node.attr in _ENVIRONMENT_NAMES:
        return node.attr
    if isinstance(node, ast.ImportFrom) and (node.module or "") in _ENVIRONMENT_MODULES:
        for alias in node.names:
            if alias.name in _ENVIRONMENT_NAMES or alias.name == "*":
                return f"from {node.module} import {alias.name}"
    if isinstance(node, ast.Call) and _called_name(node) == "getattr" and len(node.args) >= 2:
        named = node.args[1]
        if isinstance(named, ast.Constant) and named.value in _ENVIRONMENT_NAMES:
            return f"getattr(..., {named.value!r})"
    return None


def _clock_findings(tree: ast.AST) -> Iterator[_Found]:
    """对任何东西调 `.now()`、`.utcnow()`、`.today()` 都报；
    在 `datetime`、`date` 上只提到、没调用，也报。"""
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or node.attr not in _CLOCK_METHODS:
            continue
        if id(node) in called or _last_name(node.value) in _CLOCK_OWNERS:
            detail = f".{node.attr} asks the machine; take the moment as an argument instead"
            yield node.lineno, Reason.CLOCK_READ, detail


def _local_zone_findings(tree: ast.AST) -> Iterator[_Found]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        detail = _local_zone_detail(node)
        if detail is not None:
            yield node.lineno, Reason.LOCAL_ZONE_READ, detail


def _local_zone_detail(call: ast.Call) -> str | None:
    """说明 `call` 为什么碰到了本机时区；没碰到就返回 `None`。"""
    name = _called_name(call)
    if name == "astimezone" and _zone_argument(call, position=0) is None:
        return "astimezone() without a zone uses the machine's zone"
    if name == "fromtimestamp" and _zone_argument(call, position=1) is None:
        return "fromtimestamp() without a zone uses the machine's zone"
    if name in _ZONE_CONSTRUCTORS and _zone_key_is(call, "localtime"):
        return f'{name}("localtime") is the machine\'s zone'
    if name == "from_file":
        return "from_file() loads a zone from a file, which is how the machine's zone is read"
    if name == "timestamp":
        return "timestamp() takes a time without a zone to be in the machine's zone"
    return None


def _time_module_findings(tree: ast.AST) -> Iterator[_Found]:
    """通过 `time` 模块读时钟或本机时区的有哪些。

    查 `from time import ...` 里导入的名字，和以任何别名导入的 `time` 模块的属性。
    """
    module_names = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "time"
    }
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.module == "time" and node.level == 0:
            names = [alias.name for alias in node.names]
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in module_names
        ):
            names = [node.attr]
        for name in names:
            finding = _time_module_finding(name)
            if finding is not None:
                yield node.lineno, *finding


def _time_module_finding(name: str) -> tuple[Reason, str] | None:
    if name in _TIME_MODULE_CLOCK or name == "*":
        return Reason.CLOCK_READ, f"time.{name} asks the machine; take the moment as an argument"
    if name in _TIME_MODULE_ZONE:
        return (
            Reason.LOCAL_ZONE_READ,
            f"time.{name} reads the machine's zone; take it as an argument",
        )
    return None


def _outside_world_findings(tree: ast.AST) -> Iterator[_Found]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id in _OUTSIDE_WORLD_BUILTINS:
            yield node.lineno, Reason.OUTSIDE_WORLD_BUILTIN, f"{node.func.id}() is not pure"


def _float_findings(tree: ast.AST) -> Iterator[_Found]:
    """查浮点数常量，和把别的东西变成浮点数的调用。

    金额要用文字造出来的精确小数。这里看不到的，只能靠读代码：
    例如用 `/` 除两个整数，不带这些记号也会得到浮点数。
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float | complex):
            detail = f"{node.value!r} is not exact; build a decimal from text instead"
        elif isinstance(node, ast.Call) and _makes_a_float(node):
            detail = f"{_called_name(node)}() gives a number that is not exact"
        else:
            continue
        yield node.lineno, Reason.FLOAT_USE, detail


def _makes_a_float(call: ast.Call) -> bool:
    name = _called_name(call)
    if name in _FLOAT_MAKERS:
        return True
    return (
        name == "fromhex"
        and isinstance(call.func, ast.Attribute)
        and _last_name(call.func.value) == "float"
    )


def _called_name(call: ast.Call) -> str | None:
    return _last_name(call.func)


def _last_name(node: ast.expr) -> str | None:
    """`a.b.c` 或 `c` 里最后一个名字；别的写法返回 `None`。"""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _zone_argument(call: ast.Call, *, position: int) -> ast.expr | None:
    """调用里的时区参数；没给，或给的就是 `None`，返回 `None`。"""
    zone: ast.expr | None = None
    if len(call.args) > position:
        zone = call.args[position]
    for keyword in call.keywords:
        if keyword.arg == "tz":
            zone = keyword.value
    if isinstance(zone, ast.Constant) and zone.value is None:
        return None
    return zone


def _zone_key_is(call: ast.Call, text: str) -> bool:
    """时区的名字是不是 `text`；名字可以放第一个参数，也可以用关键字 `key` 给。"""
    given = [*call.args[:1], *(keyword.value for keyword in call.keywords if keyword.arg == "key")]
    return any(isinstance(key, ast.Constant) and key.value == text for key in given)
