"""这个文件测口语考题里「程序把资产匹配错了的买卖有几笔」这个数。

程序靠公司名字表或记住的回答，把名字匹配成不是标准答案的资产，这一笔算 1 次。
不管有没有做标记。
匹配成标准答案那个资产的，或者资产代码不是程序匹配出来的，不算。
这个数写进结尾行，也打印在各项个数后面。
它存在是为了防止匹配错了却没人数到。这里用假模型，句子和数字都是编的。
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

import evals.spoken_run as spoken_run
from evals.spoken_run import matched_wrong, say_sentence
from ledger_hand.flows import conversation
from tests.evals.test_spoken_run import (
    MSFT_ROW,
    WHEN,
    _msft,
    _said,
    model,
    one_set,
    ports,
)
from tests.flows.scripted_flow import row


@pytest.fixture(autouse=True)
def _table_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """名字表默认是关的；这里的数是在打开它的情况下试的。"""
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", True)


APPLE_ROW = row(
    side="buy", coin="苹果", quantity="1股", price="400美元", total="400美元", time=WHEN
)


def test_a_name_matched_as_another_asset_than_the_gold_one_counts_once(tmp_path: Path) -> None:
    """说「买入 1 股苹果」，标准答案的资产是 MSFT，程序把「苹果」匹配成别的资产，算 1 次。"""
    text = f"{WHEN}买入1股苹果，成交价400美元，总额400美元"
    spoken = one_set(tmp_path, text, [_msft(asset=_said("MSFT", "苹果"))])

    saids, _ = say_sentence(spoken.sentences[0], spoken, ports(model(text, [APPLE_ROW])))

    assert matched_wrong([said for _, said in saids], spoken.sentences[0]) == 1


def test_a_name_matched_as_the_gold_asset_or_a_code_said_counts_nothing(tmp_path: Path) -> None:
    """「苹果」匹配成标准答案的 AAPL 时，不算。

    模型抽出来的就是资产代码 MSFT、程序没去匹配时，也不算。两种都是 0 次。
    """
    text = f"{WHEN}买入1股苹果，成交价400美元，总额400美元"
    right = one_set(tmp_path, text, [_msft(asset=_said("AAPL", "苹果"))])
    coded = one_set(tmp_path, text, [_msft()])

    saids, _ = say_sentence(right.sentences[0], right, ports(model(text, [APPLE_ROW])))
    coded_saids, _ = say_sentence(coded.sentences[0], coded, ports(model(text, [MSFT_ROW])))

    assert matched_wrong([said for _, said in saids], right.sentences[0]) == 0
    assert matched_wrong([said for _, said in coded_saids], coded.sentences[0]) == 0


def test_the_count_is_in_the_end_line_and_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """量完一遍后，结尾行写着「匹配错了」的笔数 1，打印出来的文字里也有这个数。"""
    monkeypatch.setattr(spoken_run, "REPO_ROOT", tmp_path)
    text = f"{WHEN}买入1股苹果，成交价400美元，总额400美元"
    spoken = one_set(tmp_path, text, [_msft(asset=_said("MSFT", "苹果"))])
    results = tmp_path / "out.jsonl"
    results.write_text("", encoding="utf-8")
    rows = spoken_run.run(spoken, ports(model(text, [APPLE_ROW])), results, wait=lambda: None)
    out = io.StringIO()
    head = {"extraction_prompt": "first-3", "prompt": "assistant-5", "tier": "r70"}
    head["half"] = "practice"

    spoken_run.finish(rows, head, spoken, tmp_path / "spoken-r70-practice.json", results, out)

    end = json.loads(results.read_text("utf-8").splitlines()[-1])
    assert end["asset_matched_wrong"] == 1
    assert "asset matched by the program, not the gold one: 1" in out.getvalue()
