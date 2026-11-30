"""这个文件测量分程序对每个提示词版本的记录：列出哪些文件，回复表的指纹是什么。

第一行记下这个版本的字句写在哪些文件里。建在第一版提示词上的版本，
也列出它用到的第一版文件，例如 `first.py`。
这样指纹就覆盖了它发出去的每一个字。
回复表的指纹单独记，和提示词内容指纹分开，内容指纹的算法没变。
这里只用假模型，只量 debug 集。
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from evals import run as runner
from evals.records import read_results
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.stepwise import STEPWISE_TABLE
from ledger_hand.extraction.reply_table import REPLY_TABLE
from tests.extraction.scripted_runs import table
from tests.fakes.scripted_model import ScriptedModel

PROMPT_DIR = "src/ledger_hand/extraction/prompts/"
FILES = {
    "first": ["first.py", "first_examples.py"],
    "zero_shot": ["zero_shot.py", "first.py"],
    "persona": ["persona.py", "first.py", "first_examples.py"],
    "stepwise": ["stepwise.py", "first.py", "first_examples.py"],
    "price_total": ["price_total.py", "first.py", "first_examples.py"],
    "second": ["second.py", "second_examples.py", "first.py", "first_examples.py"],
    "third": ["third.py", "second.py", "first.py", "first_examples.py"],
    "fourth": ["fourth.py", "fourth_examples.py", "second.py", "first.py", "first_examples.py"],
}
# 基线那次量分记下的第一版提示词的内容指纹。
FIRST_CONTENT_SHA256 = "7a510f4aaf16f7830ea5df2ec2071a276006565014e61bf295aa44a57a297112"


def head_of(prompt: str, tmp_path: Path) -> dict[str, object]:
    """用假模型按给定提示词版本量一句 d24，返回成绩文件的第一行。"""
    chosen = runner.Backend(
        model=ScriptedModel([table()]),
        name="scripted",
        fingerprint="a" * 64,
        server_version="0.0.0",
        base_url="http://127.0.0.1:59999",
        parameters={"temperature": 0.0, "asks_again": 1},
    )
    out = io.StringIO()
    status = runner.main(
        ["--only", "d24", "--prompt", prompt],
        out=out,
        backend=lambda _: chosen,
        results_dir=tmp_path,
    )
    assert status == 0, out.getvalue()
    (path,) = tmp_path.glob(f"*-debug-{prompt}.jsonl")
    return dict(read_results(path).run)


def sha256(text: str) -> str:
    """算一段文字的 SHA-256 指纹。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_every_version_can_be_named() -> None:
    """量分程序认得的提示词版本，正好是这里列的八个。

    每个版本自己的名字和登记的名字一致。
    """
    assert set(runner.PROMPTS) == set(FILES)
    for name, (version, _) in runner.PROMPTS.items():
        assert version.name == name


@pytest.mark.parametrize("prompt", sorted(FILES))
def test_the_run_line_lists_every_file_the_version_is_written_in(
    prompt: str, tmp_path: Path
) -> None:
    """八个提示词版本各量一次，第一行列出的文件和顺序，等于这里写的清单。

    例如 `third` 列 `third.py`、`second.py`、`first.py`、`first_examples.py`。
    """
    head = head_of(prompt, tmp_path)

    files = head["prompt_files"]
    assert isinstance(files, list)
    assert [entry["path"] for entry in files] == [PROMPT_DIR + name for name in FILES[prompt]]
    assert head["prompt"] == prompt


@pytest.mark.parametrize("prompt", sorted(FILES))
def test_the_run_line_records_the_fingerprint_of_the_versions_table(
    prompt: str, tmp_path: Path
) -> None:
    """八个提示词版本各量一次，第一行的回复表指纹，等于这个版本回复表的指纹。"""
    head = head_of(prompt, tmp_path)
    version, _ = runner.PROMPTS[prompt]

    expected = sha256(json.dumps(version.reply_table, ensure_ascii=False))
    assert head["reply_table_sha256"] == expected


def test_only_stepwise_sends_another_table(tmp_path: Path) -> None:
    """八个版本里，只有 `stepwise` 发的回复表和通用的不一样，而且是它自己的那张表。"""
    tables = {
        name: json.dumps(version.reply_table, ensure_ascii=False)
        for name, (version, _) in runner.PROMPTS.items()
    }

    assert tables["stepwise"] == json.dumps(STEPWISE_TABLE, ensure_ascii=False)
    assert {name for name, text in tables.items() if text != json.dumps(REPLY_TABLE)} == {
        "stepwise"
    }


def test_the_first_prompts_content_fingerprint_is_the_baselines(tmp_path: Path) -> None:
    """第一版提示词的内容指纹，等于基线那次记下的值；登记的第一版就是 `FIRST_PROMPT`。"""
    head = head_of("first", tmp_path)

    assert head["prompt_content_sha256"] == FIRST_CONTENT_SHA256
    assert runner.PROMPTS["first"][0] is FIRST_PROMPT


def test_a_run_is_not_carried_on_with_another_reply_table(tmp_path: Path) -> None:
    """回复表的指纹在「接着量时必须一致」的几项里。

    第一版记下的，就是通用回复表的指纹。
    """
    head = head_of("first", tmp_path)

    assert "reply_table_sha256" in runner._SAME_TO_RESUME
    assert head["reply_table_sha256"] == sha256(json.dumps(REPLY_TABLE, ensure_ascii=False))
