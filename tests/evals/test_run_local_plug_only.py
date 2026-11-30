"""这个文件测量分程序按设置选连接方式：只有选本地那种，才去问 Ollama。

量分程序会问 Ollama 模型是谁，好记下指纹；云端服务没有这个问法。
所以设置选云端时，不问 Ollama，也不建本地连接，第一行说明服务不给指纹。
设置和所选连接方式对不上时，建后端那一步就拒绝。
量分像别的启动失败一样停下：返回 2，什么也不写。
会连到服务的两处换成了记录器。地址是本机一个没人听的端口，密钥是编的，没有东西发出去。
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest

from evals import run as runner
from ledger_hand.ports import Message, ModelError, ModelErrorKind, ModelParameters
from ledger_hand.settings import ENV_PREFIX, ModelSettings
from tests.evals.test_run import D01
from tests.evals.test_run_second_model import Machine

NOWHERE = "http://127.0.0.1:59999"
# 本机另一个服务的地址：决定怎么连的是连接方式，不是地址。
ELSEWHERE = "http://127.0.0.1:59998"


class Recorder:
    """两个会连到服务的调用的替身：只记下每次调用，什么也不回答。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def ask_identity(self, settings: ModelSettings) -> None:
        self.calls.append(("ask_identity", settings.model))

    def connect_local_model(self, settings: ModelSettings) -> None:
        self.calls.append(("connect_local_model", settings.model))


class Unreachable:
    """云端连接的替身：每次调用都报连不上服务。"""

    def __init__(self, settings: ModelSettings) -> None:
        self.settings = settings

    def chat(
        self,
        messages: list[Message],
        *,
        reply_schema: object = None,
        parameters: ModelParameters | None = None,
    ) -> None:
        raise ModelError(ModelErrorKind.UNREACHABLE, "invented: nothing answered")


@pytest.fixture
def cloud_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """清掉所有模型设置，只设云端连接、没人听的地址、编的密钥和模型名 `some-cloud-model`。"""
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv(f"{ENV_PREFIX}PLUG", "cloud")
    monkeypatch.setenv(f"{ENV_PREFIX}URL", NOWHERE)
    monkeypatch.setenv(f"{ENV_PREFIX}KEY", "invented-key-for-a-test")
    monkeypatch.setenv(f"{ENV_PREFIX}NAME", "some-cloud-model")


@pytest.mark.usefixtures("cloud_settings")
@pytest.mark.parametrize(
    ("arguments", "model"),
    [
        (["--only", "d01"], "some-cloud-model"),
        (["--only", "d01", "--model", "another-model:8b"], "another-model:8b"),
        (["--only", "d01", "--method", "split_first"], "some-cloud-model"),
    ],
)
def test_cloud_settings_ask_no_ollama_and_say_so_in_the_first_line(
    arguments: list[str], model: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """设置选云端时，一次也不问 Ollama，量分仍跑完（服务连不上，该句记成失败），返回 0。

    三种参数：默认、`--model` 点名别的模型、`--method split_first`；密钥不写进成绩文件。
    """
    recorder = Recorder()
    monkeypatch.setattr(runner, "ask_identity", recorder.ask_identity)
    monkeypatch.setattr(runner, "connect_local_model", recorder.connect_local_model)
    monkeypatch.setattr(runner, "connect_model", Unreachable)
    out = io.StringIO()

    status = runner.main(arguments, out=out, results_dir=tmp_path)

    assert status == 0, out.getvalue()
    assert recorder.calls == []
    (path,) = [p for p in tmp_path.iterdir() if p.suffix == ".jsonl"]
    first, sentence = [json.loads(line) for line in path.read_text("utf-8").splitlines()][:2]
    assert first["model"] == model
    assert first["model_fingerprint"] == runner.NOT_GIVEN
    assert first["server_version"] == runner.NOT_GIVEN
    assert (first["plug"], first["service"], first["reply_format"]) == (
        "cloud",
        "cloud",
        "json_schema",
    )
    assert sentence["failure"] == {"kind": "unreachable", "message": "unreachable"}
    assert "invented-key-for-a-test" not in path.read_text("utf-8")


def test_a_cloud_plug_without_its_key_is_refused_naming_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """连接方式选 `deepseek`、却只设了通用密钥没设 `DEEPSEEK_API_KEY` 时，拒绝启动。

    返回 2，提示里点名 `DEEPSEEK_API_KEY` 而不打印密钥，没问 Ollama，也没写任何文件。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv(f"{ENV_PREFIX}PLUG", "deepseek")
    monkeypatch.setenv(f"{ENV_PREFIX}KEY", "invented-key-for-a-test")
    recorder = Recorder()
    monkeypatch.setattr(runner, "ask_identity", recorder.ask_identity)
    monkeypatch.setattr(runner, "connect_local_model", recorder.connect_local_model)
    out = io.StringIO()

    status = runner.main(["--only", "d01"], out=out, results_dir=tmp_path)

    assert status == 2
    assert out.getvalue().startswith("cannot start: DEEPSEEK_API_KEY")
    assert "invented-key-for-a-test" not in out.getvalue()
    assert recorder.calls == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("plug", ["local", None])
def test_the_local_plug_runs_whatever_its_address(
    plug: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """连接方式选 `local`、或者没设时，不管地址是哪个，都照常用本地模型量，返回 0。

    问一次模型身份、建一次模型，模型名都是 `qwen2.5:7b`。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    if plug is not None:
        monkeypatch.setenv(f"{ENV_PREFIX}PLUG", plug)
    monkeypatch.setenv(f"{ENV_PREFIX}URL", ELSEWHERE)
    machine = Machine(D01)
    monkeypatch.setattr(runner, "ask_identity", machine.ask_identity)
    monkeypatch.setattr(runner, "connect_local_model", machine.connect_local_model)
    out = io.StringIO()

    status = runner.main(["--only", "d01"], out=out, results_dir=tmp_path)

    assert status == 0, out.getvalue()
    assert machine.asked == ["qwen2.5:7b"]
    assert machine.built == ["qwen2.5:7b"]
