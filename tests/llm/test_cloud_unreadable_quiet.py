"""这个文件测云端回了读不懂的内容时，服务端写的话不会漏进报错信息。

服务端回状态码 200，内容却读不懂。用云端或 DeepSeek 插头时，
报错只说是哪一种失败、状态码是多少，不带服务端写的任何字。
报错文字里没有，试用脚本打印出来的也没有。
同一个类换成本机插头的设置，仍然留着回话的开头，和本机插头一贯的做法一样。
它存在是为了防止云端回的内容被打印出来，甚至带出不该露的东西。值都是编的。
"""

from __future__ import annotations

import dataclasses
import io

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role, ToolSpec
from ledger_hand.settings import ModelSettings, Plug
from scripts import try_assistant
from tests.ledger.test_cards_to_the_ledger import taking
from tests.llm.fake_cloud import CLOUD_SETTINGS
from tests.llm.fake_deepseek import deepseek_settings
from tests.llm.fake_server import mock_transport

MARKER = "INVENTED-MARKER-7Q3"
HELLO = [Message(Role.USER, "Greet the invented baker.")]
TOOL = ToolSpec(
    name="invented_tool",
    description="An invented tool.",
    parameters={"type": "object", "properties": {}},
)

CLOUD_PLUGS: dict[str, ModelSettings] = {
    "cloud": dataclasses.replace(CLOUD_SETTINGS, plug=Plug.CLOUD),
    "deepseek": deepseek_settings(),
}


def unreadable(request: httpx.Request) -> httpx.Response:
    """造出一份状态码 200 但读不懂的回答，里面夹着一个标记字符串。"""
    return httpx.Response(200, text=f"<html>{MARKER} this is not the answer</html>")


def model(settings: ModelSettings) -> CloudModel:
    """造出用 `settings` 的云端插头，它收到的永远是读不懂的回答。"""
    return CloudModel(settings, transport=mock_transport(unreadable))


def every_text_of(error: ModelError) -> str:
    """把错误能显示出来的几种文字拼成一串，方便查标记在不在里面。"""
    return " ".join((str(error), repr(error), error.message, error.snippet or ""))


@pytest.mark.parametrize("plug", list(CLOUD_PLUGS))
def test_a_chat_reply_not_read_leaves_nothing_of_it_in_the_error(plug: str) -> None:
    """普通问答读不懂回答时，报 `MALFORMED_REPLY`，状态码 200，不留回话开头。
    标记字符串在错误的任何文字里都找不到。云端和 DeepSeek 两个插头各试一次。"""
    with pytest.raises(ModelError) as caught:
        model(CLOUD_PLUGS[plug]).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY
    assert caught.value.status == 200
    assert caught.value.snippet is None
    assert MARKER not in every_text_of(caught.value)


@pytest.mark.parametrize("plug", list(CLOUD_PLUGS))
def test_a_tool_reply_not_read_leaves_nothing_of_it_in_the_error(plug: str) -> None:
    """交工具的调用读不懂回答时，同样报 `MALFORMED_REPLY`，不留回话开头。
    标记字符串在错误的任何文字里都找不到。云端和 DeepSeek 两个插头各试一次。"""
    with pytest.raises(ModelError) as caught:
        model(CLOUD_PLUGS[plug]).chat_with_tools(HELLO, [TOOL])

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY
    assert caught.value.snippet is None
    assert MARKER not in every_text_of(caught.value)


@pytest.mark.parametrize("plug", list(CLOUD_PLUGS))
def test_the_try_out_script_prints_nothing_of_it(plug: str) -> None:
    """试用脚本遇到读不懂的回答，退出状态是 1，打印出「failure: ModelError」。
    打印的内容里没有标记字符串。云端和 DeepSeek 两个插头各试一次。"""
    out = io.StringIO()

    status = try_assistant.main(
        ["2026年11月20号14点在OKX买了0.1个ETH"],
        out=out,
        model=model(CLOUD_PLUGS[plug]),
        ledger=taking(),
        max_steps=6,
    )

    printed = out.getvalue()
    assert status == 1
    assert "failure: ModelError" in printed
    assert MARKER not in printed


def test_the_same_class_with_the_local_plug_still_keeps_the_beginning() -> None:
    """同一个类用本机插头的设置（没改 `plug` 的那份）时，报错里仍留着回话开头。
    能找到标记字符串。这是本机插头一贯的做法，没有被改掉。"""
    with pytest.raises(ModelError) as caught:
        model(CLOUD_SETTINGS).chat(HELLO)

    assert CLOUD_SETTINGS.plug is Plug.LOCAL
    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY
    assert MARKER in (caught.value.snippet or "")
