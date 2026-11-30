"""这个文件测按设置造出的读截图插头：它把截图交给识图模型去看。

它是本机插头，只是把抽取用的模型换成识图模型；
地址、思考开关、等待时限和重试次数都照设置。
设置里选了云端插头的，在造出或发出任何东西之前就拒绝，并点出 plug 这个设置。
它存在是为了防止截图被发到云端，或者识图用错了模型和时限。名字和地址都是编的。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.llm.connect import connect_vision_model
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    Picture,
    PictureKind,
    Role,
)
from ledger_hand.settings import Plug, SettingsError, Thinking
from tests.llm.fake_cloud import CLOUD_SETTINGS
from tests.llm.fake_server import SETTINGS, FakeServer, chat_reply, json_response

PICTURE = Picture(b"\xff\xd8\xff\xe0 invented", PictureKind.JPEG)
ASKED = [Message(Role.USER, "Read the invented card.")]
VISION = dataclasses.replace(
    SETTINGS,
    model="invented-text:7b",
    vision_model="invented-vl:8b",
    base_url="http://127.0.0.1:12345",
    think=Thinking.OFF,
    timeout_seconds=33.0,
    retries=1,
    retry_wait_seconds=0.5,
)


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def test_the_vision_model_is_asked_at_the_settings_address_with_their_thinking() -> None:
    """识图请求发到设置里的地址的 `/api/chat`，用的是识图模型，思考关掉。
    读取时限是设置里的 33 秒，回复记录里的模型名是识图模型，插头是包了重试的。"""
    server = FakeServer([json_response(200, chat_reply("Card: invented", model="invented-vl:8b"))])

    model = connect_vision_model(VISION, transport=server.transport)
    reply = model.chat_with_pictures(ASKED, [PICTURE])

    assert isinstance(model, RetryingModel)
    (request,) = server.requests
    assert str(request.url) == "http://127.0.0.1:12345/api/chat"
    body = server.sent_json()
    assert isinstance(body, dict)
    assert body["model"] == "invented-vl:8b"
    assert body["think"] is False
    assert request.extensions["timeout"]["read"] == 33.0
    assert reply.record.model == "invented-vl:8b"


def test_the_retries_are_the_settings() -> None:
    """设置是重试 1 次、等 0.5 秒。第一次回 503 后，等 0.5 秒再问，
    第二次拿到回复「Card: invented」。"""
    busy = json_response(503, {"error": "busy"})
    server = FakeServer([busy, json_response(200, chat_reply("Card: invented"))])
    waits = Waits()

    reply = connect_vision_model(
        VISION, transport=server.transport, sleep=waits
    ).chat_with_pictures(ASKED, [PICTURE])

    assert reply.text == "Card: invented"
    assert waits.seconds == [0.5]


def test_with_no_retries_in_the_settings_a_busy_server_is_said_at_once() -> None:
    """设置里重试 0 次时，服务端回 503，马上报 `SERVER_ERROR`，一次都不等。"""
    server = FakeServer([json_response(503, {"error": "busy"})])
    waits = Waits()
    settings = dataclasses.replace(VISION, retries=0)

    with pytest.raises(ModelError) as caught:
        connect_vision_model(settings, transport=server.transport, sleep=waits).chat_with_pictures(
            ASKED, [PICTURE]
        )

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert waits.seconds == []


def test_settings_that_choose_the_cloud_plug_are_refused_naming_the_plug_setting() -> None:
    """设置选了云端插头时，抛 `SettingsError`，话以「LEDGER_HAND_MODEL_PLUG is cloud」开头，
    并说明识图只走本机（`local plug only`）；没发出任何请求。"""
    server = FakeServer([])
    cloud = dataclasses.replace(CLOUD_SETTINGS, plug=Plug.CLOUD)

    with pytest.raises(SettingsError) as caught:
        connect_vision_model(cloud, transport=server.transport)

    said = str(caught.value)
    assert said.startswith("LEDGER_HAND_MODEL_PLUG is cloud")
    assert "local plug only" in said
    assert server.requests == []


def test_the_settings_must_be_settings() -> None:
    """传进去的不是设置对象（给的是字典），抛 `TypeError`。"""
    with pytest.raises(TypeError):
        connect_vision_model({"plug": "local"})  # type: ignore[arg-type]
