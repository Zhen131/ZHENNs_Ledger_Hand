"""这个文件测云端插头收到带图片的调用时怎么回应：在发出任何请求之前就拒绝。

云端插头不发图片。这个拒绝是调用方用错了，不属于六种模型失败。
所以不重试，包上程序实际用的重试外壳也一样。
拒绝的话里要点出选插头的那个设置，让用户知道怎么改。
它存在是为了防止图片被悄悄发到云端，或者拒绝被当成临时故障反复重试。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.llm.cloud import NO_PICTURES, CloudModel
from ledger_hand.llm.connect import connect_model
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import Message, ModelError, Picture, PictureKind, Role
from ledger_hand.settings import Plug, Variable
from tests.llm.fake_cloud import CLOUD_SETTINGS
from tests.llm.fake_server import FakeServer

PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
ASKED = [Message(Role.USER, "Read the invented card.")]
CLOUD = dataclasses.replace(CLOUD_SETTINGS, plug=Plug.CLOUD, retries=3, retry_wait_seconds=1.0)


class Waits:
    """假的等待函数：不真等，只记下每次要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def test_the_cloud_plug_refuses_pictures_before_sending_anything() -> None:
    """云端插头收到带一张图片的调用时，抛出 `ValueError`，不是 `ModelError`。
    抛出的话就是 `NO_PICTURES`，而且一个请求都没发出。"""
    server = FakeServer([])

    with pytest.raises(ValueError) as caught:
        CloudModel(CLOUD, transport=server.transport).chat_with_pictures(ASKED, [PICTURE])

    assert not isinstance(caught.value, ModelError)
    assert str(caught.value) == NO_PICTURES
    assert server.requests == []


def test_the_refusal_names_the_plug_setting_and_the_local_plug() -> None:
    """拒绝的话里写着选插头的那个设置名 `LEDGER_HAND_MODEL_PLUG`，
    写着本机插头的取值，也写着「sends no pictures」。"""
    assert Variable.PLUG.value in NO_PICTURES
    assert "LEDGER_HAND_MODEL_PLUG" in NO_PICTURES
    assert Plug.LOCAL.value in NO_PICTURES
    assert "sends no pictures" in NO_PICTURES


def test_wrapped_as_the_program_wraps_it_the_refusal_is_raised_once_with_no_wait() -> None:
    """插头像程序里那样包上重试外壳时，设置是重试 3 次、第一次等 1 秒。
    拒绝只抛出一次，没发出请求，一秒也没等。"""
    server = FakeServer([])
    waits = Waits()
    model = connect_model(CLOUD, transport=server.transport, sleep=waits)
    assert isinstance(model, RetryingModel)

    with pytest.raises(ValueError, match="sends no pictures"):
        model.chat_with_pictures(ASKED, [PICTURE])

    assert server.requests == []
    assert waits.seconds == []


@pytest.mark.parametrize(
    "pictures", [[], [PICTURE.data], "not pictures"], ids=["none", "bytes", "text"]
)
def test_the_refusal_comes_first_whatever_the_pictures(pictures: object) -> None:
    """图片参数是空列表、装着一段字节的列表、一句文字这三种怪样子时，也一律先拒绝。
    三种都抛出同一个 `ValueError`，没发出请求。"""
    server = FakeServer([])

    with pytest.raises(ValueError, match="sends no pictures"):
        CloudModel(CLOUD, transport=server.transport).chat_with_pictures(
            ASKED,
            pictures,  # type: ignore[arg-type]
        )

    assert server.requests == []
