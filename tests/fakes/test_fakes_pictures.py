"""这个文件测两个假模型怎么回答带图片的调用。

照剧本回答的假模型，遇到带图片的调用也取同一份剧本的下一步，并记下图片。
按种类分开回答的假模型，带图片的调用都取自己的一份剧本。这份用完再调用，测试就失败。
不带图片的调用和以前一样。它存在是为了防假模型把读截图的调用接错、记漏。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction.reply_table import REPLY_TABLE
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    Picture,
    PictureKind,
    Role,
)
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import RecordedCall, ScriptedModel, ScriptExhaustedError

PNG = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
JPEG = Picture(b"\xff\xd8\xff\xe0 invented", PictureKind.JPEG)
ASKED = [Message(Role.SYSTEM, "Read the invented card."), Message(Role.USER, "Read it.")]
PARAMETERS = ModelParameters(
    temperature=0.0, top_p=1.0, max_reply_tokens=32, context_tokens=512, timeout_seconds=3
)


def read(model: ModelPort, *pictures: Picture) -> str:
    """这个函数只通过模型接口去读图片，顺便证明假模型对得上这个接口。"""
    return model.chat_with_pictures(ASKED, list(pictures)).text


def test_the_scripted_model_records_the_pictures_and_takes_the_same_script() -> None:
    """带图片的调用和普通调用共用一份剧本，依次取到「read」和「chatted」。

    带图片的那次记下了两张图片和参数，普通那次的图片是空的。
    """
    model = ScriptedModel(["read", "chatted"])

    assert model.chat_with_pictures(ASKED, [PNG, JPEG], parameters=PARAMETERS).text == "read"
    assert model.chat([Message(Role.USER, "hello")]).text == "chatted"

    assert model.calls == [
        RecordedCall(tuple(ASKED), None, PARAMETERS, (PNG, JPEG)),
        RecordedCall((Message(Role.USER, "hello"),), None, None),
    ]
    assert model.calls[1].pictures == ()
    assert model.steps_left == 0


def test_the_scripted_model_raises_a_scripted_error_for_a_call_with_pictures() -> None:
    """剧本这一步是错误时，带图片的调用抛出的就是那个错误对象。"""
    error = ModelError(ModelErrorKind.TIMED_OUT, "slow")
    model = ScriptedModel([error])

    with pytest.raises(ModelError) as caught:
        read(model, PNG)

    assert caught.value is error


def test_a_call_with_pictures_past_the_script_fails_the_test() -> None:
    """剧本只有一步，第二次带图片的调用抛出「剧本用完」的错，错误信息里写着「with pictures」。"""
    model = ScriptedModel(["one"])
    read(model, PNG)

    with pytest.raises(ScriptExhaustedError, match="with pictures"):
        read(model, PNG)


def test_the_scripted_model_refuses_a_call_in_the_wrong_shape_without_taking_a_step() -> None:
    """形状不对的带图片调用要被拒，而且不取剧本的步。

    两种：最后一条消息不是用户发的；图片是空的。拒绝后什么都没记，剧本还剩 1 步。
    """
    model = ScriptedModel(["kept"])

    with pytest.raises(ValueError):
        model.chat_with_pictures([Message(Role.SYSTEM, "Read it.")], [PNG])
    with pytest.raises(ValueError):
        model.chat_with_pictures(ASKED, [])

    assert model.calls == []
    assert model.steps_left == 1


def test_the_routed_model_answers_calls_with_pictures_from_their_own_script() -> None:
    """带图片的调用取 `pictures` 那份剧本，和穿插进来的抽取调用互不影响。

    两次带图片的调用依次得到「read one」「read two」，抽取调用得到「[]」。
    """
    model = RoutedModel(pictures=["read one", "read two"], extraction=["[]"])

    assert read(model, PNG) == "read one"
    assert model.chat(ASKED, reply_schema=REPLY_TABLE).text == "[]"
    assert read(model, JPEG) == "read two"

    assert [call.pictures for call in model.pictures.calls] == [(PNG,), (JPEG,)]
    assert len(model.extraction.calls) == 1
    assert model.screen.calls == []


def test_the_routed_model_with_no_pictures_scripted_fails_a_call_with_pictures() -> None:
    """没有给图片剧本时，带图片的调用抛出「剧本用完」的错，测试失败。"""
    model = RoutedModel()

    with pytest.raises(ScriptExhaustedError):
        read(model, PNG)
