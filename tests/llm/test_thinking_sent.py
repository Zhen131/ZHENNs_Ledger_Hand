"""这个文件测「让模型先想」的设置，两种插头各怎么发。
设置有三档：开、关、由模型定。
本机插头把 Ollama 顶层的 `think` 字段，开时发成 true，关时发成 false，每种调用都带。
由模型定时不发这个字段，请求内容和没有这个设置时一样。云端插头不管设置怎样都不发。
它存在是为了防字段发错、多发，或悄悄改了别的内容。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.ollama_request import THINK_VALUES, chat_body, picture_body
from ledger_hand.ports import Message, ModelParameters, Picture, PictureKind, Role
from ledger_hand.settings import Thinking
from tests.llm.fake_cloud import CLOUD_SETTINGS, completion
from tests.llm.fake_server import SETTINGS, FakeServer, chat_reply, json_response

ASKED = [Message(Role.USER, "Which fruit did the invented stall sell most?")]
PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
SCHEMA = {"type": "object", "properties": {"fruit": {"type": "string"}}}
PARAMETERS = ModelParameters(
    temperature=0.0, top_p=1.0, max_reply_tokens=64, context_tokens=2048, timeout_seconds=5.0
)
SENT = {Thinking.ON: True, Thinking.OFF: False}


def local(thinking: Thinking, server: FakeServer) -> OllamaModel:
    """造出对着假服务器、设置了 `think` 的本机插头。"""
    return OllamaModel(dataclasses.replace(SETTINGS, think=thinking), transport=server.transport)


def sent(server: FakeServer, number: int = 0) -> dict[str, object]:
    """把假服务器收到的第 `number` 个请求（从 0 数）的内容读成字典。"""
    body = server.sent_json(number)
    assert isinstance(body, dict)
    return body


def test_on_and_off_are_sent_as_true_and_false() -> None:
    """开发成 true、关发成 false，由模型定不在发送的对照表里。"""
    assert THINK_VALUES == SENT
    assert Thinking.MODEL not in THINK_VALUES


@pytest.mark.parametrize("thinking", [Thinking.ON, Thinking.OFF])
def test_the_local_plug_sends_on_and_off_with_every_call(thinking: Thinking) -> None:
    """设置为开或关时，发 3 种调用：普通的、带回答格式和参数的、带图片的。
    每个请求的 `think` 字段，开时是 true，关时是 false。"""
    server = FakeServer([json_response(200, chat_reply()) for _ in range(3)])
    model = local(thinking, server)

    model.chat(ASKED)
    model.chat(ASKED, reply_schema=SCHEMA, parameters=PARAMETERS)
    model.chat_with_pictures(ASKED, [PICTURE])

    for number in range(3):
        assert sent(server, number)["think"] is SENT[thinking]


def test_the_local_plug_sends_no_think_field_for_model() -> None:
    """设置为由模型定时，3 种调用的请求里都没有 `think`。
    字段只有模型、消息、`stream`、选项，带回答格式的多一个 `format`。"""
    server = FakeServer([json_response(200, chat_reply()) for _ in range(3)])
    model = local(Thinking.MODEL, server)

    model.chat(ASKED)
    model.chat(ASKED, reply_schema=SCHEMA)
    model.chat_with_pictures(ASKED, [PICTURE])

    assert set(sent(server, 0)) == {"model", "messages", "stream", "options"}
    assert set(sent(server, 1)) == {"model", "messages", "stream", "options", "format"}
    assert set(sent(server, 2)) == {"model", "messages", "stream", "options"}


def test_for_model_the_body_is_the_bytes_it_is_without_the_setting() -> None:
    """由模型定时写出的请求内容，和完全不传这个设置时相同。
    字段顺序是模型、消息、`stream`、选项、`format`。"""
    with_setting = chat_body("m", ASKED, SCHEMA, PARAMETERS, thinking=Thinking.MODEL)
    without = chat_body("m", ASKED, SCHEMA, PARAMETERS)

    assert with_setting == without
    assert list(with_setting) == ["model", "messages", "stream", "options", "format"]


@pytest.mark.parametrize("thinking", [Thinking.ON, Thinking.OFF])
def test_the_think_field_is_the_only_difference_it_makes(thinking: Thinking) -> None:
    """设置为开或关时，请求内容比由模型定时只多一个 `think` 字段，别的都相同。
    普通调用和带图片的调用各查一遍。"""
    for build in (
        lambda t: chat_body("m", ASKED, SCHEMA, PARAMETERS, thinking=t),
        lambda t: picture_body("m", ASKED, [PICTURE], PARAMETERS, thinking=t),
    ):
        thinking_body, plain = build(thinking), build(Thinking.MODEL)
        assert thinking_body.pop("think") is SENT[thinking]
        assert thinking_body == plain


@pytest.mark.parametrize("thinking", ["on", True, None])
def test_a_thinking_setting_that_is_not_one_is_refused(thinking: object) -> None:
    """设置不是 `Thinking`（字符串「on」、`True`、`None`）时，报 `TypeError`，
    信息里有「thinking must be a Thinking」。"""
    with pytest.raises(TypeError, match="thinking must be a Thinking"):
        chat_body("m", ASKED, None, PARAMETERS, thinking=thinking)  # type: ignore[arg-type]


@pytest.mark.parametrize("thinking", list(Thinking))
def test_the_cloud_plug_never_sends_a_think_field(thinking: Thinking) -> None:
    """云端插头不管设置是开、关还是由模型定，发 2 次调用。
    请求里都没有 `think` 和 `thinking` 字段，请求的原文里也没有「think」。"""
    server = FakeServer([json_response(200, completion()) for _ in range(2)])
    settings = dataclasses.replace(CLOUD_SETTINGS, think=thinking)
    model = CloudModel(settings, transport=server.transport)

    model.chat(ASKED)
    model.chat(ASKED, reply_schema=SCHEMA, parameters=PARAMETERS)

    for number in range(2):
        body = sent(server, number)
        assert "think" not in body
        assert "thinking" not in body
        assert "think" not in server.requests[number].content.decode("utf-8")
