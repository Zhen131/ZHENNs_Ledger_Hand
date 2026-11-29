"""这个文件测照剧本回答的假模型自己。

它存在是为了防假模型自己出错，让别处靠它的测试跟着错、却看不出来。
"""

from __future__ import annotations

import pytest

from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    ModelReply,
    ReplyRecord,
    Role,
)
from tests.fakes.scripted_model import (
    SCRIPTED_MODEL_NAME,
    RecordedCall,
    ScriptedModel,
    ScriptExhaustedError,
)

HELLO = [Message(Role.USER, "Say hello to the invented shop owner.")]
SCHEMA = {"type": "object", "properties": {"greeting": {"type": "string"}}}
PARAMETERS = ModelParameters(
    temperature=0.2, top_p=0.9, max_reply_tokens=16, context_tokens=512, timeout_seconds=3
)


def ask(model: ModelPort, text: str) -> str:
    """这个函数只通过模型接口问一句话，顺便证明假模型对得上这个接口。"""
    return model.chat([Message(Role.USER, text)]).text


def test_three_steps_come_back_in_order_and_a_fourth_call_is_refused() -> None:
    """三步剧本依次回「one」「two」「three」，第四次调用被拒，并记下前三次问的话。"""
    model = ScriptedModel(["one", "two", "three"])

    assert [ask(model, "first"), ask(model, "second"), ask(model, "third")] == [
        "one",
        "two",
        "three",
    ]
    with pytest.raises(ScriptExhaustedError, match="script is used up"):
        ask(model, "fourth")
    assert [call.messages[0].content for call in model.calls] == ["first", "second", "third"]
    assert model.steps_left == 0


def test_every_call_is_recorded_with_what_it_was_sent() -> None:
    """每次调用都记下发来的消息、回复格式和参数，没传的记为空。"""
    model = ScriptedModel(["a", "b"])

    model.chat(HELLO, reply_schema=SCHEMA, parameters=PARAMETERS)
    model.chat(HELLO)

    assert model.calls == [
        RecordedCall(tuple(HELLO), SCHEMA, PARAMETERS),
        RecordedCall(tuple(HELLO), None, None),
    ]


def test_a_text_step_comes_back_with_a_plain_record() -> None:
    """文字的一步，回复里带一份朴素的记录：模型名是 `scripted`，正常停止，没有 token 数。"""
    reply = ScriptedModel(["text"]).chat(HELLO)

    assert reply.text == "text"
    assert reply.record.model == SCRIPTED_MODEL_NAME
    assert reply.record.finish is FinishReason.STOPPED
    assert reply.record.prompt_tokens is None


def test_an_error_step_is_raised_and_the_call_is_still_recorded() -> None:
    """错误的一步，抛出的就是那个错误对象；这次调用照样记下，下一步照常回复。"""
    error = ModelError(ModelErrorKind.RATE_LIMITED, "slow down")
    model = ScriptedModel([error, "after the wait"])

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)
    assert caught.value is error
    assert model.chat(HELLO).text == "after the wait"
    assert len(model.calls) == 2


def test_a_whole_reply_step_comes_back_as_it_is() -> None:
    """剧本里放的是完整回复，调用得到的就是同一个对象，不重新包装。"""
    record = ReplyRecord(
        model="m",
        elapsed_seconds=1.5,
        prompt_tokens=10,
        reply_tokens=2,
        finish=FinishReason.LENGTH_LIMIT,
    )
    reply = ModelReply(text="cut", record=record)

    assert ScriptedModel([reply]).chat(HELLO) is reply


def test_an_empty_script_refuses_the_first_call() -> None:
    """剧本是空的，第一次调用就被拒，错误信息写「0 step」，也没有记下调用。"""
    model = ScriptedModel([])

    with pytest.raises(ScriptExhaustedError, match="0 step"):
        model.chat(HELLO)
    assert model.calls == []


def test_a_step_of_another_type_is_refused_up_front() -> None:
    """剧本里混进一个数字 42，建假模型时就抛 `TypeError`，不等到调用。"""
    with pytest.raises(TypeError):
        ScriptedModel(["fine", 42])  # type: ignore[list-item]


def test_a_used_up_script_is_an_assertion_failure_not_a_model_error() -> None:
    """剧本用完的错是断言失败（`AssertionError`），不是模型的错（`ModelError`）。"""
    model = ScriptedModel([])

    with pytest.raises(AssertionError):
        model.chat(HELLO)
    assert not issubclass(ScriptExhaustedError, ModelError)
