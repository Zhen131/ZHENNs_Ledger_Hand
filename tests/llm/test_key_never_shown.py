"""这个文件测密钥永远不露面：打印设置时没有，各种失败的报错里也没有。
这里的假服务器故意使坏：把收到的 Authorization 头写进回答和它抛的错。
它存在是为了防密钥漏进报错信息，被打印出来或写进日志。
第一条测试先确认密钥真的发出去了，免得别的测试因为根本没发而白白通过。
"""

from __future__ import annotations

import httpx
import pytest

from ledger_hand.llm.local import connect_local_model
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.ollama_identity import ask_identity
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from ledger_hand.settings import ModelSettings, Secret, Variable, load_model_settings
from tests.llm.fake_server import Pieces, mock_transport

KEY = "sk-invented-9f8e7d6c5b4a39281706"
SETTINGS = ModelSettings(api_key=Secret(KEY), retries=0, retry_wait_seconds=0.0)
HELLO = [Message(Role.USER, "hello")]


def echoing(kind: ModelErrorKind) -> httpx.MockTransport:
    """造出一个假服务器：按 `kind` 这种失败的样子出错，并把收到的 Authorization 头写进去。"""

    def answer(request: httpx.Request) -> httpx.Response:
        sent = request.headers.get("authorization", "")
        # 一次在开头，一次正好跨过取回话开头的 200 个字符处。
        long_echo = (sent + "x" * 150 + sent + "y" * 50).encode()
        if kind is ModelErrorKind.UNREACHABLE:
            raise httpx.ConnectError(f"refused while sending {sent}")
        if kind is ModelErrorKind.TIMED_OUT:
            raise httpx.ReadTimeout(f"timed out holding {sent}")
        statuses = {
            ModelErrorKind.MODEL_NOT_FOUND: 404,
            ModelErrorKind.RATE_LIMITED: 429,
            ModelErrorKind.SERVER_ERROR: 500,
            ModelErrorKind.MALFORMED_REPLY: 200,
        }
        if kind is ModelErrorKind.MODEL_NOT_FOUND:
            body = f'{{"error": "model not found for {sent}"}}'.encode()
            return httpx.Response(404, content=body)
        return httpx.Response(statuses[kind], content=long_echo)

    return mock_transport(answer)


def every_text_of(error: ModelError) -> list[str]:
    """把一个错误能被看到的所有文字都收起来：`str`、`repr`、信息、回话开头和各个参数。"""
    return [str(error), repr(error), error.message, error.snippet or "", *map(str, error.args)]


def test_the_key_is_really_sent() -> None:
    """一把假密钥发出的请求里，`authorization` 头是「Bearer 密钥」。"""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(500)

    with pytest.raises(ModelError):
        OllamaModel(SETTINGS, transport=mock_transport(answer)).chat(HELLO)
    assert seen == [f"Bearer {KEY}"]


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_no_kind_of_failure_shows_the_key(
    kind: ModelErrorKind, capsys: pytest.CaptureFixture[str]
) -> None:
    """六种失败（连不上、超时、没有这个模型、被限流、服务器出错、回答格式不对）各来一次。
    错误的各种文字里，没有整把密钥，也没有密钥的前 12 个字符；打印出来的也没有。"""
    with pytest.raises(ModelError) as caught:
        OllamaModel(SETTINGS, transport=echoing(kind)).chat(HELLO)
    error = caught.value
    print(error)
    print(repr(error))

    assert error.kind is kind
    for text in every_text_of(error):
        assert KEY not in text
        assert KEY[:12] not in text
    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err


def test_a_connection_that_breaks_off_while_echoing_the_key_does_not_show_it() -> None:
    """回答来了 `{` 之后连接断开，断开的报错里写着收到的密钥。
    错误的各种文字里都没有这把密钥。"""

    def answer(request: httpx.Request) -> httpx.Response:
        sent = request.headers["authorization"]
        broken = Pieces([b"{"], then=httpx.RemoteProtocolError(f"peer closed after {sent}"))
        return httpx.Response(200, stream=broken)

    with pytest.raises(ModelError) as caught:
        OllamaModel(SETTINGS, transport=mock_transport(answer)).chat(HELLO)

    assert all(KEY not in text for text in every_text_of(caught.value))


def test_the_retrying_model_does_not_show_the_key_either() -> None:
    """包上重试（重试 2 次）的本机模型，一直遇到写回密钥的 500 错误。
    最后抛出的错误的各种文字里没有密钥。"""
    settings = ModelSettings(api_key=Secret(KEY), retries=2, retry_wait_seconds=0.0)
    model = connect_local_model(
        settings, transport=echoing(ModelErrorKind.SERVER_ERROR), sleep=lambda _: None
    )

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)

    assert all(KEY not in text for text in every_text_of(caught.value))


def test_asking_who_the_server_is_does_not_show_the_key() -> None:
    """问服务器「你是谁」时遇到写回密钥的 500 错误，
    抛出的错误的各种文字里没有密钥。"""
    with pytest.raises(ModelError) as caught:
        ask_identity(SETTINGS, transport=echoing(ModelErrorKind.SERVER_ERROR))

    assert all(KEY not in text for text in every_text_of(caught.value))


def test_printing_the_settings_does_not_show_the_key(capsys: pytest.CaptureFixture[str]) -> None:
    """打印设置、设置的 `repr`、密钥对象本身和它的两种字符串形式，输出里都没有密钥。
    输出里有占位符 `<hidden>`。"""
    loaded = load_model_settings({Variable.KEY.value: KEY})

    print(loaded)
    print(repr(loaded))
    print(loaded.api_key)
    print(f"{loaded.api_key!r} {loaded.api_key!s}")

    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err
    assert "<hidden>" in printed.out


def test_the_plug_itself_does_not_show_the_key() -> None:
    """本机插头的 `repr`，以及它所有属性的 `repr`，里面都没有密钥。"""
    plug = OllamaModel(SETTINGS)

    assert KEY not in repr(plug)
    assert KEY not in repr(vars(plug))
