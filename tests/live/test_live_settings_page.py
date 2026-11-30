"""这个文件是真模型那一档的测试，测设置页：先把模型地址改成没人监听的，再改回来。
页面用无界面方式跑，会话里什么也不放，所以部件照真启动那样接起来；数据目录指到临时文件夹。
地址改成本机上一个没人监听的端口，是向系统要一个空闲的；模型服务器自己不会被停掉。
这时发一句话，期望程序回的话点出这个地址；设置恢复后再发，期望走到第一个追问或全部记完。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会跑，会调本机模型。
"""

from __future__ import annotations

import socket
import time
from contextlib import closing
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.settings import DATA_DIRECTORY_VARIABLE, Variable, load_model_settings
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.settings_form import NOTE_KEY
from tests.ui.app_harness import APP_FILE, program_said, send
from tests.ui.page_harness import apply, note, reset, set_setting, to_record, to_settings

pytestmark = pytest.mark.live_model

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSAGE = "Bought 0.02 BTC at 94,900 yesterday"
# 判断、抽取、把追问写成话，每一步都留了重试的余地，所以页面每次运行最多等 600 秒。
SECONDS_ALLOWED = 600


def unused_port() -> int:
    """这个函数给出本机上一个没人监听的端口：向系统要一个空闲的，立刻放掉。"""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert isinstance(port, int)
    return port


def test_an_address_nobody_listens_on_is_named_and_going_back_works_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置页把地址改成没人监听的端口，再在记账页发「Bought 0.02 BTC at 94,900 yesterday」。
    期望程序回的话以「The model gave no usable reply while judging」开头并点出这个地址。
    恢复设置后，地址回到设置读出的那个；再发同一句，期望走到第一个追问或全部记完。"""
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(tmp_path / "data"))
    data_in_repo_before = (REPO_ROOT / "data").exists()
    page = AppTest.from_file(str(APP_FILE), default_timeout=SECONDS_ALLOWED).run()
    assert not page.exception
    assert not page.error, [error.value for error in page.error]
    nobody = f"http://127.0.0.1:{unused_port()}"

    page = apply(set_setting(to_settings(page), Variable.URL, nobody))
    print(f"\nsettings page: {note(page, NOTE_KEY)}")
    began = time.monotonic()
    page = send(to_record(page), PASSAGE)
    took = time.monotonic() - began

    said = program_said(page)[-1]
    print(f"passage: {PASSAGE!r}\nthe program said: {said!r}\ntime taken: {took:.1f} s")
    assert not page.exception
    assert said.startswith("The model gave no usable reply while judging the passage")
    assert f"No model answered at {nobody}." in said

    page = reset(to_settings(page))
    back = page.session_state[PARTS_KEY].settings.base_url
    print(f"settings page: {note(page, NOTE_KEY)}")
    assert back == load_model_settings().base_url
    began = time.monotonic()
    page = send(to_record(page), PASSAGE)
    took = time.monotonic() - began

    said = program_said(page)[-1]
    print(f"address: {back}\nthe program said: {said!r}\ntime taken: {took:.1f} s")
    assert not page.exception
    if said.startswith("The model gave no usable reply"):
        pytest.fail(f"the live check could not talk to the model: {said}", pytrace=False)
    assert said.startswith(("[Trade 1 of ", "Every trade is settled")), said
    assert (REPO_ROOT / "data").exists() == data_in_repo_before
