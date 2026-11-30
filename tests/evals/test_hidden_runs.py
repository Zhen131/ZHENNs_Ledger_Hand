"""这个文件测锁起来那一半的跑分记录，和成绩文件是不是互相对得上。

`evals/tool_results/` 里每份锁起来那一半的成绩文件，都在记录里有一行。
记录里每一行点名的成绩文件，也都存在。
它存在是为了防止锁起来那一半跑过却没留记录，或记录指向不存在的文件。
只比较、只打印文件名；不调用真模型。
"""

from __future__ import annotations

import json

from evals.run_file import HIDDEN_LOG, logged_results
from evals.tool_run import TOOL_RESULTS_DIR


def test_every_hidden_results_file_has_its_line_and_every_line_its_file() -> None:
    """名字里带 hidden 的成绩文件，和记录里点名的成绩文件，是同一批，而且一份成绩只记一行。"""
    files = sorted(path.name for path in TOOL_RESULTS_DIR.glob("*hidden*.jsonl"))
    logged = logged_results()

    assert sorted(set(logged)) == files
    assert len(logged) == len(set(logged))


def test_every_line_of_the_log_is_whole() -> None:
    """记录里的每一行，都正好有七个键：时间、提交号、考题集文件、两个提示词、成绩文件、总数。

    记录文件不存在时，这条测试什么也不查。
    """
    if not HIDDEN_LOG.exists():
        return
    for line in HIDDEN_LOG.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        assert set(entry) == {
            "at",
            "commit",
            "set_file",
            "extraction_prompt",
            "prompt",
            "results",
            "totals",
        }
