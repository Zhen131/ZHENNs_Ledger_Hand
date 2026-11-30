"""这个文件测失败后再试一次：哪些失败要重试，试几次，每次等多久。
等待只记下来，不真睡。
它存在是为了防三种出错。
一是该重试的没重试，二是不该重试的（连不上、没有这个模型）白等。
三是等待的时间没有翻倍，或次数用完后吞掉了最后一个错误。
"""

from __future__ import annotations

import httpx
import pytest

from ledger_hand.llm.local import connect_local_model
from ledger_hand.llm.retry import RETRYABLE, RetryingModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from ledger_hand.settings import ModelSettings
from tests.fakes.scripted_model import ScriptedModel
from tests.llm.fake_server import FakeServer, chat_reply, json_response

HELLO = [Message(Role.USER, "Greet the invented baker.")]

# 手写的两张清单：值得重试的失败类别，和不值得的。
WORTH_RETRYING = [
    ModelErrorKind.TIMED_OUT,
    ModelErrorKind.RATE_LIMITED,
    ModelErrorKind.SERVER_ERROR,
]
NOT_WORTH_RETRYING = [
    ModelErrorKind.UNREACHABLE,
    ModelErrorKind.MODEL_NOT_FOUND,
    ModelErrorKind.MALFORMED_REPLY,
]


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def failure(kind: ModelErrorKind, number: int = 1) -> ModelError:
    """造出一个指定类别的 `ModelError`，信息里带第几次失败的编号。"""
    return ModelError(kind, f"failure number {number}")


def retrying(
    inner: ScriptedModel, waits: Waits, retries: int = 3, first: float = 0.5
) -> RetryingModel:
    """造出包在假模型外面的重试外壳，默认重试 3 次、第一次等 0.5 秒。"""
    return RetryingModel(inner, retries=retries, first_wait_seconds=first, sleep=waits)


def test_the_two_lists_cover_every_kind_once() -> None:
    """「值得重试」和「不值得」两张清单，合起来正好是全部 6 个失败类别，没有重叠。
    「值得重试」的清单和 `RETRYABLE` 相同。"""
    assert set(WORTH_RETRYING) == RETRYABLE
    assert set(WORTH_RETRYING) | set(NOT_WORTH_RETRYING) == set(ModelErrorKind)
    assert not set(WORTH_RETRYING) & set(NOT_WORTH_RETRYING)


@pytest.mark.parametrize("kind", WORTH_RETRYING)
def test_a_failure_worth_retrying_is_tried_again_until_it_succeeds(kind: ModelErrorKind) -> None:
    """超时、被限流、服务器出错各来一次：前 2 次失败，第 3 次成功，拿到回复。
    一共调用 3 次，等了 0.5 秒、1.0 秒。"""
    inner = ScriptedModel([failure(kind, 1), failure(kind, 2), "at last"])
    waits = Waits()

    reply = retrying(inner, waits).chat(HELLO)

    assert reply.text == "at last"
    assert len(inner.calls) == 3
    assert waits.seconds == [0.5, 1.0]


@pytest.mark.parametrize("kind", WORTH_RETRYING)
def test_when_the_tries_run_out_the_last_error_is_raised(kind: ModelErrorKind) -> None:
    """重试 3 次时，连着 4 次失败，抛出的是第 4 个错误本身。
    一共调用 4 次，剧本用完。"""
    errors = [failure(kind, number) for number in range(1, 5)]
    inner = ScriptedModel(errors)
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        retrying(inner, waits, retries=3).chat(HELLO)

    assert caught.value is errors[-1]
    assert len(inner.calls) == 4
    assert inner.steps_left == 0


@pytest.mark.parametrize("kind", WORTH_RETRYING)
def test_each_wait_is_twice_the_one_before(kind: ModelErrorKind) -> None:
    """第一次等 1.5 秒、重试 4 次时，5 次都失败，4 次等待依次是 1.5、3.0、6.0、12.0 秒，
    每一次都是前一次的两倍。"""
    inner = ScriptedModel([failure(kind, number) for number in range(1, 6)])
    waits = Waits()

    with pytest.raises(ModelError):
        retrying(inner, waits, retries=4, first=1.5).chat(HELLO)

    assert waits.seconds == [1.5, 3.0, 6.0, 12.0]
    assert all(
        later > earlier for earlier, later in zip(waits.seconds, waits.seconds[1:], strict=False)
    )


@pytest.mark.parametrize("kind", NOT_WORTH_RETRYING)
def test_a_failure_not_worth_retrying_is_raised_at_once(kind: ModelErrorKind) -> None:
    """连不上、没有这个模型、回答格式不对，马上抛出原来的错误。
    只调用 1 次，没有等待。"""
    error = failure(kind)
    inner = ScriptedModel([error, "never reached"])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        retrying(inner, waits).chat(HELLO)

    assert caught.value is error
    assert len(inner.calls) == 1
    assert waits.seconds == []


def test_a_failure_not_worth_retrying_after_one_that_is_stops_the_tries() -> None:
    """先遇到值得重试的服务器出错，等了 0.5 秒。
    再遇到没有这个模型，就不再试，抛出第 2 个错误，只等过 1 次。"""
    final = failure(ModelErrorKind.MODEL_NOT_FOUND, 2)
    inner = ScriptedModel([failure(ModelErrorKind.SERVER_ERROR, 1), final, "never reached"])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        retrying(inner, waits).chat(HELLO)

    assert caught.value is final
    assert waits.seconds == [0.5]


def test_with_no_retries_one_try_is_all() -> None:
    """重试次数是 0 时，超时只试 1 次，抛出这个错误，没有等待。"""
    error = failure(ModelErrorKind.TIMED_OUT)
    inner = ScriptedModel([error, "never reached"])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        retrying(inner, waits, retries=0).chat(HELLO)

    assert caught.value is error
    assert waits.seconds == []


def test_the_call_is_passed_on_unchanged_each_try() -> None:
    """被限流后重试时，两次发给里面模型的调用完全一样，回答格式也还在。"""
    inner = ScriptedModel([failure(ModelErrorKind.RATE_LIMITED), "ok"])
    schema = {"type": "object"}

    retrying(inner, Waits()).chat(HELLO, reply_schema=schema)

    assert inner.calls[0] == inner.calls[1]
    assert inner.calls[1].reply_schema == schema


def test_a_success_needs_no_wait() -> None:
    """第一次就成功时，不等待。"""
    waits = Waits()

    assert retrying(ScriptedModel(["first time"]), waits).chat(HELLO).text == "first time"
    assert waits.seconds == []


@pytest.mark.parametrize(
    ("retries", "first"),
    [(-1, 1.0), (True, 1.0), (1.5, 1.0), (1, -0.1), (1, float("nan")), (1, float("inf")), (1, "1")],
)
def test_impossible_retry_settings_are_refused(retries: object, first: object) -> None:
    """7 种不可能的重试设置，创建重试外壳时报 `ValueError`。
    重试次数是 -1、`True`、1.5，第一次等待是 -0.1、`nan`、`inf`、字符串。"""
    with pytest.raises(ValueError):
        RetryingModel(ScriptedModel([]), retries=retries, first_wait_seconds=first)  # type: ignore[arg-type]


# --- 配好重试的本机模型 ----------------------------------------------


def test_the_local_model_retries_as_the_settings_say() -> None:
    """设置是重试 2 次、第一次等 0.25 秒。服务器先回 503、再回 429、第 3 次回 200。
    本机模型拿到回复「finally」，发出 3 个请求，等了 0.25 秒、0.5 秒。"""
    settings = ModelSettings(retries=2, retry_wait_seconds=0.25)
    server = FakeServer(
        [
            json_response(503, {"error": "server busy, please try again"}),
            json_response(429, {"error": "slow down"}),
            json_response(200, chat_reply("finally")),
        ]
    )
    waits = Waits()

    model = connect_local_model(settings, transport=server.transport, sleep=waits)

    assert model.chat(HELLO).text == "finally"
    assert len(server.requests) == 3
    assert waits.seconds == [0.25, 0.5]


def test_the_local_model_does_not_retry_an_unreachable_server() -> None:
    """设置重试 5 次，但服务器连接被拒绝时，报 `UNREACHABLE`。
    只发出 1 个请求，没有等待。"""
    settings = ModelSettings(retries=5, retry_wait_seconds=1.0)
    server = FakeServer([httpx.ConnectError("[Errno 61] Connection refused")])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        connect_local_model(settings, transport=server.transport, sleep=waits).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.UNREACHABLE
    assert len(server.requests) == 1
    assert waits.seconds == []


def test_building_the_local_model_sends_nothing() -> None:
    """造出本机模型这一步本身不发任何请求。"""
    server = FakeServer([])

    connect_local_model(ModelSettings(), transport=server.transport, sleep=Waits())

    assert server.requests == []
