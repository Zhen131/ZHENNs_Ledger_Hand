"""这个文件测手怎么挑模型插头：设置里点名哪个就造哪个，包上重试，造之前先检查。

本机插头是默认的，设置原样交给它。只有 plug 设置写明云端，才造云端插头。
云端的设置还得合适：有自己的地址，不在本机的地址还要 https 和一把密钥。
不合适的设置读的时候不报错，到造插头这里才拒绝，说出该设哪个变量，不重复密钥。
假传输层能看出造的是哪个：本机的请求 `/api/chat`，云端的请求 `/chat/completions`。
它存在是为了防止设置错了却悄悄发出去，或者密钥写进报错。值都是编的。
"""

from __future__ import annotations

import dataclasses

import httpx
import pytest

from ledger_hand.llm.connect import LOOPBACK_HOSTS, check_plug, connect_model
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from ledger_hand.settings import (
    DEFAULT_BASE_URL,
    ModelSettings,
    Plug,
    Secret,
    SettingsError,
    Variable,
    load_model_settings,
)
from tests.llm.fake_cloud import completion, error_body
from tests.llm.fake_server import FakeServer, chat_reply, json_response

KEY = "sk-invented-connect-0123456789"
HELLO = [Message(Role.USER, "Greet the invented baker.")]
CLOUD = {
    Variable.PLUG.value: "cloud",
    Variable.URL.value: "https://api.example.com/v1",
    Variable.KEY.value: KEY,
}


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


# --- 设置先读进来，造插头时再检查 ---------------------------------------------------


def test_by_default_the_local_plug_is_built() -> None:
    """什么都不设时，造出的是本机插头：请求发到默认地址的 `/api/chat`，
    问一次拿到回复「hello」。"""
    server = FakeServer([json_response(200, chat_reply("hello"))])

    model = connect_model(load_model_settings({}), transport=server.transport, sleep=Waits())

    assert model.chat(HELLO).text == "hello"
    assert server.requests[0].url.path == "/api/chat"
    assert str(server.requests[0].url).startswith(DEFAULT_BASE_URL)


@pytest.mark.parametrize(
    ("environ", "variable", "rule"),
    [
        (
            {Variable.PLUG.value: "cloud"},
            Variable.URL,
            "the cloud plug needs the address of the service",
        ),
        (
            {Variable.PLUG.value: "cloud", Variable.URL.value: "http://192.0.2.7:8080/v1"},
            Variable.URL,
            "must start with https://",
        ),
        (
            {Variable.PLUG.value: "cloud", Variable.URL.value: "https://api.example.com/v1"},
            Variable.KEY,
            "the cloud plug needs a key",
        ),
    ],
    ids=["the local address", "http off this machine", "no key"],
)
def test_a_cloud_plug_that_does_not_fit_is_read_then_refused_where_it_is_built(
    environ: dict[str, str], variable: Variable, rule: str
) -> None:
    """设置写明云端但不合适时，读设置不报错，造插头时抛 `SettingsError`。
    三种不合适：没设地址（还是本机的）、不在本机却用 http、不在本机又没有密钥。
    报错以该设的变量名开头，带上对应的那句规矩，而且没发出请求。"""
    settings = load_model_settings(environ)
    server = FakeServer([])

    with pytest.raises(SettingsError) as refused:
        connect_model(settings, transport=server.transport, sleep=Waits())

    message = str(refused.value)
    assert message.startswith(f"{variable.value}: ")
    assert rule in message
    assert server.requests == []


def test_the_refusal_with_a_key_set_does_not_repeat_it() -> None:
    """设了一把假密钥、地址却是不在本机的 http 时，检查拒绝它。
    报错文字里找不到这把密钥，也找不到它开头的那一截。"""
    environ = {**CLOUD, Variable.URL.value: "http://192.0.2.7:8080/v1"}

    with pytest.raises(SettingsError) as refused:
        check_plug(load_model_settings(environ))

    assert KEY not in str(refused.value)
    assert "sk-invented" not in str(refused.value)


def test_a_plug_misspelt_is_refused_already_when_the_settings_are_read() -> None:
    """plug 设置写错（写成 `clowd`）时，读设置这一步就拒绝，报错里点出这个变量名。"""
    with pytest.raises(SettingsError, match=Variable.PLUG.value):
        load_model_settings({**CLOUD, Variable.PLUG.value: "clowd"})


@pytest.mark.parametrize(
    "address",
    ["http://127.0.0.1:8080/v1", "http://localhost:1234/v1", "http://[::1]:8000/v1"],
)
def test_a_cloud_plug_on_this_machine_needs_neither_https_nor_a_key(address: str) -> None:
    """云端插头的地址在本机时（`127.0.0.1`、`localhost`、`::1` 三种写法各一个），
    不用 https 也不用密钥，检查通过。"""
    settings = load_model_settings({Variable.PLUG.value: "cloud", Variable.URL.value: address})

    check_plug(settings)


def test_a_cloud_plug_with_https_and_a_key_fits() -> None:
    """云端插头有 https 地址和一把密钥时，检查通过。"""
    check_plug(load_model_settings(CLOUD))


def test_the_local_plug_takes_any_address_and_no_key() -> None:
    """本机插头配一个 http 的远处地址（`192.0.2.7`）、没有密钥，检查也通过，插头仍是本机的。"""
    settings = load_model_settings({Variable.URL.value: "http://192.0.2.7:8080"})

    check_plug(settings)
    assert settings.plug is Plug.LOCAL


def test_the_names_of_this_machine_are_these_three() -> None:
    """代表「本机」的地址名正好是三个：`127.0.0.1`、`localhost`、`::1`。"""
    assert frozenset({"127.0.0.1", "localhost", "::1"}) == LOOPBACK_HOSTS


def test_settings_that_are_not_settings_are_a_mistake_of_the_caller() -> None:
    """检查时传进去的不是设置对象（给的是字典），抛 `TypeError`，这是调用方的错。"""
    with pytest.raises(TypeError):
        check_plug({"plug": "cloud"})  # type: ignore[arg-type]


# --- 造出对的插头，并包上重试 -------------------------------------------------------


@pytest.mark.parametrize(
    ("environ", "path", "answer"),
    [
        ({}, "/api/chat", json_response(200, chat_reply("from the plug"))),
        (CLOUD, "/v1/chat/completions", json_response(200, completion("from the plug"))),
    ],
    ids=["local", "cloud"],
)
def test_the_plug_chosen_is_built_and_wrapped_in_retries(
    environ: dict[str, str], path: str, answer: httpx.Response
) -> None:
    """本机和云端各试一次：造出的是包了重试的插头，请求发到各自的路径。
    第一次回 503，等 0.5 秒后第二次成功，拿到回复「from the plug」。"""
    settings = dataclasses.replace(load_model_settings(environ), retry_wait_seconds=0.5)
    busy = json_response(503, {"error": "busy"})
    server = FakeServer([busy, answer])
    waits = Waits()

    model = connect_model(settings, transport=server.transport, sleep=waits)

    assert isinstance(model, RetryingModel)
    assert model.chat(HELLO).text == "from the plug"
    assert [request.url.path for request in server.requests] == [path, path]
    assert waits.seconds == [0.5]


def test_the_cloud_plug_sends_the_key_as_a_bearer_token() -> None:
    """云端插头把密钥放在 `Authorization: Bearer` 头里，
    请求发到 `https://api.example.com/v1/chat/completions`。"""
    server = FakeServer([json_response(200, completion())])

    connect_model(load_model_settings(CLOUD), transport=server.transport, sleep=Waits()).chat(HELLO)

    assert server.requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert str(server.requests[0].url) == "https://api.example.com/v1/chat/completions"


def test_the_assembled_cloud_plug_waits_as_a_429_asks_and_does_not_retry_a_refused_key() -> None:
    """先回 429 并要求等 2 秒，等完再问，第二次回 401（密钥被拒）。
    等待 2 秒一次，401 不再重试，报 `SERVER_ERROR` 带状态码 401，共发出 2 个请求。"""
    settings = load_model_settings(CLOUD)
    limited = httpx.Response(
        429, headers={"Retry-After": "2"}, content=b'{"error": {"message": "slow down"}}'
    )
    refused = json_response(401, error_body("Incorrect API key provided"))
    server = FakeServer([limited, refused, json_response(200, completion("never"))])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        connect_model(settings, transport=server.transport, sleep=waits).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert caught.value.status == 401
    assert waits.seconds == [2.0]
    assert len(server.requests) == 2


@pytest.mark.parametrize("environ", [{}, CLOUD], ids=["local", "cloud"])
def test_building_either_plug_sends_nothing(environ: dict[str, str]) -> None:
    """本机和云端两种插头，只造出来都不发出请求。"""
    server = FakeServer([])

    connect_model(load_model_settings(environ), transport=server.transport, sleep=Waits())

    assert server.requests == []


def test_settings_built_in_code_are_checked_the_same_way() -> None:
    """在代码里直接造的设置，也照同样的规矩检查。
    云端的 https 地址没有密钥时拒绝，报错点出密钥变量；换上一把假密钥就能造出来。"""
    settings = ModelSettings(plug=Plug.CLOUD, base_url="https://api.example.com/v1")

    with pytest.raises(SettingsError, match=Variable.KEY.value):
        connect_model(settings)
    connect_model(dataclasses.replace(settings, api_key=Secret(KEY)))
