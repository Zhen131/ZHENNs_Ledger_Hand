"""这个文件测在设置页改了设置之后，重新接线的结果。
先读环境，再把改动放在上面，读法和环境里的值一样。
页面没改的东西（包括密钥）仍是环境设的样子。
零件带着造它们用的设置和数据位置，每个来自设置的零件都跟着改动变。
改动被拒和环境变量被拒是分开说的。重新接线不打开、不建、不写回任何东西。这里的值都是编的。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ledger_hand import wiring
from ledger_hand.flows.recording import tuning_from
from ledger_hand.ports import ModelPort
from ledger_hand.settings import (
    ModelSettings,
    Secret,
    Variable,
    load_data_places,
)
from ledger_hand.wiring import AssemblyError, AssemblyProblem, assemble

KEY = "sk-invented-wiring-0123456789"
ADDRESS = "http://192.0.2.7:8080"


@pytest.fixture
def plugs(monkeypatch: pytest.MonkeyPatch) -> list[ModelSettings]:
    """这个夹具按顺序记下每个模型插头是用哪份设置造的，交回这份记录。"""
    built: list[ModelSettings] = []
    real = wiring.connect_model

    def connect(settings: ModelSettings) -> ModelPort:
        built.append(settings)
        return real(settings)

    monkeypatch.setattr(wiring, "connect_model", connect)
    return built


def test_the_parts_carry_the_settings_and_the_places_they_were_built_from(machine: Path) -> None:
    """接出的零件带着造它们用的设置和数据位置。

    设置是全默认的，数据文件夹就是假机器的那个。
    """
    parts = assemble()

    assert parts.settings == ModelSettings()
    assert parts.places == load_data_places()
    assert parts.places is not None
    assert parts.places.directory == machine


def test_a_change_reaches_the_model_the_tuning_and_the_settings(
    machine: Path, plugs: list[ModelSettings]
) -> None:
    """改温度为 0.3、追问温度为 0.2 后，只造了一个模型插头，它用的温度是 0.3。
    零件里的设置和调用参数都跟着变，追问温度是 0.2。
    """
    parts = assemble({Variable.TEMPERATURE: "0.3", Variable.QUESTION_TEMPERATURE: "0.2"})

    (plug,) = plugs
    assert plug.temperature == 0.3
    assert parts.settings == plug
    assert parts.tuning == tuning_from(plug)
    assert parts.tuning.question_parameters is not None
    assert parts.tuning.question_parameters.temperature == 0.2


def test_what_the_page_does_not_change_stays_as_the_environment_set_it(
    machine: Path, monkeypatch: pytest.MonkeyPatch, plugs: list[ModelSettings]
) -> None:
    """环境里设了密钥和地址 `http://192.0.2.7:8080`，页面只把温度改成 0.4。
    零件里温度是 0.4，地址和密钥仍是环境里的，最后造的那个插头用的就是这份设置。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)
    monkeypatch.setenv(Variable.URL.value, ADDRESS)

    parts = assemble({Variable.TEMPERATURE: "0.4"})

    assert parts.settings.temperature == 0.4
    assert parts.settings.base_url == ADDRESS
    assert parts.settings.api_key == Secret(KEY)
    assert plugs[-1] == parts.settings


def test_no_changes_build_what_the_environment_names(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """传空改动和不传改动，接出的设置相同，地址都是环境里设的那个。"""
    monkeypatch.setenv(Variable.URL.value, ADDRESS)

    assert assemble({}).settings == assemble().settings
    assert assemble().settings.base_url == ADDRESS


@pytest.mark.parametrize(
    "changes",
    [
        {Variable.TEMPERATURE: "-1"},
        {Variable.TEMPERATURE: "abc"},
        {Variable.URL: "http://user:secret@127.0.0.1:11434"},
        {Variable.KEY: "sk-invented-other"},
    ],
)
def test_a_refused_change_is_told_apart_and_names_the_variable(
    machine: Path, changes: dict[Variable, str]
) -> None:
    """被拒的改动抛 `AssemblyError`，原因是改动被拒，文字里点名那个变量，也没有密钥。
    四组：温度 -1、温度 `abc`、地址带用户名和密码、想改密钥。
    """
    with pytest.raises(AssemblyError) as raised:
        assemble(changes)

    assert raised.value.problem is AssemblyProblem.CHANGE_REFUSED
    (variable,) = changes
    assert variable.value in str(raised.value)
    assert "sk-invented" not in str(raised.value)


def test_a_refused_environment_variable_stays_a_refused_setting_whatever_the_changes(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里温度是 `warm`（被拒），页面又想把温度改成合格的 0.3。
    抛的仍是「设置被拒」，不是「改动被拒」。
    """
    monkeypatch.setenv(Variable.TEMPERATURE.value, "warm")

    with pytest.raises(AssemblyError) as raised:
        assemble({Variable.TEMPERATURE: "0.3"})

    assert raised.value.problem is AssemblyProblem.SETTING_REFUSED


def test_building_with_changes_opens_makes_and_writes_nothing(
    machine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """带着改动接线后，临时目录里没多出文件，数据文件夹没建，环境变量也没变。"""
    monkeypatch.setenv(Variable.KEY.value, KEY)
    environment = dict(os.environ)
    before = sorted(tmp_path.rglob("*"))

    assemble({Variable.TEMPERATURE: "0.3", Variable.URL: "http://127.0.0.1:59999"})

    assert sorted(tmp_path.rglob("*")) == before
    assert not machine.exists()
    assert dict(os.environ) == environment
