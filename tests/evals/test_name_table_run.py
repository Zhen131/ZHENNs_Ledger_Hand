"""这个文件测「程序自己匹配资产名字」的量分。
练习那一半和锁起来那一半，各写出什么成绩记录。

锁起来那一半的成绩文件只记条件和个数，不记任何一句考题，文件名里带 `hidden`。
练习那一半直接量，每句考题写一行。
它存在是为了防止锁起来那一半的考题漏进成绩记录。
这里不调用模型，文件写进临时文件夹。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from evals.name_set import Half, NameSentence, load_name_set
from evals.name_table_run import direct_assets, results_name, run

HEAD: dict[str, object] = {
    "record": "run",
    "way": "direct",
    "started_at": datetime(2026, 11, 27, 12, 0, tzinfo=UTC).isoformat(),
}


def nothing(sentence: NameSentence) -> tuple[set[str], dict[str, object], bool]:
    return set(), {"came": "nothing"}, False


def test_the_locked_halfs_file_holds_no_sentence_and_its_name_says_hidden(
    tmp_path: Path,
) -> None:
    """量锁起来那一半时，文件里只有开头和结尾两行，文件名带 `hidden`。

    文件里不含任何一句考题的编号和原话。
    """
    path, lines, end = run({**HEAD, "half": "locked"}, nothing, Half.LOCKED, folder=tmp_path)

    written = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [one["record"] for one in written] == ["run", "end"]
    assert "hidden" in path.name and path.name == results_name(HEAD, Half.LOCKED)
    assert written[1] == end
    assert lines and all(line["record"] == "sentence" for line in lines)
    text = path.read_text(encoding="utf-8")
    assert all(line["id"] not in text and line["said"] not in text for line in lines)


def test_the_practice_half_measured_directly_writes_each_sentence(tmp_path: Path) -> None:
    """直接量练习那一半时，文件行数是练习考题数加开头结尾两行。

    每句都记了查表结果，文件名不带 `hidden`。
    """
    path, lines, end = run(
        {**HEAD, "half": "practice"}, direct_assets, Half.PRACTICE, folder=tmp_path
    )

    written = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    practice = [one for one in load_name_set().sentences if one.half is Half.PRACTICE]
    assert len(written) == len(practice) + 2
    assert "hidden" not in path.name
    assert end["record"] == "end"
    assert all("table_gives" in line for line in lines)
