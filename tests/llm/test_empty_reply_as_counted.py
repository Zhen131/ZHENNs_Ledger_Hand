"""这个文件测本机插头遇到空回复时的报错，要和模型对比数空回复用的那句话一致。

模型对比（`evals.compare_models`）看到失败信息里有 `_EMPTY_REPLY`，就数作一次空回复。
文字是空白的回答，旁边有没有思考都一样，带图片的调用也一样。
它们都报 `MALFORMED_REPLY`，信息里有这句话。插头的措辞一改，这里就变红，免得空回复没人数。
另外测思考型模型的记录：回复写过了上限时，词元数和停下的原因照服务端说的记。
回答都是编的。
"""

from __future__ import annotations

import pytest

from evals.compare_models import _EMPTY_REPLY
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelErrorKind,
    Picture,
    PictureKind,
    Role,
)
from tests.llm.fake_server import SETTINGS, FakeServer, chat_reply, json_response

ASKED = [Message(Role.USER, "Which fruit did the invented stall sell most?")]
PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
THOUGHT = "The stall sold three apples and two pears, so"


def fails(answer: dict[str, object], *, pictures: bool) -> ModelError:
    """让本机插头读这份回答（`pictures` 为真时按带图片的调用），要求它失败，交回错误。"""
    server = FakeServer([json_response(200, answer)])
    model = OllamaModel(SETTINGS, transport=server.transport)
    with pytest.raises(ModelError) as caught:
        if pictures:
            model.chat_with_pictures(ASKED, [PICTURE])
        else:
            model.chat(ASKED)
    return caught.value


def thinking_reply(content: str, done_reason: str = "stop") -> dict[str, object]:
    """造出一份旁边带着思考内容的回答，回复文字是 `content`。"""
    return chat_reply(
        message={"role": "assistant", "content": content, "thinking": THOUGHT},
        done_reason=done_reason,
    )


@pytest.mark.parametrize("pictures", [False, True], ids=["chat", "with pictures"])
@pytest.mark.parametrize("content", ["", "   ", "\n\t "], ids=["empty", "spaces", "blanks"])
def test_a_blank_reply_is_malformed_in_the_words_counted(content: str, *, pictures: bool) -> None:
    """回复文字是空串、几个空格、或换行制表加空格时，普通调用和带图片的调用都一样。
    报 `MALFORMED_REPLY`，错误信息和它的文字里都有被数的那句话。"""
    error = fails(chat_reply(content), pictures=pictures)

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert _EMPTY_REPLY in error.message
    assert _EMPTY_REPLY in str(error)


@pytest.mark.parametrize("pictures", [False, True], ids=["chat", "with pictures"])
def test_a_reply_with_only_thinking_is_an_empty_reply_and_says_so(*, pictures: bool) -> None:
    """回复文字是空、旁边只有思考时，仍算空回复，信息里还说模型只写了思考。
    信息以「has an empty reply; the model wrote only its thinking」结尾。"""
    error = fails(thinking_reply(""), pictures=pictures)

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert _EMPTY_REPLY in str(error)
    assert error.message.endswith("has an empty reply; the model wrote only its thinking")


@pytest.mark.parametrize("pictures", [False, True], ids=["chat", "with pictures"])
def test_thinking_that_reached_the_longest_reply_is_said_too(*, pictures: bool) -> None:
    """只有思考、而且服务端说停下的原因是到了回复长度上限（`length`）时，
    信息结尾多说一句：「and reached the longest reply」。"""
    error = fails(thinking_reply("", done_reason="length"), pictures=pictures)

    assert _EMPTY_REPLY in str(error)
    assert error.message.endswith(
        "has an empty reply; the model wrote only its thinking, and reached the longest reply"
    )


def test_blank_thinking_says_only_that_the_reply_is_empty() -> None:
    """回复文字是空、思考也只是空格时，信息只说回复是空的，不提思考。
    信息正好是「the model server's answer has an empty reply」。"""
    answer = chat_reply(message={"role": "assistant", "content": "", "thinking": "  "})

    assert fails(answer, pictures=False).message == "the model server's answer has an empty reply"


def test_a_reply_beside_some_thinking_is_the_reply() -> None:
    """回复文字有内容、旁边带着思考时，照常读出回复文字 `{"fruit": "apple"}`。"""
    server = FakeServer([json_response(200, thinking_reply('{"fruit": "apple"}'))])

    reply = OllamaModel(SETTINGS, transport=server.transport).chat(ASKED)

    assert reply.text == '{"fruit": "apple"}'


def test_a_reply_past_the_longest_after_thinking_is_recorded_as_the_server_said() -> None:
    """照 Ollama 带着回复格式表时的实际回答来造：思考没到上限，回复写过了上限。
    模型是自己停下的。记录里的回复词元数是上限加 50，停下的原因是自己停了。
    回复文字照常读出，不当作出错。"""
    answer = thinking_reply('{"fruit": "apple"}', done_reason="stop")
    answer["eval_count"] = SETTINGS.max_reply_tokens + 50
    server = FakeServer([json_response(200, answer)])

    reply = OllamaModel(SETTINGS, transport=server.transport).chat(ASKED)

    assert reply.record.reply_tokens == SETTINGS.max_reply_tokens + 50
    assert reply.record.finish is FinishReason.STOPPED
    assert reply.text == '{"fruit": "apple"}'
