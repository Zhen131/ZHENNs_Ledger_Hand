"""这个文件测「分层检查」自己：违规能不能都查出来，守规矩的代码会不会被冤枉。

大多数规则各造临时的小包：故意违规的必须被报告，守规矩的必须通过。
分层表、专属模块这些期望答案是手写的，不是从检查程序里的表抄来的。
例外是 `core` 和 `ports.py` 的标准库清单，直接用检查程序里那两张。
这样，有人只放松分层表、不改这里的测试，测试就会变红。
"""

from __future__ import annotations

import enum
import itertools
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests.guardrails.layering import CORE_STDLIB, PORTS_STDLIB, Reason, Violation, check_package

PACKAGE = "fakepkg"

# 包里每一层各放一个文件；「root」指包自己的 `__init__.py`。
AREA_FILE = {
    "root": "__init__.py",
    "core": "core/rules.py",
    "ports": "ports.py",
    "extraction": "extraction/extractor.py",
    "asking": "asking/question_text.py",
    "export": "export/writer.py",
    "llm": "llm/client.py",
    "storage": "storage/store.py",
    "ledger": "ledger/fake_ledger.py",
    "assistant": "assistant/tools.py",
    "settings": "settings.py",
    "flows": "flows/record.py",
    "wiring": "wiring.py",
    "ui": "ui/app.py",
}
AREAS = tuple(AREA_FILE)

# 手写的分层表：每一层还能引用哪些别的层。
# 每一层都永远可以引用它自己。
MAY_IMPORT = {
    "core": set(),
    "ports": {"core"},
    "extraction": {"core", "ports"},
    "asking": {"core", "ports"},
    "export": {"core", "ports"},
    "llm": {"core", "ports", "settings"},
    "storage": {"core", "ports", "settings"},
    "ledger": {"core", "ports"},
    "assistant": {"core", "ports", "extraction"},
    "settings": set(),
    "flows": {
        "root",
        "core",
        "ports",
        "extraction",
        "asking",
        "export",
        "llm",
        "storage",
        "ledger",
        "assistant",
        "settings",
    },
    "ui": {
        "root",
        "core",
        "ports",
        "extraction",
        "asking",
        "export",
        "llm",
        "storage",
        "ledger",
        "assistant",
        "settings",
        "flows",
        "wiring",
    },
    "wiring": {
        "root",
        "core",
        "ports",
        "extraction",
        "asking",
        "export",
        "llm",
        "storage",
        "ledger",
        "assistant",
        "settings",
        "flows",
    },
    "root": set(),
}

# 手写：每个专属模块，只有这些层可以导入。
RESERVED_FOR = {
    "streamlit": {"ui"},
    "httpx": {"llm"},
    "sqlite3": {"storage"},
    "tzlocal": {"wiring"},
}

# `core` 永远不许导入的几类模块，每类举几个。
NEVER_IN_CORE = {
    "files": ("os", "pathlib", "io", "shutil", "tempfile"),
    "network": ("socket", "ssl", "http", "urllib"),
    "database": ("sqlite3", "dbm", "shelve"),
    "processes": ("subprocess", "multiprocessing", "signal"),
    "randomness": ("random", "secrets", "uuid"),
    "clock": ("time",),
    "interface": ("tkinter", "curses"),
}

AREAS_WITH_ANY_STDLIB = (
    "root",
    "extraction",
    "export",
    "llm",
    "storage",
    "ledger",
    "assistant",
    "settings",
    "flows",
    "ui",
)


class Style(enum.Enum):
    """引用另一层的三种写法。"""

    ABSOLUTE = "import package.area.module"
    FROM_ABSOLUTE = "from package.area import module"
    RELATIVE = "from ..area import module"


def lines(*source_lines: str) -> str:
    """拼出临时文件的源码文字，每个参数占一行。"""
    return "\n".join(source_lines) + "\n"


def build_package(root: Path, files: Mapping[str, str]) -> Path:
    """在 `root` 下写出一个临时的包，返回它的文件夹。"""
    package_dir = root / PACKAGE
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    for relative, source in files.items():
        path = package_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return package_dir


def check(root: Path, files: Mapping[str, str]) -> list[Violation]:
    """对临时包跑一遍分层检查，返回违规清单。"""
    return check_package(build_package(root, files))


def reasons(root: Path, files: Mapping[str, str]) -> list[Reason]:
    """对临时包跑一遍分层检查，只返回每处违规的原因。"""
    return [violation.reason for violation in check(root, files)]


def import_line(importer: str, target: str, style: Style) -> str:
    """造一句写在 `importer` 文件里、引用到 `target` 那一层的引用语句。"""
    head, _, name = AREA_FILE[target].removesuffix(".py").rpartition("/")
    if target == "root":
        name = "__version__"
    if style is Style.ABSOLUTE:
        module = name if target != "root" else ""
        return "import " + ".".join(part for part in (PACKAGE, head, module) if part)
    if style is Style.FROM_ABSOLUTE:
        return f"from {'.'.join(part for part in (PACKAGE, head) if part)} import {name}"
    dots = "." if "/" not in AREA_FILE[importer] else ".."
    return f"from {dots}{head} import {name}"


# --- 分层表：每一层对每一层 ---


@pytest.mark.parametrize("style", list(Style))
@pytest.mark.parametrize(
    ("importer", "target"),
    [pair for pair in itertools.permutations(AREAS, 2) if pair[1] not in MAY_IMPORT[pair[0]]],
)
def test_import_the_table_forbids_is_reported(
    tmp_path: Path, importer: str, target: str, style: Style
) -> None:
    """每一层引用表里不许它引用的另一层，三种引用写法各试一遍。
    应当只报一条 `INTERNAL_IMPORT`（引用了不许用的层）。
    """
    files = {AREA_FILE[target]: "", AREA_FILE[importer]: import_line(importer, target, style)}

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


@pytest.mark.parametrize("style", list(Style))
@pytest.mark.parametrize(
    ("importer", "target"),
    [pair for pair in itertools.permutations(AREAS, 2) if pair[1] in MAY_IMPORT[pair[0]]],
)
def test_import_the_table_allows_passes(
    tmp_path: Path, importer: str, target: str, style: Style
) -> None:
    """每一层引用表里允许它引用的另一层，三种引用写法各试一遍。
    应当查不出任何问题。
    """
    files = {AREA_FILE[target]: "", AREA_FILE[importer]: import_line(importer, target, style)}

    assert check(tmp_path, files) == []


@pytest.mark.parametrize("style", list(Style))
@pytest.mark.parametrize("area", AREAS)
def test_an_area_may_import_itself(tmp_path: Path, area: str, style: Style) -> None:
    """每一层引用它自己，三种引用写法各试一遍，都不报问题。"""
    assert check(tmp_path, {AREA_FILE[area]: import_line(area, area, style)}) == []


def test_every_row_of_the_table_has_a_forbidden_case_except_the_outermost() -> None:
    """手写的表里，只有 `ui` 这一行没有不许它引用的层，其余每一行都有。
    表里列的层，也和 `AREAS` 里的层完全一样。
    """
    # 防上面两组测试漏项：一行里要是没有任何不许引用的层，就只试到了一面。
    # `ui` 是最外层，没有对它关着的层。
    rows_with_nothing_forbidden = [
        importer for importer in AREAS if not set(AREAS) - MAY_IMPORT[importer] - {importer}
    ]

    assert rows_with_nothing_forbidden == ["ui"]
    assert set(MAY_IMPORT) == set(AREAS)


# --- 只给一层用的专属模块 ---


@pytest.mark.parametrize(
    ("module", "area"),
    [
        (module, area)
        for module in RESERVED_FOR
        for area in AREAS
        if area not in RESERVED_FOR[module]
    ],
)
def test_reserved_module_outside_its_area_is_reported(
    tmp_path: Path, module: str, area: str
) -> None:
    """专属模块（`streamlit`、`httpx`、`sqlite3`、`tzlocal`）被不属于它的层导入，
    应当只报一条 `RESERVED_MODULE`。
    """
    assert reasons(tmp_path, {AREA_FILE[area]: f"import {module}"}) == [Reason.RESERVED_MODULE]


@pytest.mark.parametrize(
    ("module", "area"),
    [(module, area) for module, owners in RESERVED_FOR.items() for area in sorted(owners)],
)
@pytest.mark.parametrize("spelling", ["import {0}", "import {0} as alias", "from {0} import thing"])
def test_reserved_module_inside_its_area_passes(
    tmp_path: Path, module: str, area: str, spelling: str
) -> None:
    """专属模块被它属于的那一层导入，不报问题；
    `import 模块`、`import 模块 as 别名`、`from 模块 import 名字` 三种写法各试一遍。
    """
    assert check(tmp_path, {AREA_FILE[area]: spelling.format(module)}) == []


@pytest.mark.parametrize("spelling", ["from {0} import thing", "import {0}.sub as alias"])
@pytest.mark.parametrize("module", list(RESERVED_FOR))
def test_reserved_module_is_reported_in_any_spelling(
    tmp_path: Path, module: str, spelling: str
) -> None:
    """在 `flows/` 里，用 `from 模块 import 名字`，或 `import 模块.子模块 as 别名`
    导入专属模块，也应当只报一条 `RESERVED_MODULE`。
    """
    assert reasons(tmp_path, {"flows/record.py": spelling.format(module)}) == [
        Reason.RESERVED_MODULE
    ]


# --- 第三方库，和仓库里包外面的代码 ---


@pytest.mark.parametrize("area", AREAS)
@pytest.mark.parametrize("module", ["requests", "pydantic", "langchain"])
def test_ungranted_third_party_module_is_reported(tmp_path: Path, area: str, module: str) -> None:
    """每一层导入没被授权的第三方库（`requests`、`pydantic`、`langchain`），
    应当只报一条 `THIRD_PARTY_IMPORT`。
    """
    assert reasons(tmp_path, {AREA_FILE[area]: f"import {module}"}) == [Reason.THIRD_PARTY_IMPORT]


@pytest.mark.parametrize("area", AREAS)
@pytest.mark.parametrize(
    "line",
    [
        "import tests.fakes",
        "from scripts import check",
        "import evals",
        "from evals.run import score",
    ],
)
def test_package_importing_repository_side_code_is_reported(
    tmp_path: Path, area: str, line: str
) -> None:
    """包里每一层引用包外面的仓库代码（`tests`、`scripts`、`evals` 里的），
    应当只报一条 `REPO_SIDE_IMPORT`。
    """
    assert reasons(tmp_path, {AREA_FILE[area]: line}) == [Reason.REPO_SIDE_IMPORT]


# --- 标准库 ---


@pytest.mark.parametrize("module", sorted(CORE_STDLIB))
def test_core_may_import_its_allow_list(tmp_path: Path, module: str) -> None:
    """`core` 导入它标准库清单里的每一个模块（共 18 个），都不报问题。"""
    assert check(tmp_path, {"core/rules.py": f"import {module}"}) == []


@pytest.mark.parametrize(
    "line",
    [
        "from decimal import Decimal",
        "from datetime import datetime, timedelta, timezone",
        "from collections.abc import Sequence",
        "from zoneinfo import ZoneInfo",
        "import dataclasses, enum, re",
    ],
)
def test_core_may_import_pure_modules_in_any_spelling(tmp_path: Path, line: str) -> None:
    """`core` 用 `from … import …`、带点号的子模块、一行导入多个模块这几种写法，
    导入清单里的模块，都不报问题。
    """
    assert check(tmp_path, {"core/rules.py": line}) == []


@pytest.mark.parametrize(
    "module", [module for modules in NEVER_IN_CORE.values() for module in modules]
)
@pytest.mark.parametrize("spelling", ["import {0}", "from {0} import thing"])
def test_core_importing_outside_world_module_is_reported(
    tmp_path: Path, module: str, spelling: str
) -> None:
    """`core` 导入会碰外面世界的模块，文件、网络、数据库等 7 类各举几个。
    每个只报一条，原因是 `STDLIB_IMPORT` 或 `RESERVED_MODULE` 其中之一。
    """
    found = reasons(tmp_path, {"core/rules.py": spelling.format(module)})

    assert len(found) == 1
    assert found[0] in {Reason.STDLIB_IMPORT, Reason.RESERVED_MODULE}


@pytest.mark.parametrize("module", ["json", "logging", "sys", "importlib", "typing_extensions"])
def test_core_importing_anything_off_its_allow_list_is_reported(
    tmp_path: Path, module: str
) -> None:
    """`core` 导入不在清单里的 `json`、`logging`、`sys`、`importlib`，
    或第三方的 `typing_extensions`，每个只报一条。
    """
    assert len(check(tmp_path, {"core/rules.py": f"import {module}"})) == 1


def test_core_allow_list_never_contains_outside_world_modules() -> None:
    """`core` 的标准库清单，和上面列的「会碰外面世界的模块」没有重叠。"""
    never = {module for modules in NEVER_IN_CORE.values() for module in modules}

    assert never.isdisjoint(CORE_STDLIB)


@pytest.mark.parametrize("module", sorted(PORTS_STDLIB))
def test_ports_may_import_annotation_modules(tmp_path: Path, module: str) -> None:
    """`ports.py` 导入它标准库清单里的每一个模块（共 6 个），都不报问题。"""
    assert check(tmp_path, {"ports.py": f"import {module}"}) == []


@pytest.mark.parametrize(
    "line", ["from typing import Protocol", "from collections.abc import Iterator"]
)
def test_ports_may_import_annotation_names(tmp_path: Path, line: str) -> None:
    """`ports.py` 写 `from typing import Protocol` 和
    `from collections.abc import Iterator`，都不报问题。
    """
    assert check(tmp_path, {"ports.py": line}) == []


@pytest.mark.parametrize(
    "line",
    [
        "import dataclasses",
        "import enum",
        "from dataclasses import dataclass",
        "from enum import Enum",
    ],
)
def test_ports_may_declare_data_classes_and_enumerations(tmp_path: Path, line: str) -> None:
    """`ports.py` 导入 `dataclasses`、`enum` 两个模块，
    或从它们导入 `dataclass`、`Enum`，各试一遍，都不报问题。
    """
    # 手写：`ports.py` 只声明形状，而形状可以是数据类，也可以是枚举。
    assert check(tmp_path, {"ports.py": line}) == []


@pytest.mark.parametrize("module", ["json", "os", "logging", "pathlib", "time"])
def test_ports_importing_other_stdlib_is_reported(tmp_path: Path, module: str) -> None:
    """`ports.py` 导入清单外的 `json`、`os`、`logging`、`pathlib`、`time`，
    每个应当只报一条 `STDLIB_IMPORT`。
    """
    assert reasons(tmp_path, {"ports.py": f"import {module}"}) == [Reason.STDLIB_IMPORT]


@pytest.mark.parametrize("area", AREAS_WITH_ANY_STDLIB)
@pytest.mark.parametrize(
    "module", ["json", "os", "pathlib", "tomllib", "time", "importlib.resources"]
)
def test_other_areas_may_import_the_standard_library(
    tmp_path: Path, area: str, module: str
) -> None:
    """包根的 `__init__.py`，和 `extraction`、`export`、`llm`、`storage`、`ledger`、
    `assistant`、`settings`、`flows`、`ui` 这几层，导入 6 个标准库模块，都不报问题。
    """
    assert check(tmp_path, {AREA_FILE[area]: f"import {module}"}) == []


# --- core：时钟和本机时区 ---

CLOCK_READS = [
    lines("from datetime import datetime", "stamp = datetime.now()"),
    lines("from datetime import datetime", "stamp = datetime.utcnow()"),
    lines("from datetime import datetime", "stamp = datetime.today()"),
    lines("from datetime import date", "day = date.today()"),
    lines("import datetime", "stamp = datetime.datetime.now(datetime.timezone.utc)"),
    lines("import datetime as dt", "day = dt.date.today()"),
    lines("from datetime import datetime as moment", "stamp = moment.now()"),
    lines("from datetime import datetime", "read_clock = datetime.now"),
    lines("def stamp(clock):", "    return clock.now()"),
]

LOCAL_ZONE_READS = [
    lines("def local(moment):", "    return moment.astimezone()"),
    lines("def local(moment):", "    return moment.astimezone(None)"),
    lines("def local(moment):", "    return moment.astimezone(tz=None)"),
    lines(
        "from datetime import datetime",
        "def local(seconds):",
        "    return datetime.fromtimestamp(seconds)",
    ),
    lines(
        "from datetime import date",
        "def local(seconds):",
        "    return date.fromtimestamp(seconds)",
    ),
    lines(
        "from datetime import datetime",
        "def local(seconds):",
        "    return datetime.fromtimestamp(seconds, tz=None)",
    ),
    lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo("localtime")'),
    lines("import zoneinfo", 'zone = zoneinfo.ZoneInfo("localtime")'),
]

PURE_TIME_CODE = [
    lines(
        "from datetime import datetime, timezone",
        "fixed = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)",
    ),
    lines("def shift(moment, zone):", "    return moment.astimezone(zone)"),
    lines("def shift(moment, zone):", "    return moment.astimezone(tz=zone)"),
    lines(
        "from datetime import datetime",
        "def at(seconds, zone):",
        "    return datetime.fromtimestamp(seconds, zone)",
    ),
    lines(
        "from datetime import datetime",
        "def at(seconds, zone):",
        "    return datetime.fromtimestamp(seconds, tz=zone)",
    ),
    lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo("Europe/Budapest")'),
    lines(
        "from datetime import datetime",
        "def parse(text):",
        "    return datetime.fromisoformat(text)",
    ),
    lines("def day_of(now):", "    return now.date()"),
    lines("def day_of(context):", "    return context.now.date()"),
    lines(
        "from datetime import timedelta",
        "def yesterday(today):",
        "    return today - timedelta(days=1)",
    ),
]


@pytest.mark.parametrize("source", CLOCK_READS)
def test_core_reading_the_clock_is_reported(tmp_path: Path, source: str) -> None:
    """`core` 里读时钟的 9 种写法（`datetime.now()`、`date.today()`、
    对任意对象调 `.now()`、只拿着 `datetime.now` 不调用等），各报一条 `CLOCK_READ`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.CLOCK_READ]


def test_core_reading_the_clock_through_the_time_module_is_reported(tmp_path: Path) -> None:
    """`core` 导入 `time` 模块，只报一条 `STDLIB_IMPORT`；
    后面的 `time.time()`、`time.localtime()` 不再另报。
    """
    # `time` 不在 `core` 的标准库清单里，所以被报的是导入这一句。
    # 没有这一句，下面的调用也就跑不起来。
    source = lines("import time", "stamp = time.time()", "local = time.localtime()")

    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.STDLIB_IMPORT]


@pytest.mark.parametrize("line", ["from time import time", "from time import localtime, tzname"])
def test_core_importing_names_from_the_time_module_is_reported(tmp_path: Path, line: str) -> None:
    """`core` 写 `from time import time`，或 `from time import localtime, tzname`，
    各只报一条 `STDLIB_IMPORT`。
    """
    assert reasons(tmp_path, {"core/rules.py": line}) == [Reason.STDLIB_IMPORT]


@pytest.mark.parametrize("source", LOCAL_ZONE_READS)
def test_core_reading_the_local_zone_is_reported(tmp_path: Path, source: str) -> None:
    """`core` 里碰本机时区的 8 种写法（`astimezone()` 不带时区、`fromtimestamp` 不带时区、
    把时区名写成 "localtime"），各报一条 `LOCAL_ZONE_READ`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.LOCAL_ZONE_READ]


@pytest.mark.parametrize("source", PURE_TIME_CODE)
def test_core_handling_time_passed_in_from_outside_passes(tmp_path: Path, source: str) -> None:
    """`core` 处理外面递进来的时刻和时区，10 种写法都不报问题。
    例如 `astimezone(zone)`、带时区的 `fromtimestamp`、`ZoneInfo("Europe/Budapest")`。
    """
    assert check(tmp_path, {"core/rules.py": source}) == []


@pytest.mark.parametrize("source", CLOCK_READS + LOCAL_ZONE_READS)
def test_clock_and_zone_rules_apply_to_core_only(tmp_path: Path, source: str) -> None:
    """同样的 17 种读时钟、碰本机时区的写法，放进 `ui/app.py`，不报问题。"""
    assert check(tmp_path, {"ui/app.py": source}) == []


# 碰到本机时区的更多办法：用关键字，或给不带缓存的构造函数，传时区名；
# 从文件加载时区（本机的时区文件就是这样读的）；
# 对一个时刻调 `timestamp()`（没带时区的时间，会被当成在本机时区里）。
MORE_LOCAL_ZONE_READS = [
    pytest.param(
        lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo(key="localtime")'),
        id="name-by-keyword",
    ),
    pytest.param(
        lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo.no_cache("localtime")'),
        id="uncached",
    ),
    pytest.param(
        lines("import zoneinfo", 'zone = zoneinfo.ZoneInfo.no_cache(key="localtime")'),
        id="uncached-name-by-keyword",
    ),
    pytest.param(
        lines(
            "from zoneinfo import ZoneInfo",
            "def load(handle):",
            "    return ZoneInfo.from_file(handle)",
        ),
        id="from-a-file",
    ),
    pytest.param(
        lines("def seconds(moment):", "    return moment.timestamp()"),
        id="timestamp",
    ),
]

MORE_PURE_ZONE_CODE = [
    pytest.param(
        lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo(key="Europe/Budapest")'),
        id="named-zone-by-keyword",
    ),
    pytest.param(
        lines("from zoneinfo import ZoneInfo", 'zone = ZoneInfo.no_cache("Asia/Shanghai")'),
        id="named-zone-uncached",
    ),
]


@pytest.mark.parametrize("source", MORE_LOCAL_ZONE_READS)
def test_core_reaching_the_local_zone_another_way_is_reported(tmp_path: Path, source: str) -> None:
    """`core` 用另外 5 种办法碰本机时区，各报一条 `LOCAL_ZONE_READ`。
    例如用关键字给 `"localtime"`、`ZoneInfo.from_file`、对时刻调 `timestamp()`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.LOCAL_ZONE_READ]


@pytest.mark.parametrize("source", MORE_PURE_ZONE_CODE)
def test_core_naming_a_zone_another_way_passes(tmp_path: Path, source: str) -> None:
    """`core` 用关键字 `key=`，或不带缓存的 `no_cache`，给出具体的时区名
    （`Europe/Budapest`、`Asia/Shanghai`），不报问题。
    """
    assert check(tmp_path, {"core/rules.py": source}) == []


@pytest.mark.parametrize("source", MORE_LOCAL_ZONE_READS)
def test_more_zone_rules_apply_to_core_only(tmp_path: Path, source: str) -> None:
    """上面那 5 种碰本机时区的写法，放进 `ui/app.py`，不报问题。"""
    assert check(tmp_path, {"ui/app.py": source}) == []


# --- core：会碰到程序外面的内置函数 ---

OUTSIDE_WORLD_CALLS = [
    'text = open("coins.txt").read()',
    'answer = input("amount? ")',
    'print("bought")',
    "breakpoint()",
    'value = eval("1 + 1")',
    'exec("x = 1")',
    'code = compile("1", "<s>", "eval")',
]


@pytest.mark.parametrize("source", OUTSIDE_WORLD_CALLS)
def test_core_calling_outside_world_builtin_is_reported(tmp_path: Path, source: str) -> None:
    """`core` 里调 `open`、`input`、`print`、`breakpoint`、`eval`、`exec`、`compile`，
    各报一条 `OUTSIDE_WORLD_BUILTIN`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.OUTSIDE_WORLD_BUILTIN]


@pytest.mark.parametrize("source", OUTSIDE_WORLD_CALLS)
def test_outside_world_builtins_are_fine_outside_core(tmp_path: Path, source: str) -> None:
    """同样这 7 个内置函数的调用，放进 `flows/record.py`，不报问题。"""
    assert check(tmp_path, {"flows/record.py": source}) == []


def test_core_using_pure_builtins_passes(tmp_path: Path) -> None:
    """`core` 里只用 `sum`、`sorted` 这类纯计算的内置函数，不报问题。"""
    source = lines("def total(amounts):", "    return sum(sorted(amounts), start=0)")

    assert check(tmp_path, {"core/rules.py": source}) == []


# --- core：浮点数 ---

FLOAT_USES = [
    "rate = 0.1",
    "fee = 1e-3",
    "big = 1E5",
    "half = .5",
    "two = 2.",
    "debt = -0.5",
    "turn = 1j",
    lines("def scale(amount):", "    return amount * 1.5"),
    lines("def scale(amount, rate=0.0):", "    return amount"),
    "value = float(text)",
    'value = float("0.1")',
    "value = complex(text)",
    "value = number.__float__()",
    lines("from decimal import Decimal", "value = Decimal.from_float(number)"),
    lines("from fractions import Fraction", "value = Fraction.from_float(number)"),
    'value = float.fromhex("0x1p-3")',
]

EXACT_NUMBER_CODE = [
    lines("from decimal import Decimal", 'rate = Decimal("0.1")'),
    lines("from fractions import Fraction", "third = Fraction(1, 3)"),
    "count = 10",
    "big = 10**18",
    "half = 5 // 2",
    'text = "0.1"',
    'note = "1e5 is not accepted"',
    'raw = bytes.fromhex("ff")',
    lines("def total(amounts):", "    return sum(amounts)"),
]


@pytest.mark.parametrize("source", FLOAT_USES)
def test_core_using_a_floating_point_number_is_reported(tmp_path: Path, source: str) -> None:
    """`core` 里出现浮点数的 16 种写法，各报一条 `FLOAT_USE`。
    例如小数常量 `0.1`、`1e-3`、`1j`，和 `float()`、`complex()`、`from_float`、`float.fromhex`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.FLOAT_USE]


def test_every_floating_point_use_on_a_line_is_reported(tmp_path: Path) -> None:
    """一行 `rate = float(0.5) + 0.25` 里有 3 处浮点数用法（`float()`、`0.5`、`0.25`），
    应当报 3 条，都在第 2 行。
    """
    found = check(tmp_path, {"core/rules.py": lines("count = 1", "rate = float(0.5) + 0.25")})

    assert [(violation.line, violation.reason) for violation in found] == [
        (2, Reason.FLOAT_USE),
        (2, Reason.FLOAT_USE),
        (2, Reason.FLOAT_USE),
    ]


@pytest.mark.parametrize("source", EXACT_NUMBER_CODE)
def test_core_calculating_with_exact_numbers_passes(tmp_path: Path, source: str) -> None:
    """`core` 用精确的数算账，9 种写法都不报问题。例如 `Decimal("0.1")`、
    `Fraction(1, 3)`、整数、整除、写在字符串里的小数、`bytes.fromhex`。
    """
    assert check(tmp_path, {"core/rules.py": source}) == []


@pytest.mark.parametrize("source", FLOAT_USES)
def test_floating_point_rule_applies_to_core_only(tmp_path: Path, source: str) -> None:
    """同样的 16 种浮点数写法，放进 `flows/record.py`，不报问题。"""
    assert check(tmp_path, {"flows/record.py": source}) == []


# --- 藏起来、让人看不出的导入 ---


@pytest.mark.parametrize("area", AREAS)
@pytest.mark.parametrize(
    "source",
    [
        'client = __import__("httpx")',
        lines("import importlib", 'client = importlib.import_module("httpx")'),
        lines("from importlib import import_module", 'client = import_module("httpx")'),
    ],
)
def test_import_by_name_at_run_time_is_reported(tmp_path: Path, area: str, source: str) -> None:
    """每一层用 `__import__`，或 `importlib.import_module`，按名字在运行时导入模块，
    至少要报一条 `DYNAMIC_IMPORT`。
    """
    assert Reason.DYNAMIC_IMPORT in reasons(tmp_path, {AREA_FILE[area]: source})


def test_reading_packaged_files_is_not_a_hidden_import(tmp_path: Path) -> None:
    """在 `extraction/` 里，用 `importlib.resources` 读包里的数据文件，
    不算偷偷导入，不报问题。
    """
    source = lines(
        "from importlib import resources",
        'text = resources.files("fakepkg").joinpath("p.txt").read_text()',
    )

    assert check(tmp_path, {"extraction/extractor.py": source}) == []


# --- 分层表里没有的层 ---


@pytest.mark.parametrize("relative", ["voice/recorder.py", "assembly.py", "__main__.py"])
def test_code_outside_the_table_is_reported(tmp_path: Path, relative: str) -> None:
    """分层表里没有的文件夹或文件（`voice/`、`assembly.py`、`__main__.py`），
    各报一条 `UNKNOWN_AREA`。
    """
    assert reasons(tmp_path, {relative: ""}) == [Reason.UNKNOWN_AREA]


@pytest.mark.parametrize(
    "line", ["import fakepkg.voice", "from fakepkg import voice", "from ..voice import mic"]
)
def test_importing_an_area_outside_the_table_is_reported(tmp_path: Path, line: str) -> None:
    """`ui` 引用分层表里没有的 `voice`，三种写法都报两条：
    先是 `ui` 里这句引用 `INTERNAL_IMPORT`，再是 `voice` 自己的文件 `UNKNOWN_AREA`。
    """
    files = {"voice/__init__.py": "", "ui/app.py": line}

    # 一条报 `ui` 里的这句引用，一条报表外那一层自己的文件。
    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT, Reason.UNKNOWN_AREA]


@pytest.mark.parametrize(
    ("relative", "line"),
    [
        ("ports.py", "from .. import other"),
        ("ports.py", "from ..other import thing"),
        ("llm/client.py", "from ... import other"),
        ("llm/client.py", "from ...other import thing"),
    ],
)
def test_relative_import_climbing_out_of_the_package_is_reported(
    tmp_path: Path, relative: str, line: str
) -> None:
    """相对引用爬到了包的外面（`ports.py` 里用 `..`，`llm/client.py` 里用 `...`），
    各报一条 `INTERNAL_IMPORT`。
    """
    assert reasons(tmp_path, {relative: line}) == [Reason.INTERNAL_IMPORT]


# --- 不在文件开头的导入 ---


@pytest.mark.parametrize(
    "source",
    [
        lines("def load():", "    import socket", "    return socket"),
        lines("from typing import TYPE_CHECKING", "if TYPE_CHECKING:", "    import socket"),
        lines("try:", "    import socket", "except ImportError:", "    socket = None"),
        lines("class Reader:", "    def load(self):", "        from socket import socket"),
    ],
)
def test_import_tucked_inside_a_block_is_still_reported(tmp_path: Path, source: str) -> None:
    """`core` 里，藏在函数里、`if TYPE_CHECKING` 里、`try` 里、类的方法里的导入，
    一样要报，各只报一条 `STDLIB_IMPORT`。
    """
    assert reasons(tmp_path, {"core/rules.py": source}) == [Reason.STDLIB_IMPORT]


def test_forbidden_internal_import_inside_a_function_is_reported(tmp_path: Path) -> None:
    """`flows/record.py` 在函数里引用 `ui`，也要报一条 `INTERNAL_IMPORT`。"""
    files = {
        "ui/app.py": "",
        "flows/record.py": lines("def show():", "    from ..ui import app", "    return app"),
    }

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


# --- 给检查程序的东西 ---


def test_parts_that_do_not_exist_are_not_demanded(tmp_path: Path) -> None:
    """包里只有 `core/` 一层时，别的层不存在，不报问题。"""
    assert check(tmp_path, {"core/__init__.py": '"""Pure rules."""'}) == []


@pytest.mark.parametrize("directory", ["scripts", "evals", "tests"])
def test_code_outside_the_package_is_free_to_import_it(tmp_path: Path, directory: str) -> None:
    """包外面的 `scripts`、`evals`、`tests` 里的文件，引用包和包里的各层，
    不被检查，不报问题。
    """
    package_dir = build_package(tmp_path, {"core/rules.py": "", "ui/app.py": ""})
    outside = tmp_path / directory
    outside.mkdir()
    (outside / "tool.py").write_text(
        lines("import tzlocal", "import fakepkg.core.rules", "from fakepkg.ui import app"),
        encoding="utf-8",
    )

    assert check_package(package_dir) == []


def test_package_using_every_allowed_edge_passes(tmp_path: Path) -> None:
    """一个只用允许的引用的包，不报问题。`core` 里有 3 个文件，
    `ports`、`settings`、`extraction`、`export`、`llm`、`storage`、`flows`、`ui` 各一个。
    """
    plug_imports = ("from .. import ports, settings", "from ..core import trade")
    files = {
        "core/__init__.py": "",
        "core/trade.py": lines("from decimal import Decimal", "from .coins import KNOWN"),
        "core/coins.py": lines("import enum", "KNOWN = ()"),
        "ports.py": lines("from typing import Protocol", "from .core.trade import Decimal"),
        "settings.py": lines("import os", "import tomllib"),
        "extraction/extractor.py": lines(
            "import json", "from ..core import trade", "from .. import ports"
        ),
        "export/writer.py": lines(
            "import json", "from fakepkg.core import trade", "from fakepkg import ports"
        ),
        "llm/client.py": lines("import httpx", *plug_imports),
        "storage/store.py": lines("import sqlite3", *plug_imports),
        "flows/record.py": lines(
            "from ..extraction import extractor",
            "from ..export import writer",
            "from ..llm import client",
            "from ..storage import store",
            "from .. import ports, settings, __version__",
        ),
        "ui/app.py": lines(
            "import streamlit as st", "from ..flows import record", "from ..core import trade"
        ),
    }

    assert check(tmp_path, files) == []


def test_file_that_cannot_be_parsed_is_reported(tmp_path: Path) -> None:
    """有一个文件语法有错、读不懂（`def broken(:`），报一条 `UNPARSEABLE_FILE`。"""
    assert reasons(tmp_path, {"core/rules.py": "def broken(:\n"}) == [Reason.UNPARSEABLE_FILE]


def test_directory_that_is_not_a_package_is_refused(tmp_path: Path) -> None:
    """给的文件夹里没有 `__init__.py`，不是包，应当抛出 `ValueError`。"""
    with pytest.raises(ValueError, match="not a package directory"):
        check_package(tmp_path)


def test_violation_names_the_file_the_line_and_the_rule(tmp_path: Path) -> None:
    """`core/rules.py` 第 4 行写了 `import socket`，报出的路径、行号和说明
    要对得上，说明里还要带 `socket`。
    """
    source = lines('"""Rules."""', "", "import enum", "import socket")

    (violation,) = check(tmp_path, {"core/rules.py": source})

    assert violation.path == Path(PACKAGE, "core", "rules.py")
    assert violation.line == 4
    assert str(violation).startswith(f"{PACKAGE}/core/rules.py:4: ")
    assert "socket" in str(violation)


def test_violations_come_back_in_file_and_line_order(tmp_path: Path) -> None:
    """几处违规按文件、再按行号排好：`core/rules.py` 的第 2、3 行，
    排在 `ui/app.py` 的第 1 行前面。
    """
    files = {
        "ui/app.py": "import httpx",
        "core/rules.py": lines("import enum", "import os", "import socket"),
    }

    found = [(violation.path.as_posix(), violation.line) for violation in check(tmp_path, files)]

    assert found == [
        (f"{PACKAGE}/core/rules.py", 2),
        (f"{PACKAGE}/core/rules.py", 3),
        (f"{PACKAGE}/ui/app.py", 1),
    ]


# --- 环境变量 ---

# 手写：唯一可以碰环境变量的一层。
READS_THE_ENVIRONMENT = {"settings"}

ENVIRONMENT_READS = [
    lines("import os", 'value = os.environ["NAME"]'),
    lines("import os", 'value = os.environ.get("NAME")'),
    lines("import os", 'value = os.getenv("NAME")'),
    lines("import os", 'value = os.environb[b"NAME"]'),
    lines("import os", 'value = os.getenvb(b"NAME")'),
    lines("import os", 'os.putenv("NAME", "x")'),
    lines("import os", 'os.unsetenv("NAME")'),
    lines("import os as system", "everything = dict(system.environ)"),
    "from os import environ",
    "from os import getenv as read",
    "from os import path, environ",
    "from os import *",
    lines("import posix", "everything = posix.environ"),
    lines("import os", 'everything = getattr(os, "environ")'),
    lines("def setting():", "    import os", '    return os.environ.get("NAME")'),
]

NOT_ENVIRONMENT_READS = [
    "from os import path",
    lines("import os", "here = os.sep"),
    lines("from collections.abc import Mapping", "def load(environ: Mapping[str, str]): ..."),
    'note = "os.environ is read in one place"',
]


@pytest.mark.parametrize("source", ENVIRONMENT_READS)
@pytest.mark.parametrize("area", sorted(set(AREAS) - READS_THE_ENVIRONMENT))
def test_reading_the_environment_outside_settings_is_reported(
    tmp_path: Path, area: str, source: str
) -> None:
    """除 `settings` 外的每一层，用 15 种写法读环境变量，
    至少要报一条 `ENVIRONMENT_READ`。例如 `os.environ`、`os.getenv`、`from os import *`。
    """
    assert Reason.ENVIRONMENT_READ in reasons(tmp_path, {AREA_FILE[area]: source})


@pytest.mark.parametrize("source", ENVIRONMENT_READS)
@pytest.mark.parametrize("area", sorted(READS_THE_ENVIRONMENT))
def test_settings_may_read_the_environment(tmp_path: Path, area: str, source: str) -> None:
    """`settings` 用同样的 15 种写法读环境变量，不报问题。"""
    assert check(tmp_path, {AREA_FILE[area]: source}) == []


@pytest.mark.parametrize("source", NOT_ENVIRONMENT_READS)
@pytest.mark.parametrize("area", ["llm", "extraction", "flows", "ui"])
def test_other_uses_of_os_are_not_environment_reads(tmp_path: Path, area: str, source: str) -> None:
    """`llm`、`extraction`、`flows`、`ui` 里，别的用 `os` 的写法，不报 `ENVIRONMENT_READ`。
    例如 `from os import path`、`os.sep`、叫 `environ` 的参数、字符串里提到 `os.environ`。
    """
    assert Reason.ENVIRONMENT_READ not in reasons(tmp_path, {AREA_FILE[area]: source})


def test_an_environment_read_names_the_line(tmp_path: Path) -> None:
    """`llm/client.py` 第 3 行读了 `os.getenv("NAME")`，
    应当只报一条 `ENVIRONMENT_READ`，行号是 3。
    """
    source = lines("import os", "", 'value = os.getenv("NAME")')

    (violation,) = check(tmp_path, {"llm/client.py": source})

    assert violation.reason is Reason.ENVIRONMENT_READ
    assert violation.line == 3


# --- extraction：时刻和时区由外面递进来，自己不读 ---

# 手写：既不读时钟、也不读本机时区的几层。
# `core` 在上面查过，`extraction` 在这里查。
CLOCK_FREE = {"core", "extraction", "asking", "flows", "ledger", "assistant"}
EXTRACTION_FILE = AREA_FILE["extraction"]

TIME_MODULE_CLOCK_READS = [
    lines("import time", "stamp = time.time()"),
    lines("import time", "started = time.monotonic()"),
    lines("import time", "started = time.perf_counter_ns()"),
    lines("import time as clock", "stamp = clock.time()"),
    lines("import time", "read = time.time"),
    "from time import time",
    "from time import perf_counter as tick",
    "from time import *",
    lines("import time", "parts = time.gmtime()"),
]

TIME_MODULE_ZONE_READS = [
    lines("import time", "parts = time.localtime()"),
    lines("import time", "names = time.tzname"),
    lines("import time", "offset = time.timezone"),
    lines("import time", "text = time.strftime('%H')"),
    lines("import time", "text = time.ctime()"),
    "from time import localtime",
    "from time import altzone, daylight",
]

TIME_MODULE_HARMLESS = [
    "import time",
    lines("import time", "time.sleep(0)"),
    "from time import sleep",
    lines("import time", "kind = time.struct_time"),
]


@pytest.mark.parametrize("source", CLOCK_READS)
def test_extraction_reading_the_clock_is_reported(tmp_path: Path, source: str) -> None:
    """`extraction` 里读时钟的 9 种写法，各报一条 `CLOCK_READ`。"""
    assert reasons(tmp_path, {EXTRACTION_FILE: source}) == [Reason.CLOCK_READ]


@pytest.mark.parametrize("source", LOCAL_ZONE_READS + MORE_LOCAL_ZONE_READS)
def test_extraction_reading_the_local_zone_is_reported(tmp_path: Path, source: str) -> None:
    """`extraction` 里碰本机时区的 13 种写法（前面 `core` 用的 8 种加 5 种），
    各报一条 `LOCAL_ZONE_READ`。
    """
    assert reasons(tmp_path, {EXTRACTION_FILE: source}) == [Reason.LOCAL_ZONE_READ]


@pytest.mark.parametrize("source", TIME_MODULE_CLOCK_READS)
def test_extraction_reading_the_clock_through_the_time_module_is_reported(
    tmp_path: Path, source: str
) -> None:
    """`extraction` 通过 `time` 模块读时钟的 9 种写法，
    例如 `time.time()`、`from time import *`，各报一条 `CLOCK_READ`。
    """
    assert reasons(tmp_path, {EXTRACTION_FILE: source}) == [Reason.CLOCK_READ]


@pytest.mark.parametrize("source", TIME_MODULE_ZONE_READS)
def test_extraction_reading_the_local_zone_through_the_time_module_is_reported(
    tmp_path: Path, source: str
) -> None:
    """`extraction` 通过 `time` 模块碰本机时区的 7 种写法，
    例如 `time.localtime()`、`time.tzname`，报出的每一条都是 `LOCAL_ZONE_READ`。
    """
    found = reasons(tmp_path, {EXTRACTION_FILE: source})

    assert found and set(found) == {Reason.LOCAL_ZONE_READ}


@pytest.mark.parametrize("source", TIME_MODULE_HARMLESS + PURE_TIME_CODE + MORE_PURE_ZONE_CODE)
def test_extraction_handling_time_passed_in_passes(tmp_path: Path, source: str) -> None:
    """`extraction` 处理外面递进来的时刻和时区，不报问题。
    也包括只导入 `time` 模块、只调 `time.sleep` 这类不读时钟的用法。
    """
    assert check(tmp_path, {EXTRACTION_FILE: source}) == []


@pytest.mark.parametrize("source", ENVIRONMENT_READS)
def test_extraction_reading_the_environment_is_reported(tmp_path: Path, source: str) -> None:
    """`extraction` 用 15 种写法读环境变量，至少要报一条 `ENVIRONMENT_READ`。"""
    assert Reason.ENVIRONMENT_READ in reasons(tmp_path, {EXTRACTION_FILE: source})


@pytest.mark.parametrize("module", ["httpx", "tzlocal", "sqlite3", "streamlit"])
@pytest.mark.parametrize("spelling", ["import {0}", "from {0} import thing", "import {0} as alias"])
def test_extraction_importing_a_reserved_module_is_reported(
    tmp_path: Path, module: str, spelling: str
) -> None:
    """`extraction` 导入 4 个专属模块（`httpx`、`tzlocal`、`sqlite3`、`streamlit`），
    三种写法各试一遍，应当只报一条 `RESERVED_MODULE`。
    """
    assert reasons(tmp_path, {EXTRACTION_FILE: spelling.format(module)}) == [Reason.RESERVED_MODULE]


@pytest.mark.parametrize("target", ["llm", "settings", "storage", "export", "flows", "ui"])
def test_extraction_importing_the_plugs_or_the_settings_is_reported(
    tmp_path: Path, target: str
) -> None:
    """`extraction` 引用 `llm`、`settings`、`storage`、`export`、`flows`、`ui`，
    各报一条 `INTERNAL_IMPORT`。
    """
    line = import_line("extraction", target, Style.FROM_ABSOLUTE)

    assert reasons(tmp_path, {EXTRACTION_FILE: line}) == [Reason.INTERNAL_IMPORT]


@pytest.mark.parametrize("area", sorted(set(AREAS) - CLOCK_FREE))
@pytest.mark.parametrize("source", TIME_MODULE_CLOCK_READS + TIME_MODULE_ZONE_READS)
def test_the_time_module_rules_apply_to_extraction_only(
    tmp_path: Path, area: str, source: str
) -> None:
    """「不读时钟」名单之外的 8 层（包根、`ports`、`export`、`llm`、`storage`、`settings`、
    `wiring`、`ui`），通过 `time` 模块读时钟和时区的 16 种写法，不报这两类问题。
    """
    found = reasons(tmp_path, {AREA_FILE[area]: source})

    assert Reason.CLOCK_READ not in found and Reason.LOCAL_ZONE_READ not in found


@pytest.mark.parametrize("area", sorted(set(AREAS) - CLOCK_FREE))
@pytest.mark.parametrize("source", CLOCK_READS + LOCAL_ZONE_READS)
def test_the_clock_and_zone_rules_spare_every_area_but_the_clock_free_ones(
    tmp_path: Path, area: str, source: str
) -> None:
    """「不读时钟」名单之外的那 8 层，写读时钟和碰本机时区的 17 种写法，
    不报 `CLOCK_READ`，也不报 `LOCAL_ZONE_READ`。
    """
    found = reasons(tmp_path, {AREA_FILE[area]: source})

    assert Reason.CLOCK_READ not in found and Reason.LOCAL_ZONE_READ not in found
