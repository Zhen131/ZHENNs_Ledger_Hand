"""这个文件测问本机 Ollama 服务器「你是谁」：它的版本号，和设置里那个模型的指纹。
它存在是为了让每次评分都能记下是哪个版本、哪份模型文件跑出来的。
要防认错模型（名字带的标签不同）、把看不懂的回答当成功。
各种看不懂的版本、模型清单、指纹，都要报回答格式不对。
"""

from __future__ import annotations

import httpx
import pytest

from ledger_hand.llm.ollama_identity import (
    MODELS_PATH,
    VERSION_PATH,
    BackendIdentity,
    ask_identity,
)
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Secret
from tests.llm.fake_server import SETTINGS, FakeServer, json_response

FINGERPRINT = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
OTHER_FINGERPRINT = "0" * 64


def models(*entries: object) -> httpx.Response:
    """造出 Ollama 的模型清单回答，里面是传进来的各个条目。"""
    return json_response(200, {"models": list(entries)})


def entry(name: str, digest: object = FINGERPRINT) -> dict[str, object]:
    """造出清单里的一个模型条目，指纹默认是 `FINGERPRINT`。"""
    return {"name": name, "model": name, "size": 4683087332, "digest": digest}


def ask(server: FakeServer, settings: ModelSettings = SETTINGS) -> BackendIdentity:
    """向假服务器问一次身份，返回版本和指纹。"""
    return ask_identity(settings, transport=server.transport)


def fails_as(server: FakeServer, settings: ModelSettings = SETTINGS) -> ModelError:
    """问一次身份，要求它抛 `ModelError`，把这个错误交回来。"""
    with pytest.raises(ModelError) as caught:
        ask(server, settings)
    return caught.value


def test_the_version_and_the_fingerprint_of_the_named_model_come_back() -> None:
    """服务器版本 0.34.3，清单里有另一个模型和默认模型。
    返回版本、默认模型名，和默认模型自己的指纹。先后发出 2 个 GET 请求，路径是版本、清单。"""
    server = FakeServer(
        [
            json_response(200, {"version": "0.34.3"}),
            models(entry("llama3:8b", OTHER_FINGERPRINT), entry(SETTINGS.model)),
        ]
    )

    identity = ask(server)

    assert identity == BackendIdentity(
        server_version="0.34.3", model=SETTINGS.model, fingerprint=FINGERPRINT
    )
    assert [request.url.path for request in server.requests] == [VERSION_PATH, MODELS_PATH]
    assert [request.method for request in server.requests] == ["GET", "GET"]


def test_a_name_without_a_tag_finds_the_latest_tag() -> None:
    """设置里的模型名是 `qwen2.5`（不带标签）时，清单里的 `qwen2.5:latest` 算它。
    返回的指纹对，版本号 0.5.0-rc1 照样收下。"""
    server = FakeServer(
        [json_response(200, {"version": "0.5.0-rc1"}), models(entry("qwen2.5:latest"))]
    )

    identity = ask(server, ModelSettings(model="qwen2.5"))

    assert identity.fingerprint == FINGERPRINT
    assert identity.server_version == "0.5.0-rc1"


def test_a_fingerprint_with_its_algorithm_in_front_is_taken() -> None:
    """指纹前面带「sha256:」时照样收下，返回的指纹保留这个前缀。"""
    digest = "sha256:" + FINGERPRINT
    server = FakeServer(
        [json_response(200, {"version": "0.34.3"}), models(entry(SETTINGS.model, digest))]
    )

    assert ask(server).fingerprint == digest


def test_a_model_the_server_does_not_have_is_model_not_found() -> None:
    """清单里只有 `llama3:8b`、没有默认模型时，报 `MODEL_NOT_FOUND`，
    信息里写着默认模型的名字。"""
    server = FakeServer([json_response(200, {"version": "0.34.3"}), models(entry("llama3:8b"))])

    error = fails_as(server)

    assert error.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert SETTINGS.model in error.message


def test_a_tagged_name_does_not_match_another_tag() -> None:
    """要的是带标签的默认模型，清单里只有 `qwen2.5:14b` 时，不算同一个，报 `MODEL_NOT_FOUND`。"""
    server = FakeServer([json_response(200, {"version": "0.34.3"}), models(entry("qwen2.5:14b"))])

    assert fails_as(server).kind is ModelErrorKind.MODEL_NOT_FOUND


def test_an_unreachable_server_is_unreachable() -> None:
    """连接被拒绝时，报 `UNREACHABLE`。"""
    server = FakeServer([httpx.ConnectError("[Errno 61] Connection refused")])

    assert fails_as(server).kind is ModelErrorKind.UNREACHABLE


def test_a_wrong_address_that_answers_404_is_a_server_error_with_the_status() -> None:
    """问版本时服务器回 404，报 `SERVER_ERROR`，带着状态码 404。"""
    server = FakeServer([httpx.Response(404, content=b"404 page not found")])

    error = fails_as(server)

    assert error.kind is ModelErrorKind.SERVER_ERROR
    assert error.status == 404


@pytest.mark.parametrize(
    "version_body",
    [
        b"",
        b"not json",
        b"[]",
        b"{}",
        b'{"version": 34}',
        b'{"version": ""}',
        b'{"version": "0.34.3; rm -rf"}',
        b'{"version": "' + b"9" * 65 + b'"}',
        b'{"version": ["0.34.3"]}',
    ],
)
def test_a_version_in_an_unknown_form_is_malformed(version_body: bytes) -> None:
    """版本回答不认识时，报 `MALFORMED_REPLY`。共 9 种，例如空的、不是 JSON、
    没有 `version`、版本是数字、版本含分号和空格、版本有 65 个字符。"""
    server = FakeServer([httpx.Response(200, content=version_body)])

    assert fails_as(server).kind is ModelErrorKind.MALFORMED_REPLY


@pytest.mark.parametrize(
    "models_body",
    [
        b"",
        b"{}",
        b'{"models": {}}',
        b'{"models": "qwen2.5:7b"}',
        b'{"models": [1]}',
        b'{"models": [null]}',
    ],
)
def test_a_model_list_in_an_unknown_form_is_malformed(models_body: bytes) -> None:
    """模型清单回答不认识时，报 `MALFORMED_REPLY`。共 6 种，例如空的、没有 `models`、
    `models` 是对象或字符串、清单里的条目是数字或 `null`。"""
    server = FakeServer(
        [json_response(200, {"version": "0.34.3"}), httpx.Response(200, content=models_body)]
    )

    assert fails_as(server).kind is ModelErrorKind.MALFORMED_REPLY


@pytest.mark.parametrize(
    "digest", [None, "", 42, "abc", FINGERPRINT.upper(), FINGERPRINT + "0", "md5:" + FINGERPRINT]
)
def test_a_fingerprint_in_an_unknown_form_is_malformed(digest: object) -> None:
    """指纹不认识时，报 `MALFORMED_REPLY`。共 7 种：没有、空的、数字 42、太短、
    大写字母、多一个字符、前缀是 `md5:`。"""
    server = FakeServer(
        [json_response(200, {"version": "0.34.3"}), models(entry(SETTINGS.model, digest))]
    )

    assert fails_as(server).kind is ModelErrorKind.MALFORMED_REPLY


@pytest.mark.parametrize("name", [["qwen2.5:7b"], {"n": 1}, 7, None])
def test_entries_whose_names_are_not_text_are_passed_over(name: object) -> None:
    """清单里有名字不是文字的条目时，跳过它们，名字是列表、字典、数字 7 或 `null`。
    照样找到后面的默认模型，返回它的指纹。"""
    odd = {"name": name, "model": name, "digest": OTHER_FINGERPRINT}
    server = FakeServer(
        [json_response(200, {"version": "0.34.3"}), models(odd, entry(SETTINGS.model))]
    )

    assert ask(server).fingerprint == FINGERPRINT


def test_a_key_is_sent_with_both_questions() -> None:
    """设置里有一把假密钥时，问版本和问清单这两个请求，
    `authorization` 头都是「Bearer 密钥」。"""
    settings = ModelSettings(api_key=Secret("invented-key-456"))
    server = FakeServer([json_response(200, {"version": "0.34.3"}), models(entry(settings.model))])

    ask(server, settings)

    assert all(
        request.headers["authorization"] == "Bearer invented-key-456" for request in server.requests
    )
