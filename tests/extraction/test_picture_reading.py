"""这个文件测「念截图」这一步：把截图交给看图模型，取回它念出的文字。
模型是照剧本回答的假模型，图只是编的一小段 PNG 开头，不是真图。
它存在是为了防四种错。
发给模型的消息不对；念出的字被改动；
被截断的回答当成念成功；模型出错时丢了错误。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction.picture_prompt import PicturePromptVersion
from ledger_hand.extraction.picture_reading import (
    PictureNotRead,
    PictureRead,
    ReadingProblem,
    read_picture,
)
from ledger_hand.extraction.prompts.read import READ_PROMPT
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelErrorKind,
    ModelReply,
    Picture,
    PictureKind,
    ReplyRecord,
    Role,
)
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import ScriptedModel

PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
READ = "Side: Buy\nPair: SOL/USDT\nFilled: 2 SOL\nPrice: 150 USDT\n"


def record(finish: FinishReason) -> ReplyRecord:
    """这个函数造一条编的调用记录，`finish` 是这次回答的结束原因。"""
    return ReplyRecord(
        model="invented-vl",
        elapsed_seconds=3.5,
        prompt_tokens=1100,
        reply_tokens=40,
        finish=finish,
    )


def test_the_picture_goes_with_the_ask_after_the_instructions() -> None:
    """念截图时发给模型两条消息：系统消息是提示词版本的说明，用户消息是它的请求。
    图跟在这次调用上，没有指定回答格式，也没有额外参数。
    """
    model = ScriptedModel([READ])

    read_picture(PICTURE, model)

    (call,) = model.calls
    assert call.messages == (
        Message(Role.SYSTEM, READ_PROMPT.instructions),
        Message(Role.USER, READ_PROMPT.ask),
    )
    assert call.pictures == (PICTURE,)
    assert call.reply_schema is None
    assert call.parameters is None


def test_what_was_read_comes_back_as_written_with_its_call_and_version() -> None:
    """模型回答正常结束时，念出的文字原样交回，附上调用记录和版本名 `read-1`。"""
    reply = ModelReply(text=READ, record=record(FinishReason.STOPPED))

    reading = read_picture(PICTURE, ScriptedModel([reply]))

    assert reading == PictureRead(READ, (reply.record,), "read-1")


@pytest.mark.parametrize("finish", [FinishReason.STOPPED, FinishReason.NOT_REPORTED])
def test_a_reply_not_marked_cut_off_is_a_reading(finish: FinishReason) -> None:
    """回答的结束原因是「正常结束」或「没报告」时，都当成念成功。
    两组：`STOPPED` 和 `NOT_REPORTED`。
    """
    reply = ModelReply(text=READ, record=record(finish))

    assert isinstance(read_picture(PICTURE, ScriptedModel([reply])), PictureRead)


def test_a_reply_cut_off_is_not_passed_on_and_keeps_its_call() -> None:
    """回答撞到长度上限被截断时，不当成念成功，也不交出那半截文字。
    交回的是没念出来，原因是「截断」，保留这次的调用记录。
    """
    cut = ModelReply(text="Side: Buy\nPair: SO", record=record(FinishReason.LENGTH_LIMIT))

    reading = read_picture(PICTURE, ScriptedModel([cut]))

    assert reading == PictureNotRead(None, (ReadingProblem.CUT_OFF,), (cut.record,), "read-1")
    assert ReadingProblem.CUT_OFF.value == "the reading reached the longest reply and was cut off"


@pytest.mark.parametrize(
    "kind",
    [ModelErrorKind.MALFORMED_REPLY, ModelErrorKind.SERVER_ERROR, ModelErrorKind.UNREACHABLE],
)
def test_a_model_failure_comes_back_with_its_error(kind: ModelErrorKind) -> None:
    """模型接口出错时，交回没念出来，错误原样带着，没有调用记录。
    三种错各一组：回答格式不对、服务端出错、连不上。
    """
    error = ModelError(kind, "invented failure")

    reading = read_picture(PICTURE, ScriptedModel([error]))

    assert isinstance(reading, PictureNotRead)
    assert reading.error is error
    assert reading.problems == ()
    assert reading.calls == ()
    assert reading.version == "read-1"


def test_one_call_is_made_whatever_the_reply() -> None:
    """只问模型一次：第一次回答就是出错，也不会再问第二次。
    剧本有两步，用掉一步，还剩一步。
    """
    model = ScriptedModel([ModelError(ModelErrorKind.MALFORMED_REPLY, "empty"), READ])

    read_picture(PICTURE, model)

    assert model.steps_left == 1


def test_another_version_may_be_handed_in() -> None:
    """传进另一个提示词版本时，用它的说明和请求，结果里写它的版本名。
    这里的版本名是 `read-x`，请求是「Go on.」。
    """
    other = PicturePromptVersion(name="read-x", instructions="Read it all.", ask="Go on.")
    model = ScriptedModel([READ])

    reading = read_picture(PICTURE, model, version=other)

    assert isinstance(reading, PictureRead)
    assert reading.version == "read-x"
    assert model.calls[0].messages[1] == Message(Role.USER, "Go on.")


def test_the_routed_model_reads_from_its_pictures_script() -> None:
    """用「按调用种类分开的假模型」时，念截图取的是它为图片准备的那份剧本。
    抽取那份剧本没有被动用。
    """
    model = RoutedModel(pictures=[READ])

    reading = read_picture(PICTURE, model)

    assert isinstance(reading, PictureRead)
    assert reading.text == READ
    assert model.extraction.calls == []


@pytest.mark.parametrize("picture", [PICTURE.data, None, "picture"])
def test_a_picture_must_be_a_picture(picture: object) -> None:
    """传进来的图不是 `Picture` 时报 `TypeError`，也不会去问模型。
    三组：图的字节、`None`、一个字符串。
    """
    model = ScriptedModel([READ])

    with pytest.raises(TypeError):
        read_picture(picture, model)  # type: ignore[arg-type]

    assert model.calls == []


def test_a_version_must_be_a_reading_prompt() -> None:
    """传进来的版本是一个字符串、不是提示词版本时，报 `TypeError`。"""
    with pytest.raises(TypeError):
        read_picture(PICTURE, ScriptedModel([READ]), version="read-1")  # type: ignore[arg-type]
