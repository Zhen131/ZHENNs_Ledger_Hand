"""这个文件测云端插头的重试：429 要求等多久就等多久，被拒绝的不重试。

插头包上程序实际用的 `RetryingModel`，请求由假传输层供给。
429 带 `Retry-After: 2`（或一个晚两秒的日期）就等 2 秒再试，
要求等得超过上限（60 秒）的不等，马上交回。
400、401、403 和没说模型不存在的 404 只试一次；500 和超时按翻倍的等待再试。
等待只记录不真睡，当前时间写死。值都是编的。
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.retry import LONGEST_ASKED_WAIT_SECONDS, RetryingModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from tests.llm.fake_cloud import CLOUD_SETTINGS, completion, error_body
from tests.llm.fake_server import FakeServer, json_response

HELLO = [Message(Role.USER, "Greet the invented baker.")]
NOW = datetime(2026, 10, 21, 7, 28, 0, tzinfo=UTC).timestamp()
SETTINGS = dataclasses.replace(CLOUD_SETTINGS, retries=3, retry_wait_seconds=1.0)


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def wrapped(server: FakeServer, waits: Waits) -> RetryingModel:
    """造出包上重试外壳的云端插头，设置是重试 3 次、第一次等 1 秒。"""
    plug = CloudModel(SETTINGS, transport=server.transport, wall_clock=lambda: NOW)
    return RetryingModel(
        plug, retries=SETTINGS.retries, first_wait_seconds=SETTINGS.retry_wait_seconds, sleep=waits
    )


def too_often(retry_after: str | None) -> httpx.Response:
    """造出一份 429 回答，`Retry-After` 头是 `retry_after`，是 `None` 就不带这个头。"""
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    body = error_body("Rate limit reached for requests", kind="requests")
    return httpx.Response(429, headers=headers, content=json_response(429, body).content)


# --- 429 要求等多久 ---------------------------------------------------------------


@pytest.mark.parametrize("retry_after", ["2", "Wed, 21 Oct 2026 07:28:02 GMT"])
def test_a_429_asking_for_two_seconds_is_waited_two_seconds_then_answered(
    retry_after: str,
) -> None:
    """429 要求等 2 秒，写成数字 "2"，或写成比当前时间晚两秒的日期。
    两种写法都等 2 秒，再问一次，第二次拿到回复「at last」，一共发出 2 个请求。"""
    server = FakeServer([too_often(retry_after), json_response(200, completion("at last"))])
    waits = Waits()

    reply = wrapped(server, waits).chat(HELLO)

    assert reply.text == "at last"
    assert waits.seconds == [2.0]
    assert len(server.requests) == 2


def test_a_429_without_a_wait_falls_back_to_the_doubling_wait() -> None:
    """429 没说要等多久时，等待用翻倍的办法：第一次 1 秒，第二次 2 秒。
    第三次问到回复。"""
    server = FakeServer([too_often(None), too_often(None), json_response(200, completion())])
    waits = Waits()

    wrapped(server, waits).chat(HELLO)

    assert waits.seconds == [1.0, 2.0]


@pytest.mark.parametrize(
    "retry_after",
    [str(int(LONGEST_ASKED_WAIT_SECONDS) + 1), "3600", "Wed, 21 Oct 2026 08:28:00 GMT"],
)
def test_a_429_asking_for_more_than_the_limit_is_handed_back_at_once_with_its_wait(
    retry_after: str,
) -> None:
    """429 要求等超过上限（61 秒、3600 秒，或晚一小时的日期）时，不等，马上交回。
    报 `RATE_LIMITED`，错误里带着要等的秒数（大于 60），没等过，只发出 1 个请求。"""
    server = FakeServer([too_often(retry_after), json_response(200, completion("never"))])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        wrapped(server, waits).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.RATE_LIMITED
    assert caught.value.retry_after_seconds is not None
    assert caught.value.retry_after_seconds > LONGEST_ASKED_WAIT_SECONDS
    assert waits.seconds == []
    assert len(server.requests) == 1


def test_when_the_tries_run_out_the_last_429_keeps_its_wait() -> None:
    """连着 4 次 429、每次都要求等 2 秒，试完 4 次（1 次加重试 3 次）之后，
    最后的错误还带着 2 秒这个数。中间等了 3 次，每次 2 秒。"""
    server = FakeServer([too_often("2")] * 4)
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        wrapped(server, waits).chat(HELLO)

    assert caught.value.retry_after_seconds == 2.0
    assert waits.seconds == [2.0, 2.0, 2.0]
    assert len(server.requests) == 4


# --- 被拒绝只试一次，500 和超时再试 -----------------------------------------------


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (400, "Invalid schema for response_format 'reply'"),
        (401, "Incorrect API key provided"),
        (403, "You are not allowed to sample from this model"),
        (404, "Unknown request URL: POST /v1/chat/completions"),
    ],
)
def test_a_refusal_is_tried_once_without_a_wait(status: int, said: str) -> None:
    """服务端回 400、401、403，或一个没说模型不存在的 404（说的是不认识的地址）。
    都报 `SERVER_ERROR` 并保留状态码，只发出 1 个请求，没有等待。"""
    server = FakeServer([json_response(status, error_body(said)), json_response(200, completion())])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        wrapped(server, waits).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert caught.value.status == status
    assert len(server.requests) == 1
    assert waits.seconds == []


def test_a_missing_model_is_tried_once_without_a_wait() -> None:
    """404 且说明模型不存在（`model_not_found`）时，报 `MODEL_NOT_FOUND`。
    只发出 1 个请求，没有等待。"""
    body = error_body("The model `x` does not exist", code="model_not_found")
    server = FakeServer([json_response(404, body), json_response(200, completion())])
    waits = Waits()

    with pytest.raises(ModelError) as caught:
        wrapped(server, waits).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert len(server.requests) == 1
    assert waits.seconds == []


@pytest.mark.parametrize(
    "failure",
    [
        json_response(500, error_body("The server had an error")),
        httpx.ReadTimeout("timed out"),
    ],
    ids=["500", "timeout"],
)
def test_a_500_and_a_timeout_are_tried_again_with_doubling_waits(
    failure: httpx.Response | Exception,
) -> None:
    """500，或读取超时，连着失败 3 次，第 4 次才拿到回复「at last」。
    三次等待是 1、2、4 秒，每次翻倍，一共发出 4 个请求。"""
    server = FakeServer([failure, failure, failure, json_response(200, completion("at last"))])
    waits = Waits()

    reply = wrapped(server, waits).chat(HELLO)

    assert reply.text == "at last"
    assert waits.seconds == [1.0, 2.0, 4.0]
    assert len(server.requests) == 4
