"""这个文件测带图片的调用失败后重试：规矩和别的调用一样。
超时或服务器出错，按翻倍的等待重试。状态码 400 到 499 的拒绝、格式不对的回答，不重试。
限流时说了等多久，就等那么久。次数用完，抛出最后一个错误。每次重试，发出的内容都不变。
它存在是为了防带图片的调用有自己一套重试，跟别的调用不一致。
"""

from __future__ import annotations

import pytest

from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    Picture,
    PictureKind,
    Role,
)
from tests.fakes.scripted_model import ScriptedModel, Step

PICTURE = Picture(b"\xff\xd8\xff\xe0 invented", PictureKind.JPEG)
ASKED = [Message(Role.SYSTEM, "Read the invented card."), Message(Role.USER, "Read it.")]
PARAMETERS = ModelParameters(
    temperature=0.0, top_p=1.0, max_reply_tokens=64, context_tokens=2048, timeout_seconds=5.0
)


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def tried(steps: list[Step], retries: int = 2) -> tuple[RetryingModel, ScriptedModel, Waits]:
    """造出包着假模型的重试外壳，默认重试 2 次、第一次等 1 秒。
    连同假模型和等待记录一起交回。"""
    inner = ScriptedModel(steps)
    waits = Waits()
    return RetryingModel(inner, retries=retries, first_wait_seconds=1.0, sleep=waits), inner, waits


def test_a_timeout_then_a_server_error_are_tried_again_with_doubling_waits() -> None:
    """先超时、再 503，第 3 次成功，拿到「Card: invented」。
    等了 1.0 秒、2.0 秒，共调用 3 次，每次发出的消息、图片、参数都一样，没有回答格式。"""
    model, inner, waits = tried(
        [
            ModelError(ModelErrorKind.TIMED_OUT, "slow"),
            ModelError(ModelErrorKind.SERVER_ERROR, "busy", status=503),
            "Card: invented",
        ]
    )

    reply = model.chat_with_pictures(ASKED, [PICTURE], parameters=PARAMETERS)

    assert reply.text == "Card: invented"
    assert waits.seconds == [1.0, 2.0]
    assert len(inner.calls) == 3
    for call in inner.calls:
        assert call.messages == tuple(ASKED)
        assert call.pictures == (PICTURE,)
        assert call.parameters is PARAMETERS
        assert call.reply_schema is None


@pytest.mark.parametrize(
    "error",
    [
        ModelError(ModelErrorKind.SERVER_ERROR, "no vision", status=400),
        ModelError(ModelErrorKind.MALFORMED_REPLY, "has an empty reply"),
        ModelError(ModelErrorKind.UNREACHABLE, "nothing there"),
        ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no such model", status=404),
    ],
    ids=["refused", "malformed", "unreachable", "not found"],
)
def test_a_failure_waiting_cannot_mend_is_raised_at_once(error: ModelError) -> None:
    """4 种等也没用的失败：状态码 400 的拒绝、格式不对、连不上、没有这个模型。
    都马上抛出原来的错误。只调用 1 次，没有等待。"""
    model, inner, waits = tried([error, "never asked for"])

    with pytest.raises(ModelError) as caught:
        model.chat_with_pictures(ASKED, [PICTURE])

    assert caught.value is error
    assert waits.seconds == []
    assert len(inner.calls) == 1


def test_a_rate_limit_that_says_how_long_is_waited_that_long() -> None:
    """被限流并说要等 7 秒时，就等 7.0 秒，再试一次成功。"""
    model, _, waits = tried(
        [ModelError(ModelErrorKind.RATE_LIMITED, "too often", retry_after_seconds=7.0), "ok"]
    )

    assert model.chat_with_pictures(ASKED, [PICTURE]).text == "ok"
    assert waits.seconds == [7.0]


def test_when_the_tries_run_out_the_last_error_is_raised() -> None:
    """重试 2 次时，连着 3 次超时，抛出第 3 个错误本身。
    等了 1.0 秒、2.0 秒，共调用 3 次。"""
    last = ModelError(ModelErrorKind.TIMED_OUT, "slow, third time")
    model, inner, waits = tried(
        [
            ModelError(ModelErrorKind.TIMED_OUT, "slow"),
            ModelError(ModelErrorKind.TIMED_OUT, "slow again"),
            last,
        ]
    )

    with pytest.raises(ModelError) as caught:
        model.chat_with_pictures(ASKED, [PICTURE])

    assert caught.value is last
    assert waits.seconds == [1.0, 2.0]
    assert len(inner.calls) == 3


def test_a_refusal_of_the_callers_mistake_is_not_tried_again() -> None:
    """调用本身有错（最后一条消息是系统消息）时，报 `ValueError`，没有任何等待。"""
    model, inner, waits = tried(["never asked for"])

    with pytest.raises(ValueError):
        model.chat_with_pictures([Message(Role.SYSTEM, "Read it.")], [PICTURE])

    assert waits.seconds == []
