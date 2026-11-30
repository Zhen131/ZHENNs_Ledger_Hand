"""这个文件测抽取量分用 DeepSeek 云端模型跑的几件事。
有成绩文件第一行、和本地那次对比、中断后接着量。

用 `deepseek` 这种连接方式时，量分程序不去问 Ollama。
第一行要写明连接方式、服务、模型，还有怎么要表格式的回复。
本地那次量分的第一行，字段名和以前完全一样。
它存在是为了防止云端和本地的成绩记录混淆，或者回复格式变了还接着量。
服务是假的传输层，没有任何东西发出本进程，所有数值都是编的。
"""

from __future__ import annotations

import io
import json
import os
from collections.abc import Iterator, Sequence
from pathlib import Path

import httpx
import pytest

from evals import run as runner
from evals.compare_models import comparison_markdown
from evals.records import read_results
from ledger_hand.llm import cloud
from ledger_hand.llm.cloud import CloudModel, forget_dropped_formats
from ledger_hand.llm.ollama_identity import BackendIdentity
from ledger_hand.ports import Message, ModelError, ModelErrorKind, ModelReply
from ledger_hand.settings import ENV_PREFIX, ModelSettings, Plug, Variable
from tests.llm.fake_cloud import completion
from tests.llm.fake_server import mock_transport

KEY = "sk-invented-deepseek-0123456789abcdef"
# 加入云端连接方式之前，本地量分第一行有的那些字段名，按原来的顺序排。
# 出处是 `evals/run.py` 里的 `run_conditions`（一份清单那种读法）。
LOCAL_FIRST_LINE = [
    "record",
    "set",
    "final_exam_switch",
    "set_file",
    "set_sha256",
    "prompt",
    "prompt_files",
    "prompt_content_sha256",
    "reply_table_sha256",
    "method",
    "commit",
    "worktree_clean",
    "model",
    "model_fingerprint",
    "server_version",
    "base_url",
    "parameters",
    "coin_table",
    "started_at",
]


@pytest.fixture(autouse=True)
def every_service_asks_its_own_way() -> Iterator[None]:
    """每个测试前后，都让各服务回到自己的提问写法，免得上一条放弃的写法留到下一条。"""
    forget_dropped_formats()
    yield
    forget_dropped_formats()


@pytest.fixture
def machine(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """除了连接方式和密钥，不留任何模型设置；DeepSeek 换成一个只回 JSON 对象的假服务。

    返回假服务收到的请求列表；万一去问了 Ollama，立刻报错。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        body = completion('{"trades": []}', model="deepseek-v4-pro", system_fingerprint="fp_x1")
        return httpx.Response(200, content=json.dumps(body).encode("utf-8"))

    def connect(settings: ModelSettings) -> CloudModel:
        return CloudModel(settings, transport=mock_transport(answer))

    monkeypatch.setattr(runner, "connect_model", connect)
    monkeypatch.setattr(runner, "ask_identity", _never)
    monkeypatch.setattr(runner, "connect_local_model", _never)
    return sent


def _never(settings: ModelSettings) -> None:
    raise AssertionError("Ollama was asked")


def deepseek_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, arguments: Sequence[str] = ("--only", "d01")
) -> Path:
    """用 `deepseek` 连接方式和一把编的密钥量一次，返回写出的成绩文件。"""
    monkeypatch.setenv(Variable.PLUG.value, "deepseek")
    monkeypatch.setenv(Variable.DEEPSEEK_KEY.value, KEY)
    out = io.StringIO()
    status = runner.main(list(arguments), out=out, results_dir=tmp_path)
    assert status == 0, out.getvalue()
    (path,) = tmp_path.glob("*.jsonl")
    return path


def lines(path: Path) -> list[dict[str, object]]:
    """把成绩文件一行行读成字典。"""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- 成绩文件第一行 ------------------------------------------------------------


def test_a_deepseek_run_asks_no_ollama_and_its_first_line_says_where(
    machine: list[httpx.Request], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用 `deepseek` 量 d01 时，不去问 Ollama，第一行写明是从哪里量的。

    指纹和服务版本记为「不给」，思考关闭；请求只发往 `api.deepseek.com`，文件里不含密钥。
    """
    path = deepseek_run(monkeypatch, tmp_path)

    first, sentence, *_ = lines(path)
    assert first["model"] == "deepseek-v4-pro"
    assert (first["model_fingerprint"], first["server_version"]) == (
        runner.NOT_GIVEN,
        runner.NOT_GIVEN,
    )
    assert first["base_url"] == "https://api.deepseek.com"
    assert (first["plug"], first["service"], first["reply_format"]) == (
        "deepseek",
        "deepseek",
        "json_object",
    )
    parameters = first["parameters"]
    assert isinstance(parameters, dict)
    assert parameters["thinking"] == {"type": "disabled"}
    assert "think" not in parameters
    calls = sentence["calls"]
    assert isinstance(calls, list) and calls
    assert calls[0]["model"] == "deepseek-v4-pro"
    assert calls[0]["system_fingerprint"] == "fp_x1"
    assert machine and all(r.url.host == "api.deepseek.com" for r in machine)
    assert KEY not in path.read_text(encoding="utf-8")


def test_a_model_named_with_deepseek_is_asked_as_named(
    machine: list[httpx.Request], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用 `--model` 点名 `qwen2.5:7b` 时，即使走 `deepseek` 也照这个名字去问。

    第一行的模型名和发出请求里的模型名，都是 `qwen2.5:7b`。
    """
    path = deepseek_run(monkeypatch, tmp_path, ["--only", "d01", "--model", "qwen2.5:7b"])

    assert lines(path)[0]["model"] == "qwen2.5:7b"
    assert json.loads(machine[0].content)["model"] == "qwen2.5:7b"


def test_a_local_runs_first_line_has_the_names_it_always_had() -> None:
    """本地量分第一行的字段名和顺序，和加云端之前一样，云端那几项在本地为空。"""
    backend = runner.Backend(
        model=object(),  # type: ignore[arg-type]
        name="qwen2.5:7b",
        fingerprint="a" * 64,
        server_version="0.0.0",
        base_url="http://127.0.0.1:11434",
        parameters={"temperature": 0.0},
    )

    first = runner.run_conditions(
        runner.Split.DEBUG, runner.DEBUG_SET, "first", backend, runner.datetime.now(runner.UTC)
    )

    assert list(first) == LOCAL_FIRST_LINE
    assert runner.cloud_conditions(backend) == {}


def test_a_failure_with_a_cloud_plug_is_written_by_its_kind_and_status_alone() -> None:
    """云端连接方式下模型出错，只写种类和状态码（`server_error (status 401)`）。

    服务回的那段话（里面带密钥尾巴）不写进成绩文件。
    """
    error = ModelError(
        ModelErrorKind.SERVER_ERROR, "refused", status=401, snippet="Incorrect key ****cdef"
    )
    backend = runner.Backend(
        model=object(),  # type: ignore[arg-type]
        name="deepseek-v4-pro",
        fingerprint=runner.NOT_GIVEN,
        server_version=runner.NOT_GIVEN,
        base_url="https://api.deepseek.com",
        parameters={},
        plug=Plug.DEEPSEEK,
        service="deepseek",
    )

    assert runner.failure_text(error, backend) == "server_error (status 401)"


# --- 被放弃的提问方式要如实写下来 ----------------------------------


def test_after_the_json_object_was_dropped_a_run_says_it_sends_none(
    machine: list[httpx.Request], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`deepseek` 的 JSON 对象写法已被放弃时，第一行写 `not_sent`。

    发出的请求里也没有 `response_format`。
    """
    cloud._DROPPED.add(Plug.DEEPSEEK)

    path = deepseek_run(monkeypatch, tmp_path)

    assert lines(path)[0]["reply_format"] == "not_sent"
    assert "response_format" not in json.loads(machine[0].content)


def test_a_way_of_asking_dropped_during_a_run_is_said_in_its_end_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """量到一半，服务因提示词里没有 json 这个词拒绝了 JSON 对象写法，改成不发。

    第一行仍写 `json_object`，结尾行写 `reply_format_changed_to` 是 `not_sent`。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    answers = iter(
        [
            httpx.Response(400, content=b'{"error": {"message": "Prompt must contain json"}}'),
        ]
    )

    def answer(request: httpx.Request) -> httpx.Response:
        for made in answers:
            return made
        body = completion('{"trades": []}')
        return httpx.Response(200, content=json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(
        runner, "connect_model", lambda s: CloudModel(s, transport=mock_transport(answer))
    )
    path = deepseek_run(monkeypatch, tmp_path)

    first, *_, end = lines(path)
    assert first["reply_format"] == "json_object"
    assert end["reply_format_changed_to"] == "not_sent"


# --- 和本地那次对比；提问方式变了就不接着量 --------------


class Unreachable:
    """本地模型的替身：每次调用都报连不上，量分仍然一句一句跑完。"""

    def chat(self, messages: Sequence[Message], **_: object) -> ModelReply:
        raise ModelError(ModelErrorKind.UNREACHABLE, "invented: nothing answered")


def local_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """用本地连接方式和连不上的替身模型量完 voice 集，返回写出的成绩文件。"""
    monkeypatch.setattr(
        runner, "ask_identity", lambda s: BackendIdentity("0.0.0", s.model, "b" * 64)
    )
    monkeypatch.setattr(runner, "connect_local_model", lambda s: Unreachable())
    out = io.StringIO()
    folder = tmp_path / "local"
    assert runner.main(["--set", "voice"], out=out, results_dir=folder) == 0, out.getvalue()
    (path,) = folder.glob("*.jsonl")
    return path


def test_a_local_run_and_a_deepseek_run_are_compared_listing_the_parameters_apart(
    machine: list[httpx.Request], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一套 voice 集，本地一次和 `deepseek` 一次放在一起对比。

    对比文字里写明连接方式不同，列出不同的参数（思考一项），两个模型名都在。
    """
    local = local_run(monkeypatch, tmp_path)
    monkeypatch.setattr(runner, "ask_identity", _never)
    deepseek = deepseek_run(monkeypatch, tmp_path / "deepseek", ["--set", "voice"])

    text = comparison_markdown(read_results(local), read_results(deepseek), ("a", "b"))

    assert "asked through different plugs: local and deepseek (deepseek)" in text
    assert "- thinking: not sent in the first run, {'type': 'disabled'} in the second" in text
    assert "`qwen2.5:7b`" in text and "`deepseek-v4-pro`" in text


def test_a_run_is_not_carried_on_when_the_way_of_asking_has_changed(
    machine: list[httpx.Request], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """量到一半后，要表格式回复的写法变了，`--resume` 拒绝接着量，返回 2。

    打印的文字里写 `changed since it began` 并点名 `reply_format`。
    """
    path = deepseek_run(monkeypatch, tmp_path, ["--only", "d01", "d24"])
    kept = path.read_text(encoding="utf-8").splitlines()[:2]
    path.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
    cloud._DROPPED.add(Plug.DEEPSEEK)
    out = io.StringIO()

    status = runner.main(
        ["--only", "d01", "d24", "--resume", str(path)], out=out, results_dir=tmp_path
    )

    assert status == 2
    assert "changed since it began" in out.getvalue()
    assert "reply_format" in out.getvalue()
