"""这个文件测用云端插头时页面说的话：密钥被拒、调用太频繁，和 Settings 页上的插头状态。

密钥被服务器拒绝（状态 401）、调用太频繁被叫等几秒，各有一句话出现在 Record 页聊天里。
Settings 页上那行状态说现在用哪个插头、有没有密钥，不写出密钥本身。
还测在 Settings 页切到云端时缺地址、地址不是 https、缺密钥会被拒，设置原样不变。
它存在是为了防云端出事时页面说错话，或把密钥写到页面上。
密钥是一把假的，模型是照剧本回的，没有任何请求发到网上。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Plug, Secret, Variable
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.ui.setting_text import LABELS
from ledger_hand.ui.settings_form import NOTE_KEY, draft_key
from ledger_hand.ui.settings_model_card import PLUG_KEY
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.ui.app_harness import program_said, send
from tests.ui.page_harness import (
    Builds,
    every_text,
    note,
    open_built,
    open_with,
    set_setting,
    settings_rows,
    to_settings,
    unescaped,
)

KEY = "sk-invented-page-cloud-0123456789"
ADDRESS = "https://api.example.com/v1"
SETTINGS = ModelSettings(
    plug=Plug.CLOUD, base_url=ADDRESS, model="invented-cloud-model", api_key=Secret(KEY)
)
PASSAGE = "Bought 0.02 BTC at 94,900 yesterday, fee 1 USDT"


def page_failing_with(error: ModelError, tmp_path: Path) -> AppTest:
    """这个函数打开 Record 页（云端设置、假模型第一次就报 `error`），再发一段话。"""
    page = open_with(
        RoutedModel(screen=[error]), MemoryStore(), tmp_path / "data", settings=SETTINGS
    )
    return send(page, PASSAGE)


def plug_line(page: AppTest) -> str:
    """这个函数读出 Settings 页 Model 卡里那行说现在用哪个插头的小字。"""
    (line,) = page.container(key=PLUG_KEY).caption
    return unescaped(str(line.value))


# --- Record 页聊天里程序说的话 --------------------------------------------------------


def test_a_key_refused_with_401_is_said_in_its_own_sentence(tmp_path: Path) -> None:
    """服务器回状态 401 时，聊天里程序只说一句话，点名那个地址不收密钥。

    话里还让人去环境里查密钥那个变量，页面上没有这把假密钥。
    """
    error = ModelError(
        ModelErrorKind.SERVER_ERROR,
        "the model server answered with a status this program does not expect",
        status=401,
        snippet='{"error": {"message": "Incorrect API key provided"}}',
    )

    page = page_failing_with(error, tmp_path)

    assert not page.exception
    (said,) = program_said(page)
    assert said.startswith("The model gave no usable reply while judging the passage, ")
    assert f"The service at {ADDRESS} did not take the key (status 401)." in said
    assert f"Check {Variable.KEY.value} in the environment" in said
    assert KEY not in every_text(page)


def test_a_call_turned_away_with_a_wait_says_the_seconds(tmp_path: Path) -> None:
    """服务器说调用太频繁、要等 2 秒（状态 429）时，聊天里程序说了要等 2 秒再试。"""
    error = ModelError(
        ModelErrorKind.RATE_LIMITED, "too often", status=429, retry_after_seconds=2.0
    )

    page = page_failing_with(error, tmp_path)

    assert not page.exception
    (said,) = program_said(page)
    assert "called too often, and asked to wait 2 seconds. Wait that long, then try again." in said


# --- Settings 页 -------------------------------------------------------------------


@pytest.fixture
def cloud_machine(bare_machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个夹具给假机器设上云端插头、地址和一把假密钥，交回数据文件夹路径。"""
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    monkeypatch.setenv(Variable.KEY.value, KEY)
    return bare_machine


def test_the_settings_page_says_the_cloud_plug_and_that_there_is_a_key(
    cloud_machine: Path,
) -> None:
    """环境里设了云端插头和密钥时，Settings 页的状态小字说在用云端、密钥已设置。

    「Every setting…」表里插头现值 cloud、默认 local，密钥现值 set；整页没有假密钥。
    """
    page = to_settings(open_built(Builds(RoutedModel())))

    assert not page.exception
    line = plug_line(page)
    assert line.startswith(f"Model plug now: cloud, the OpenAI-style chat endpoint at {ADDRESS}")
    assert "what is typed is sent there" in line
    assert line.endswith(f"Key: {Variable.KEY.value} set.")
    rows = {row["Setting"]: row for row in settings_rows(page)}
    assert rows[Variable.PLUG.value]["Now"] == "cloud"
    assert rows[Variable.PLUG.value]["Default"] == "local"
    assert rows[Variable.KEY.value]["Now"] == "set"
    assert KEY not in every_text(page)


def test_the_settings_page_says_the_local_plug_and_no_key_by_default(bare_machine: Path) -> None:
    """环境里什么都没设时，Settings 页的状态小字说用本机的 Ollama、没有设密钥。"""
    page = to_settings(open_built(Builds(RoutedModel())))

    assert plug_line(page) == (
        "Model plug now: local, Ollama's own chat endpoint at http://127.0.0.1:11434. Key: not set."
    )


@pytest.mark.parametrize(
    ("address", "variable", "rule"),
    [
        (None, Variable.URL, "the cloud plug needs the address of the service"),
        ("http://192.0.2.7:8080/v1", Variable.URL, "must start with https://"),
        (ADDRESS, Variable.KEY, "the cloud plug needs a key"),
    ],
    ids=["the local address", "http off this machine", "no key"],
)
def test_switching_to_the_cloud_without_what_it_needs_is_refused_and_changes_nothing(
    bare_machine: Path, address: str | None, variable: Variable, rule: str
) -> None:
    """切到云端时被拒、设置不变：没填地址；地址是不在本机的 `http://`；有 `https://` 地址但没密钥。

    红色提示点名出问题的那项，状态小字还是本机。
    """
    builds = Builds(RoutedModel())
    page = to_settings(open_built(builds))
    page = set_setting(page, Variable.PLUG, "cloud")
    if address is not None:
        page = page.text_input(key=draft_key(Variable.URL)).input(address).run()

    assert not page.exception
    found = note(page, NOTE_KEY)
    assert found is not None
    tone, words = found
    assert tone == "error"
    assert words.startswith(f"Not applied: {LABELS[variable]}: ")
    assert rule in words
    assert words.endswith("The settings were not changed.")
    assert page.session_state[PARTS_KEY].settings == ModelSettings()
    assert len(builds.built) == 1
    assert plug_line(page).startswith("Model plug now: local")
