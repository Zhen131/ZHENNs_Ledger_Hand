"""这个文件测已提交的成绩文件。
每份都跑完了，存的汇总和重算的一样，成绩记录里有对应的表。

汇总只从成绩文件本身重算，用的是它每行里的标准答案和草稿。
所以记录里写了、成绩文件却给不出的数字，会在这里被查出来。
这里不调用模型。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.records import read_results
from evals.run import RESULTS_DIR
from evals.summarize import summary_path
from evals.tables import markdown, summarize

RECORD = RESULTS_DIR.parent / "RESULTS.md"
RUNS = sorted(RESULTS_DIR.glob("*.jsonl")) if RESULTS_DIR.is_dir() else []


@pytest.mark.parametrize("path", RUNS, ids=lambda path: path.name)
def test_a_committed_run_is_finished(path: Path) -> None:
    """每个已提交的成绩文件都有结尾行，也就是那次量分跑完了。"""
    assert read_results(path).end is not None


@pytest.mark.parametrize("path", RUNS, ids=lambda path: path.name)
def test_the_saved_summary_is_the_one_the_results_file_gives(path: Path) -> None:
    """每个成绩文件旁边存的汇总，等于从这个成绩文件重新算出的汇总。"""
    saved = json.loads(summary_path(path).read_text(encoding="utf-8"))

    assert saved == json.loads(json.dumps(summarize(read_results(path)), ensure_ascii=False))


@pytest.mark.parametrize("path", RUNS, ids=lambda path: path.name)
def test_the_results_record_shows_the_tables_the_results_file_gives(path: Path) -> None:
    """成绩记录里写着每个成绩文件的文件名，也有从它重算出来的那些表。"""
    tables = markdown(summarize(read_results(path)))

    assert path.name in RECORD.read_text(encoding="utf-8")
    assert tables in RECORD.read_text(encoding="utf-8")
