"""这个文件测分层检查对 `wiring.py`（按设置把程序的各个零件接在一起的模块）的规矩。

`wiring.py` 读时钟和本机时区，所以不受「不读时钟」的限制，也是唯一可以导入 `tzlocal` 的地方。
它不能引用 `ui/`；反过来只有 `ui/` 可以引用它，`flows/` 拿到的是它造好的零件，从不引用它。
违规的临时小包必须被报告，守规矩的必须通过；期望答案手写。
读环境变量、导入别层专属的模块或第三方库，只测了违规的一面。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.guardrails.layering import Reason
from tests.guardrails.test_layering import (
    AREA_FILE,
    CLOCK_READS,
    ENVIRONMENT_READS,
    LOCAL_ZONE_READS,
    MORE_LOCAL_ZONE_READS,
    TIME_MODULE_CLOCK_READS,
    TIME_MODULE_ZONE_READS,
    Style,
    check,
    import_line,
    reasons,
)

WIRING_FILE = "wiring.py"
# 手写：`wiring.py` 除了自己，在这里被测到能引用的层。
WIRING_MAY_IMPORT = {
    "root",
    "core",
    "ports",
    "extraction",
    "asking",
    "export",
    "llm",
    "storage",
    "settings",
    "flows",
}
# 手写：唯一可以引用 `wiring.py` 的一层。
IMPORTS_WIRING = {"ui"}
OTHER_AREAS = sorted(set(AREA_FILE) - {"wiring"})


def test_the_wiring_module_is_an_area_of_its_own() -> None:
    """测试用的文件表里，`wiring` 这一层对应的文件是 `wiring.py`。"""
    assert AREA_FILE["wiring"] == WIRING_FILE


def test_the_wiring_module_is_not_an_unknown_area(tmp_path: Path) -> None:
    """只有一个空的 `wiring.py` 的包，不会被报成「不在分层表里」，不报问题。"""
    assert check(tmp_path, {WIRING_FILE: ""}) == []


@pytest.mark.parametrize("target", sorted(WIRING_MAY_IMPORT))
@pytest.mark.parametrize("style", list(Style))
def test_wiring_importing_every_part_but_the_interface_passes(
    tmp_path: Path, target: str, style: Style
) -> None:
    """`wiring.py` 引用包根、`core`、`ports`、`extraction`、`asking`、`export`、`llm`、
    `storage`、`settings`、`flows`，三种写法各试一遍，都不报问题。
    """
    files = {AREA_FILE[target]: "", WIRING_FILE: import_line("wiring", target, style)}

    assert check(tmp_path, files) == []


@pytest.mark.parametrize("style", list(Style))
def test_wiring_importing_the_interface_is_reported(tmp_path: Path, style: Style) -> None:
    """`wiring.py` 引用 `ui`，三种写法各试一遍，都报一条 `INTERNAL_IMPORT`。"""
    files = {AREA_FILE["ui"]: "", WIRING_FILE: import_line("wiring", "ui", style)}

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


@pytest.mark.parametrize("style", list(Style))
def test_the_flows_importing_the_wiring_module_is_reported(tmp_path: Path, style: Style) -> None:
    """`flows/` 引用 `wiring.py`，三种写法各试一遍，都报一条 `INTERNAL_IMPORT`。"""
    files = {WIRING_FILE: "", AREA_FILE["flows"]: import_line("flows", "wiring", style)}

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


def test_the_flows_importing_the_wiring_module_inside_a_function_is_reported(
    tmp_path: Path,
) -> None:
    """`flows/` 在函数里引用 `wiring.py`，也报一条 `INTERNAL_IMPORT`。"""
    source = "\n".join(["def parts():", "    from .. import wiring", "    return wiring", ""])

    assert reasons(tmp_path, {WIRING_FILE: "", AREA_FILE["flows"]: source}) == [
        Reason.INTERNAL_IMPORT
    ]


@pytest.mark.parametrize("importer", sorted(set(OTHER_AREAS) - IMPORTS_WIRING))
@pytest.mark.parametrize("style", list(Style))
def test_every_part_but_the_interface_importing_the_wiring_module_is_reported(
    tmp_path: Path, importer: str, style: Style
) -> None:
    """除 `ui` 外，包里其余 12 层（含包根）引用 `wiring.py`，三种写法各试一遍，
    都报一条 `INTERNAL_IMPORT`。
    """
    files = {WIRING_FILE: "", AREA_FILE[importer]: import_line(importer, "wiring", style)}

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


@pytest.mark.parametrize("style", list(Style))
def test_the_interface_importing_the_wiring_module_passes(tmp_path: Path, style: Style) -> None:
    """`ui/` 引用 `wiring.py`，三种写法各试一遍，都不报问题。"""
    files = {WIRING_FILE: "", AREA_FILE["ui"]: import_line("ui", "wiring", style)}

    assert check(tmp_path, files) == []


@pytest.mark.parametrize(
    "spelling",
    ["import tzlocal", "import tzlocal as zone_names", "from tzlocal import get_localzone_name"],
)
def test_wiring_may_import_tzlocal(tmp_path: Path, spelling: str) -> None:
    """`wiring.py` 用 `import tzlocal`、带别名、`from tzlocal import …` 三种写法导入 `tzlocal`，
    都不报问题。
    """
    assert check(tmp_path, {WIRING_FILE: spelling}) == []


@pytest.mark.parametrize("area", OTHER_AREAS)
@pytest.mark.parametrize("spelling", ["import tzlocal", "from tzlocal import get_localzone_name"])
def test_tzlocal_anywhere_else_in_the_package_is_reported(
    tmp_path: Path, area: str, spelling: str
) -> None:
    """包里 `wiring` 以外的 13 层导入 `tzlocal`，两种写法各试一遍，都报一条 `RESERVED_MODULE`。"""
    assert reasons(tmp_path, {AREA_FILE[area]: spelling}) == [Reason.RESERVED_MODULE]


@pytest.mark.parametrize("module", ["streamlit", "httpx", "sqlite3"])
def test_wiring_importing_a_module_reserved_for_another_part_is_reported(
    tmp_path: Path, module: str
) -> None:
    """`wiring.py` 导入别的层专属的 `streamlit`、`httpx`、`sqlite3`，各报一条 `RESERVED_MODULE`。"""
    assert reasons(tmp_path, {WIRING_FILE: f"import {module}"}) == [Reason.RESERVED_MODULE]


@pytest.mark.parametrize("module", ["pandas", "numpy", "requests", "pydantic"])
def test_wiring_importing_an_ungranted_third_party_module_is_reported(
    tmp_path: Path, module: str
) -> None:
    """`wiring.py` 导入没被授权的第三方库 `pandas`、`numpy`、`requests`、`pydantic`，
    各报一条 `THIRD_PARTY_IMPORT`。
    """
    assert reasons(tmp_path, {WIRING_FILE: f"import {module}"}) == [Reason.THIRD_PARTY_IMPORT]


@pytest.mark.parametrize("source", ENVIRONMENT_READS)
def test_wiring_reading_the_environment_is_reported(tmp_path: Path, source: str) -> None:
    """`wiring.py` 用 15 种写法读环境变量，至少要报一条 `ENVIRONMENT_READ`。"""
    # 设置要通过 `settings` 模块读，这里和别处一样。
    assert Reason.ENVIRONMENT_READ in reasons(tmp_path, {WIRING_FILE: source})


@pytest.mark.parametrize(
    "source",
    CLOCK_READS
    + LOCAL_ZONE_READS
    + MORE_LOCAL_ZONE_READS
    + TIME_MODULE_CLOCK_READS
    + TIME_MODULE_ZONE_READS,
)
def test_wiring_may_read_the_clock_and_the_machines_zone(tmp_path: Path, source: str) -> None:
    """`wiring.py` 里读时钟、碰本机时区的 38 种写法（含通过 `time` 模块的），
    不报 `CLOCK_READ`，也不报 `LOCAL_ZONE_READ`。
    """
    # 读它们正是 `wiring.py` 的工作：读完交给 `flows/`，`flows/` 自己从不读。
    found = reasons(tmp_path, {WIRING_FILE: source})

    assert Reason.CLOCK_READ not in found and Reason.LOCAL_ZONE_READ not in found


# --- 界面能引用什么：Streamlit 自己会带来一些依赖库


@pytest.mark.parametrize("module", ["pandas", "numpy", "altair", "pyarrow", "pydeck", "PIL"])
def test_the_interface_importing_what_streamlit_brings_along_is_reported(
    tmp_path: Path, module: str
) -> None:
    """`ui/` 导入 `pandas`、`numpy`、`altair`、`pyarrow`、`pydeck`、`PIL`，
    各报一条 `THIRD_PARTY_IMPORT`。
    """
    # 只授权了 `streamlit` 本身，它顺带装上的库没有授权。
    assert reasons(tmp_path, {AREA_FILE["ui"]: f"import {module}"}) == [Reason.THIRD_PARTY_IMPORT]


@pytest.mark.parametrize(
    "spelling", ["import streamlit as st", "from streamlit.testing.v1 import AppTest"]
)
def test_the_interface_may_import_streamlit(tmp_path: Path, spelling: str) -> None:
    """`ui/` 写 `import streamlit as st`，或 `from streamlit.testing.v1 import AppTest`，
    都不报问题。
    """
    assert check(tmp_path, {AREA_FILE["ui"]: spelling}) == []
