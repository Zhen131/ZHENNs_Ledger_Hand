"""这个文件测「思考开关」`think` 怎么写进量分的条件，以及更早的成绩怎么和它对比。

只有开关是「开」或「关」时，参数里才写 `think`，两种分开写。
设成「不发」（`model`）时参数里没有 `think`，所以成绩文件夹里没有这一项的旧成绩，算作「不发」。
三个比较参数的地方：`compare_sets`、两个模型对比、`--resume` 接着量。
它们对「不发」和旧成绩判成没有差别，对「关」判成有差别（这三处没有测「开」）。
读到的旧成绩是仓库里的一个成绩文件，只读；`--resume` 用的是它在测试自己文件夹里的副本。
"""

from __future__ import annotations

import argparse
import dataclasses
import io
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from evals import compare_models, compare_sets
from evals import run as runner
from evals.methods import method_of
from evals.records import Results, read_results
from ledger_hand.llm.ollama_identity import BackendIdentity
from ledger_hand.ports import ModelPort
from ledger_hand.settings import ENV_PREFIX, ModelSettings, Thinking
from tests.fakes.scripted_model import ScriptedModel

# 第一行没有 think 的一次旧成绩：用的是当时的默认参数，没有发 think 这一项。
EARLIER = runner.RESULTS_DIR / "run-20261013T093206Z-debug-first.jsonl"


def earlier() -> Results:
    """读出那份旧成绩。"""
    return read_results(EARLIER)


def written(thinking: Thinking) -> dict[str, object]:
    """给定思考开关的设置时，量分会写进第一行的参数。"""
    return runner._parameters(ModelSettings(think=thinking))


def with_parameters(results: Results, parameters: dict[str, object]) -> Results:
    """造一份和原成绩只有参数不同的成绩。"""
    return dataclasses.replace(results, run={**results.run, "parameters": parameters})


def test_the_earlier_run_sent_no_think_field_and_has_no_think_parameter() -> None:
    """那份旧成绩的参数里没有 `think` 这一项。"""
    parameters = earlier().run["parameters"]

    assert isinstance(parameters, dict)
    assert "think" not in parameters


def test_nothing_sent_is_written_as_the_parameters_were_before() -> None:
    """思考开关设成「不发」时，写出的参数和那份旧成绩的一模一样，项名和顺序都相同，没有 `think`。"""
    assert written(Thinking.MODEL) == earlier().run["parameters"]
    assert "think" not in written(Thinking.MODEL)
    assert list(written(Thinking.MODEL)) == list(earlier().run["parameters"])  # type: ignore[arg-type]


def test_on_and_off_are_written_and_written_apart() -> None:
    """开关设成「开」写 `think` 为 `on`，「关」写 `off`，两者不同。

    「关」的参数去掉 `think` 后，和「不发」的参数一样。
    """
    on, off = written(Thinking.ON), written(Thinking.OFF)

    assert on["think"] == "on"
    assert off["think"] == "off"
    assert on != off
    assert {name: value for name, value in off.items() if name != "think"} == written(
        Thinking.MODEL
    )


def test_compare_sets_finds_no_difference_for_nothing_sent_and_one_for_off() -> None:
    """版本对比（`compare_sets`）里，旧成绩和「不发」的参数没有差别，和「关」的参数有差别。

    有差别时报 `ValueError`，说两次成绩的参数不同。
    """
    old = earlier()

    compare_sets._check_same([old, with_parameters(old, written(Thinking.MODEL))], ["parameters"])
    with pytest.raises(ValueError, match="the runs differ in parameters"):
        compare_sets._check_same([old, with_parameters(old, written(Thinking.OFF))], ["parameters"])


def test_the_model_comparison_finds_no_difference_for_nothing_sent_and_one_for_off() -> None:
    """两个模型对比时，旧成绩和「不发」的参数列不出不同项，和「关」的参数只差 `think` 一项。"""
    old = earlier()

    nothing = compare_models._differing_parameters(
        old, with_parameters(old, written(Thinking.MODEL))
    )
    off = compare_models._differing_parameters(old, with_parameters(old, written(Thinking.OFF)))

    assert nothing == []
    assert off == ["think"]


def resumed(tmp_path: Path, parameters: dict[str, object]) -> str:
    """把旧成绩的副本拿去 `--resume`，条件里的参数换成给定的，返回程序打印的话。

    不管哪种参数都没有接着量（返回空），副本的内容不变。
    """
    copy = tmp_path / EARLIER.name
    shutil.copyfile(EARLIER, copy)
    old = read_results(copy)
    conditions = {**old.run, "method": method_of(old.run).value, "parameters": parameters}
    options = argparse.Namespace(resume=copy, prompt=old.run["prompt"], method="one_list")
    out = io.StringIO()
    started = datetime(2026, 10, 19, tzinfo=UTC)

    assert runner._start_or_resume(options, conditions, started, tmp_path, out) is None
    assert copy.read_bytes() == EARLIER.read_bytes()
    return out.getvalue()


def test_resuming_finds_no_change_for_nothing_sent_and_a_change_for_off(tmp_path: Path) -> None:
    """接着量时，「不发」的参数和旧成绩一致，只打印这份已经跑完（`is already finished`）。

    「关」的参数被拒绝，打印的话点名变了的是 `parameters`。
    """
    nothing = resumed(tmp_path, written(Thinking.MODEL))
    off = resumed(tmp_path, written(Thinking.OFF))

    assert nothing == f"{EARLIER.name} is already finished\n"
    assert off == f"cannot resume {EARLIER.name}: changed since it began: parameters\n"


@pytest.mark.parametrize(("text", "recorded"), [("on", "on"), ("off", "off"), ("model", None)])
def test_a_run_records_the_thinking_setting_it_was_given(
    text: str, recorded: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里思考开关设成 `on`、`off`、`model` 时，量分记下的参数分别是 `on`、`off`、没有 `think`。

    建出来的模型设置里，思考开关就是环境里写的那个值。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv("LEDGER_HAND_MODEL_THINK", text)
    built: list[ModelSettings] = []

    def identity(settings: ModelSettings) -> BackendIdentity:
        return BackendIdentity("0.0.0", settings.model, "invented-fingerprint")

    def connect(settings: ModelSettings) -> ModelPort:
        built.append(settings)
        return ScriptedModel([])

    monkeypatch.setattr(runner, "ask_identity", identity)
    monkeypatch.setattr(runner, "connect_local_model", connect)

    backend = runner.local_backend("invented-vl:8b")

    assert backend.parameters.get("think") == recorded
    assert ("think" in backend.parameters) is (recorded is not None)
    (settings,) = built
    assert settings.think.value == text
