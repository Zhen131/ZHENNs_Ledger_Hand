"""这个文件测分层检查对 `asking/`（把追问写成一句话的那一层）的规矩。

`asking/` 和 `extraction/` 一样，只许引用 `core` 和 `ports.py`，不读时钟，也不读本机时区。
它存在是防 `asking/` 悄悄去读时间、读环境变量，或引用不该引用的层。
违规的临时小包必须被报告，守规矩的必须通过；期望答案手写。
读环境变量、导入专属模块这两条只测了违规的一面。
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
    MORE_PURE_ZONE_CODE,
    PURE_TIME_CODE,
    TIME_MODULE_CLOCK_READS,
    TIME_MODULE_HARMLESS,
    TIME_MODULE_ZONE_READS,
    Style,
    check,
    import_line,
    reasons,
)

ASKING_FILE = AREA_FILE["asking"]
# 手写：`asking` 除了自己，还能引用哪些层。
ASKING_MAY_IMPORT = {"core", "ports"}


@pytest.mark.parametrize("source", CLOCK_READS + TIME_MODULE_CLOCK_READS)
def test_asking_reading_the_clock_is_reported(tmp_path: Path, source: str) -> None:
    """`asking/` 里读时钟的写法，直接读的 9 种加通过 `time` 模块读的 9 种，
    各报一条 `CLOCK_READ`。
    """
    assert reasons(tmp_path, {ASKING_FILE: source}) == [Reason.CLOCK_READ]


@pytest.mark.parametrize("source", LOCAL_ZONE_READS + MORE_LOCAL_ZONE_READS)
def test_asking_reading_the_local_zone_is_reported(tmp_path: Path, source: str) -> None:
    """`asking/` 里碰本机时区的 13 种写法，各报一条 `LOCAL_ZONE_READ`。"""
    assert reasons(tmp_path, {ASKING_FILE: source}) == [Reason.LOCAL_ZONE_READ]


@pytest.mark.parametrize("source", TIME_MODULE_ZONE_READS)
def test_asking_reading_the_local_zone_through_the_time_module_is_reported(
    tmp_path: Path, source: str
) -> None:
    """`asking/` 通过 `time` 模块碰本机时区的 7 种写法，报出的每一条都是 `LOCAL_ZONE_READ`。"""
    found = reasons(tmp_path, {ASKING_FILE: source})

    assert found and set(found) == {Reason.LOCAL_ZONE_READ}


@pytest.mark.parametrize("source", TIME_MODULE_HARMLESS + PURE_TIME_CODE + MORE_PURE_ZONE_CODE)
def test_asking_handling_time_passed_in_passes(tmp_path: Path, source: str) -> None:
    """`asking/` 处理外面递进来的时刻和时区，或只用 `time` 模块里不读时钟的部分，
    不报问题。
    """
    assert check(tmp_path, {ASKING_FILE: source}) == []


@pytest.mark.parametrize("source", ENVIRONMENT_READS)
def test_asking_reading_the_environment_is_reported(tmp_path: Path, source: str) -> None:
    """`asking/` 用 15 种写法读环境变量，至少要报一条 `ENVIRONMENT_READ`。"""
    assert Reason.ENVIRONMENT_READ in reasons(tmp_path, {ASKING_FILE: source})


@pytest.mark.parametrize("module", ["httpx", "tzlocal", "sqlite3", "streamlit"])
def test_asking_importing_a_reserved_module_is_reported(tmp_path: Path, module: str) -> None:
    """`asking/` 导入 `httpx`、`tzlocal`、`sqlite3`、`streamlit`，各报一条 `RESERVED_MODULE`。"""
    assert reasons(tmp_path, {ASKING_FILE: f"import {module}"}) == [Reason.RESERVED_MODULE]


@pytest.mark.parametrize(
    "target", ["extraction", "export", "llm", "storage", "settings", "flows", "ui", "root"]
)
def test_asking_importing_anything_but_the_core_and_the_ports_is_reported(
    tmp_path: Path, target: str
) -> None:
    """`asking/` 引用 `extraction`、`export`、`llm`、`storage`、`settings`、`flows`、`ui`、
    包根，各报一条 `INTERNAL_IMPORT`。
    """
    files = {AREA_FILE[target]: "", ASKING_FILE: import_line("asking", target, Style.FROM_ABSOLUTE)}

    assert reasons(tmp_path, files) == [Reason.INTERNAL_IMPORT]


@pytest.mark.parametrize("target", sorted(ASKING_MAY_IMPORT))
@pytest.mark.parametrize("style", list(Style))
def test_asking_importing_the_core_and_the_ports_passes(
    tmp_path: Path, target: str, style: Style
) -> None:
    """`asking/` 引用 `core` 和 `ports`，三种写法各试一遍，都不报问题。"""
    files = {AREA_FILE[target]: "", ASKING_FILE: import_line("asking", target, style)}

    assert check(tmp_path, files) == []


@pytest.mark.parametrize("importer", ["flows", "ui"])
def test_flows_and_the_interface_may_import_asking(tmp_path: Path, importer: str) -> None:
    """`flows/` 和 `ui/` 用相对写法引用 `asking`，不报问题。"""
    files = {ASKING_FILE: "", AREA_FILE[importer]: import_line(importer, "asking", Style.RELATIVE)}

    assert check(tmp_path, files) == []


@pytest.mark.parametrize("importer", ["core", "ports", "extraction", "export", "llm", "storage"])
def test_the_inner_parts_may_not_import_asking(tmp_path: Path, importer: str) -> None:
    """`core`、`ports`、`extraction`、`export`、`llm`、`storage` 引用 `asking`，
    各报一条 `INTERNAL_IMPORT`。
    """
    line = import_line(importer, "asking", Style.FROM_ABSOLUTE)

    assert reasons(tmp_path, {ASKING_FILE: "", AREA_FILE[importer]: line}) == [
        Reason.INTERNAL_IMPORT
    ]
