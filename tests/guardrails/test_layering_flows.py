"""这个文件测分层检查对 `flows/`（把各部分串成一件件要做的事的那一层）的时间规矩。

`flows/` 的当前时刻和时区由 `wiring.py` 递给它，自己不去读本机。
这点和 `extraction/`、`asking/` 一样。
它存在是防 `flows/` 悄悄去读时钟或本机时区。
读了的临时小包，报出的原因要和另外两层一样；只处理递进来的时间的，必须通过。
期望答案手写。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.guardrails.layering import Reason
from tests.guardrails.test_layering import (
    AREA_FILE,
    CLOCK_READS,
    LOCAL_ZONE_READS,
    MORE_LOCAL_ZONE_READS,
    MORE_PURE_ZONE_CODE,
    PURE_TIME_CODE,
    TIME_MODULE_CLOCK_READS,
    TIME_MODULE_HARMLESS,
    TIME_MODULE_ZONE_READS,
    check,
    reasons,
)

FLOWS_FILE = AREA_FILE["flows"]
EVERY_READ = (
    CLOCK_READS
    + LOCAL_ZONE_READS
    + MORE_LOCAL_ZONE_READS
    + TIME_MODULE_CLOCK_READS
    + TIME_MODULE_ZONE_READS
)


@pytest.mark.parametrize("source", CLOCK_READS + TIME_MODULE_CLOCK_READS)
def test_flows_reading_the_clock_is_reported(tmp_path: Path, source: str) -> None:
    """`flows/` 里读时钟的写法，直接读的 9 种加通过 `time` 模块读的 9 种，各报一条 `CLOCK_READ`。"""
    assert reasons(tmp_path, {FLOWS_FILE: source}) == [Reason.CLOCK_READ]


@pytest.mark.parametrize("source", LOCAL_ZONE_READS + MORE_LOCAL_ZONE_READS)
def test_flows_reading_the_local_zone_is_reported(tmp_path: Path, source: str) -> None:
    """`flows/` 里碰本机时区的 13 种写法，各报一条 `LOCAL_ZONE_READ`。"""
    assert reasons(tmp_path, {FLOWS_FILE: source}) == [Reason.LOCAL_ZONE_READ]


@pytest.mark.parametrize("source", TIME_MODULE_ZONE_READS)
def test_flows_reading_the_local_zone_through_the_time_module_is_reported(
    tmp_path: Path, source: str
) -> None:
    """`flows/` 通过 `time` 模块碰本机时区的 7 种写法，报出的每一条都是 `LOCAL_ZONE_READ`。"""
    found = reasons(tmp_path, {FLOWS_FILE: source})

    assert found and set(found) == {Reason.LOCAL_ZONE_READ}


@pytest.mark.parametrize("source", EVERY_READ)
@pytest.mark.parametrize("other", ["extraction", "asking"])
def test_flows_are_told_the_same_as_extraction_and_asking(
    tmp_path: Path, source: str, other: str
) -> None:
    """同一段读时钟或碰时区的代码，共 38 种，放进 `flows/`，和放进 `extraction/` 或 `asking/`，
    报出的原因要一样，而且不为空。
    """
    (tmp_path / "flows").mkdir()
    (tmp_path / other).mkdir()
    in_flows = reasons(tmp_path / "flows", {FLOWS_FILE: source})
    in_other = reasons(tmp_path / other, {AREA_FILE[other]: source})

    assert in_flows and in_flows == in_other


@pytest.mark.parametrize("source", TIME_MODULE_HARMLESS + PURE_TIME_CODE + MORE_PURE_ZONE_CODE)
def test_flows_handling_time_passed_in_passes(tmp_path: Path, source: str) -> None:
    """`flows/` 处理外面递进来的时刻和时区，或只用 `time` 模块里不读时钟的部分，
    不报问题。
    """
    assert check(tmp_path, {FLOWS_FILE: source}) == []
