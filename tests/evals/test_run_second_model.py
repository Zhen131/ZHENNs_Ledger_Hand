"""这个文件测「换第二个模型」：量分程序按名字去要那个模型，并记下用的是哪个。

换模型只要用 `--model` 写一个名字，不用为此下载第二个模型。
会连到模型服务的两处换成了假的。
一处是问模型是谁，每个名字答它自己的指纹；另一处是建模型，建出来的是假模型。
成绩文件第一行要记下给的名字和那个指纹，两种读法都一样。
建模型时用的也是这个名字。
没有用到网络。
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest

from evals import run as runner
from ledger_hand.llm.ollama_identity import BackendIdentity
from ledger_hand.ports import ModelPort
from ledger_hand.settings import ENV_PREFIX, ModelSettings
from tests.evals.test_run import D01, NOTHING
from tests.fakes.scripted_model import ScriptedModel

OTHER = "another-model:8b"
FINGERPRINTS = {"qwen2.5:7b": "a" * 64, OTHER: "b" * 64}
ONE_TRADE_SPLIT = json.dumps({"trades": [{"pieces": []}]})
NO_TRADE_SPLIT = json.dumps({"trades": []})


class Machine:
    """模型服务的替身：告诉你每个模型是谁，每次量分建出一个照剧本回话的假模型。"""

    def __init__(self, *steps: str) -> None:
        self.steps = steps
        self.asked: list[str] = []
        self.built: list[str] = []

    def ask_identity(self, settings: ModelSettings) -> BackendIdentity:
        self.asked.append(settings.model)
        return BackendIdentity("0.0.0", settings.model, FINGERPRINTS[settings.model])

    def connect_local_model(self, settings: ModelSettings) -> ModelPort:
        self.built.append(settings.model)
        return ScriptedModel(self.steps)


@pytest.fixture
def no_model_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """清掉环境里所有模型设置，让量分程序用默认设置。"""
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)


def run_with(
    machine: Machine, arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, object]:
    """用假的模型服务量一次，返回成绩文件的第一行。"""
    monkeypatch.setattr(runner, "ask_identity", machine.ask_identity)
    monkeypatch.setattr(runner, "connect_local_model", machine.connect_local_model)
    out = io.StringIO()
    status = runner.main(arguments, out=out, results_dir=tmp_path)
    assert status == 0, out.getvalue()
    (path,) = tmp_path.glob("*.jsonl")
    return dict(json.loads(path.read_text(encoding="utf-8").splitlines()[0]))


@pytest.mark.usefixtures("no_model_settings")
@pytest.mark.parametrize(
    ("method", "steps"),
    [
        ("one_list", (D01, NOTHING)),
        ("split_first", (ONE_TRADE_SPLIT, D01, NO_TRADE_SPLIT, NOTHING)),
    ],
)
def test_a_model_named_on_the_command_line_is_the_one_asked_and_recorded(
    method: str, steps: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用 `--model` 点名 `another-model:8b` 时，问身份、建模型用的都是这个名字。

    第一行记下这个名字和它的指纹，也记下读法；整段一次问和先切段两种读法各测一次。
    """
    machine = Machine(*steps)
    arguments = ["--model", OTHER, "--method", method, "--only", "d01", "d24"]

    head = run_with(machine, arguments, tmp_path, monkeypatch)

    assert (head["model"], head["model_fingerprint"]) == (OTHER, FINGERPRINTS[OTHER])
    assert machine.asked == machine.built == [OTHER]
    assert head["method"] == method


@pytest.mark.usefixtures("no_model_settings")
def test_without_a_name_the_settings_model_is_asked_and_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不用 `--model` 点名时，问身份、记在第一行的是设置里的模型 `qwen2.5:7b` 和它的指纹。"""
    machine = Machine(D01, NOTHING)

    head = run_with(machine, ["--only", "d01", "d24"], tmp_path, monkeypatch)

    assert (head["model"], head["model_fingerprint"]) == ("qwen2.5:7b", FINGERPRINTS["qwen2.5:7b"])


@pytest.mark.usefixtures("no_model_settings")
def test_a_run_is_not_carried_on_with_another_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用 `qwen2.5:7b` 量到一半的成绩文件，换成 `another-model:8b` 用 `--resume` 接着量，要拒绝。

    返回 2，提示里点名 `model` 和 `model_fingerprint` 两项不同。
    """
    run_with(Machine(D01, NOTHING), ["--only", "d01", "d24"], tmp_path, monkeypatch)
    (path,) = tmp_path.glob("*.jsonl")
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
    out = io.StringIO()

    status = runner.main(
        ["--model", OTHER, "--only", "d01", "d24", "--resume", str(path)],
        out=out,
        results_dir=tmp_path,
    )

    assert status == 2
    assert "model" in out.getvalue() and "model_fingerprint" in out.getvalue()
