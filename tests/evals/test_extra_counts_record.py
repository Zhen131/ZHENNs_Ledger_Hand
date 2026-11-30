"""这个文件测成绩记录 `evals/RESULTS.md`：除最早的两份基准成绩外，每份成绩都写着三项计数的表。

基准的两份成绩比这三项计数还早，它们在记录里的那一节永远不改。
以后每份成绩的那一节，都必须原样写着由它的成绩文件算出的表。
它存在是为了防止记录里的三项计数过时或被手改。不调用真模型。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from evals.extra_counts import extra_counts, extra_markdown
from evals.records import read_results
from evals.run import RESULTS_DIR

RECORD = RESULTS_DIR.parent / "RESULTS.md"
# 基准的两份成绩，记在这三项计数出现之前。
BEFORE_THE_COUNTS = (
    "run-20261005T150041Z-debug-first.jsonl",
    "run-20261005T150537Z-debug-first.jsonl",
)
EVERY_RUN = sorted(RESULTS_DIR.glob("*.jsonl")) if RESULTS_DIR.is_dir() else []
LATER_RUNS = [path for path in EVERY_RUN if path.name not in BEFORE_THE_COUNTS]


def test_the_runs_before_the_counts_are_still_there() -> None:
    """基准的两份成绩文件都还在成绩文件夹里。"""
    assert {path.name for path in EVERY_RUN} >= set(BEFORE_THE_COUNTS)


def sections_naming(path: Path) -> list[str]:
    """找出记录里点名了 ``path`` 的各节（节标题以两个或三个 # 开头）。"""
    record = RECORD.read_text(encoding="utf-8")
    return [part for part in re.split(r"\n(?=#{2,3} )", record) if path.name in part]


@pytest.mark.parametrize("path", LATER_RUNS, ids=lambda path: path.name)
def test_the_record_shows_the_three_counts_the_results_file_gives(path: Path) -> None:
    """每份较晚的成绩，记录里点名它的某一节，原样写着它的成绩文件算出的三项计数表。"""
    tables = extra_markdown(extra_counts(read_results(path)))

    assert any(tables in section for section in sections_naming(path))


def test_a_section_is_found_by_the_file_it_names() -> None:
    """按成绩文件名找记录的节。不存在的成绩文件找不到任何节。
    基准那份找得到，找到的每一节标题都以「2026-10-05: baseline」开头。
    """
    baseline = sections_naming(RESULTS_DIR / BEFORE_THE_COUNTS[1])

    assert sections_naming(RESULTS_DIR / "run-not-made.jsonl") == []
    assert baseline
    assert all(part.startswith("## 2026-10-05: baseline") for part in baseline)
