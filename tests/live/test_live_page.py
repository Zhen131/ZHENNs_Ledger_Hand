"""这个文件是真模型那一档的冒烟测试：一句虚构的话，走一遍真的页面和真的部件。
页面用无界面方式跑，会话里什么也不放，所以部件照真启动那样接起来。
用的是设置里点名的模型、本机的时钟和时区、数据目录里的账本。
这里把数据目录指到临时文件夹，仓库里才不会冒出 `data/`。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会跑，会调本机模型。
它印出程序说的话、表和花的时间，所以跑一遍的输出本身就是记录。
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.settings import DATA_DIRECTORY_VARIABLE
from tests.ui.app_harness import APP_FILE, program_said, send, table

pytestmark = pytest.mark.live_model

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSAGE = "Bought 0.02 BTC at 94,900 yesterday"
# 判断、抽取、把追问写成话，每一步都留了重试的余地，所以页面每次运行最多等 600 秒。
SECONDS_ALLOWED = 600


def test_one_passage_reaches_its_first_question_or_is_settled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """打开页面时没有异常和错误提示；在记账页发「Bought 0.02 BTC at 94,900 yesterday」后不出异常。
    期望程序最后一句话以「[Trade 1 of 」（第一个追问）或「Every trade is settled」开头。
    跑前跑后仓库里 `data/` 有没有不变；模型连不上时失败。"""
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(tmp_path / "data"))
    data_in_repo_before = (REPO_ROOT / "data").exists()
    page = AppTest.from_file(str(APP_FILE), default_timeout=SECONDS_ALLOWED).run()
    page = page.switch_page("record_page.py").run()
    assert not page.exception
    assert not page.error, [error.value for error in page.error]

    began = time.monotonic()
    page = send(page, PASSAGE)
    took = time.monotonic() - began

    said = program_said(page)
    print(f"\npassage: {PASSAGE!r}\nthe program said: {said}\ntable: {table(page)}")
    print(f"time taken: {took:.1f} s")
    assert not page.exception
    assert said, "the program said nothing"
    if said[-1].startswith("The model gave no usable reply"):
        pytest.fail(f"the live check could not talk to the model: {said[-1]}", pytrace=False)
    assert said[-1].startswith(("[Trade 1 of ", "Every trade is settled")), said[-1]
    assert (REPO_ROOT / "data").exists() == data_in_repo_before
