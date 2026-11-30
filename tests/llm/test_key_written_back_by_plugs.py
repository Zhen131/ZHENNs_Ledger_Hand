"""这个文件测密钥不露面：服务器把密钥换成转义的写法写回来，两种插头都测。
这把假密钥里有引号和反斜杠，JSON 字符串写它们时前面要加反斜杠。
假服务器把收到的密钥，按 5 种写法写进回答和它抛的错。
5 种是原样、JSON、JSON 里再套 JSON、百分号编码、HTML 转义。
它存在是为了防密钥换了写法就漏出来，无论哪种失败，报错文字里都不许有。
有一条测试先确认密钥真的发出去了，免得别的测试因为没发而白白通过。
"""

from __future__ import annotations

import dataclasses
import html
import json
import urllib.parse
from collections.abc import Callable

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, ModelPort, Role
from ledger_hand.settings import ModelSettings, Secret
from tests.llm.fake_cloud import CLOUD_SETTINGS
from tests.llm.fake_server import mock_transport

KEY = 'sk-invented-"quote\\back-0123456789'
HELLO = [Message(Role.USER, "hello")]


def json_string(text: str) -> str:
    """把一段文字写成 JSON 字符串里的样子，去掉两头的引号。"""
    return json.dumps(text)[1:-1]


# 密钥可能被写回来的 5 种写法，其中包括原样。
FORMS = {
    "as sent": KEY,
    "json": json_string(KEY),
    "json in json": json_string(json_string(KEY)),
    "percent-encoded": urllib.parse.quote(KEY, safe=""),
    "html": html.escape(KEY),
}

Build = Callable[[httpx.BaseTransport], ModelPort]


def local(transport: httpx.BaseTransport) -> ModelPort:
    """造出带假密钥、不重试的本机插头，请求走传进来的假传输层。"""
    settings = ModelSettings(api_key=Secret(KEY), retries=0, retry_wait_seconds=0.0)
    return OllamaModel(settings, transport=transport)


def cloud(transport: httpx.BaseTransport) -> ModelPort:
    """造出带假密钥的云端插头，请求走传进来的假传输层。"""
    settings = dataclasses.replace(CLOUD_SETTINGS, api_key=Secret(KEY))
    return CloudModel(settings, transport=transport)


PLUGS = {"local": local, "cloud": cloud}


def sent_key(request: httpx.Request) -> str:
    """从请求的 `authorization` 头里取出密钥，去掉前面的「Bearer 」。"""
    return request.headers["authorization"].removeprefix("Bearer ")


def echoing(status: int, form: str) -> httpx.MockTransport:
    """造出一个假服务器：回 `status` 状态码，把收到的密钥按 `form` 写法写回两次。"""

    def answer(request: httpx.Request) -> httpx.Response:
        assert sent_key(request) == KEY
        written = FORMS[form]
        # 一次整段写，一次在取回话开头的截断处附近。写法原样放进内容，
        # 所以 JSON 写法的密钥放在 JSON 内容里仍然是合法的。
        said = f"Incorrect API key provided: {written}. " + "x" * 120 + written
        body = '{"error": {"message": "' + said + '", "code": "invalid_api_key"}}'
        return httpx.Response(status, content=body.encode("utf-8"))

    return mock_transport(answer)


def raising(make: Callable[[str], Exception], form: str) -> httpx.MockTransport:
    """造出一个假服务器：一收到请求就抛 `make` 造的异常，
    异常的话里带着 `form` 写法的密钥。"""

    def answer(request: httpx.Request) -> httpx.Response:
        assert sent_key(request) == KEY
        raise make(f"failed while sending Bearer {FORMS[form]}")

    return mock_transport(answer)


def every_text_of(error: ModelError) -> list[str]:
    """把一个错误能被看到的所有文字都收起来：`str`、`repr`、信息、回话开头和各个参数。"""
    return [str(error), repr(error), error.message, error.snippet or "", *map(str, error.args)]


def assert_no_form_of_the_key(error: ModelError) -> None:
    """要求错误的各种文字里，一种写法的密钥都没有。"""
    for text in every_text_of(error):
        for form, written in FORMS.items():
            assert written not in text, (form, text)


@pytest.mark.parametrize("plug", list(PLUGS))
def test_the_key_with_a_quote_and_a_backslash_is_really_sent(plug: str) -> None:
    """本机和云端两种插头，在收到 500 时，
    发出的 `authorization` 头里都带着这把含引号和反斜杠的假密钥。"""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(sent_key(request))
        return httpx.Response(500)

    with pytest.raises(ModelError):
        PLUGS[plug](mock_transport(answer)).chat(HELLO)

    assert seen == [KEY]


@pytest.mark.parametrize("form", list(FORMS))
@pytest.mark.parametrize("status", [200, 400, 401, 403, 404, 429, 500])
@pytest.mark.parametrize("plug", list(PLUGS))
def test_no_answer_that_writes_the_key_back_shows_it(plug: str, status: int, form: str) -> None:
    """服务器回 200、400、401、403、404、429、500 之一，错误对象的信息里写回密钥，
    共 5 种写法。两种插头抛的错，各种文字里都没有任何一种写法的密钥，回话开头里有 `<hidden>`。"""
    with pytest.raises(ModelError) as caught:
        PLUGS[plug](echoing(status, form)).chat(HELLO)

    assert_no_form_of_the_key(caught.value)
    assert "<hidden>" in (caught.value.snippet or "")


@pytest.mark.parametrize("form", list(FORMS))
@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (httpx.ConnectError, ModelErrorKind.UNREACHABLE),
        (httpx.ReadTimeout, ModelErrorKind.TIMED_OUT),
        (httpx.RemoteProtocolError, ModelErrorKind.SERVER_ERROR),
    ],
)
@pytest.mark.parametrize("plug", list(PLUGS))
def test_no_connection_error_that_writes_the_key_back_shows_it(
    plug: str, make: Callable[[str], Exception], kind: ModelErrorKind, form: str
) -> None:
    """连接出错时，出错的话里带着 5 种写法之一的密钥：
    连不上、超时、对方中途断开。错误类别分别是 `UNREACHABLE`、`TIMED_OUT`、`SERVER_ERROR`，
    各种文字里都没有任何一种写法的密钥。"""
    with pytest.raises(ModelError) as caught:
        PLUGS[plug](raising(make, form)).chat(HELLO)

    assert caught.value.kind is kind
    assert_no_form_of_the_key(caught.value)
