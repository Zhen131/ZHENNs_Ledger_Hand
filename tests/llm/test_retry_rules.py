"""这个文件测重试的规矩：除了 429，4xx 不重试，以及服务器要求等多久就等多久。
状态码 400 到 499 的服务器出错，说明请求本身不对，试一次就抛出，不等。
被限流并说了等多久，就等那么久，不用翻倍，最多等到 `LONGEST_ASKED_WAIT_SECONDS`。
更长的不等，马上抛出，错误里带着它要的时间。超时和 5xx 仍按翻倍的等待重试。
它存在是为了防对已经错了的请求白等，或对着服务器的要求乱等。
等待只记下，不真睡，值都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.llm.retry import (
    LONGEST_ASKED_WAIT_SECONDS,
    RETRYABLE,
    RetryingModel,
    worth_retrying,
)
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from tests.fakes.scripted_model import ScriptedModel

HELLO = [Message(Role.USER, "Greet the invented baker.")]


class Waits:
    """代替真睡觉的假等待函数：每次只记下要等几秒。"""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def retrying(
    script: list[str | ModelError], waits: Waits, retries: int = 3, first: float = 1.0
) -> tuple[ScriptedModel, RetryingModel]:
    """造出照剧本回答的假模型，和包住它的重试外壳（默认重试 3 次、第一次等 1 秒）。"""
    inner = ScriptedModel(script)
    return inner, RetryingModel(inner, retries=retries, first_wait_seconds=first, sleep=waits)


def server_error(status: int | None) -> ModelError:
    """造出一个 `SERVER_ERROR`，状态码由调用者给（可以没有）。"""
    return ModelError(ModelErrorKind.SERVER_ERROR, f"status {status}", status=status)


def rate_limited(wait: float | None) -> ModelError:
    """造出一个状态码 429 的 `RATE_LIMITED`，要求的等待由调用者给（可以没有）。"""
    return ModelError(
        ModelErrorKind.RATE_LIMITED, "too often", status=429, retry_after_seconds=wait
    )


# --- 4xx 不重试 ---------------------------------------------------------


@pytest.mark.parametrize("status", [400, 401, 403, 404, 405, 413, 422, 499])
def test_a_server_error_with_a_4xx_status_is_tried_once_without_a_wait(status: int) -> None:
    """服务器出错带 400、401、403、404、405、413、422、499 之一时，
    只试 1 次，没有等待，抛出原来的错误。"""
    error = server_error(status)
    waits = Waits()
    inner, model = retrying([error, "never reached"], waits)

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)

    assert caught.value is error
    assert len(inner.calls) == 1
    assert waits.seconds == []


@pytest.mark.parametrize("status", [500, 502, 503, 599, None, 301, 600])
def test_any_other_server_error_is_tried_again_with_doubling_waits(status: int | None) -> None:
    """状态码是 500、502、503、599、没有状态码、301、600 时，照样重试。
    连失败 3 次、第 4 次成功，调用 4 次，等了 0.5、1.0、2.0 秒。"""
    waits = Waits()
    inner, model = retrying([server_error(status)] * 3 + ["at last"], waits, first=0.5)

    assert model.chat(HELLO).text == "at last"
    assert len(inner.calls) == 4
    assert waits.seconds == [0.5, 1.0, 2.0]


def test_a_timeout_is_still_tried_again_with_doubling_waits() -> None:
    """超时照样重试：第一次等 1.5 秒时，两次超时后成功，等了 1.5 秒、3.0 秒。"""
    waits = Waits()
    timed_out = ModelError(ModelErrorKind.TIMED_OUT, "slow")
    inner, model = retrying([timed_out, timed_out, "at last"], waits, first=1.5)

    assert model.chat(HELLO).text == "at last"
    assert waits.seconds == [1.5, 3.0]


def test_a_rate_limit_is_its_own_kind_and_still_tried_again() -> None:
    """被限流（两组都带 429、没说等多久）和 503 值得重试，带 401 的服务器出错不值得。
    `RETRYABLE` 恰好是超时、被限流、服务器出错这三类。"""
    assert worth_retrying(rate_limited(None))
    assert worth_retrying(ModelError(ModelErrorKind.RATE_LIMITED, "x", status=429))
    assert not worth_retrying(server_error(401))
    assert worth_retrying(server_error(503))
    assert set(RETRYABLE) == {
        ModelErrorKind.TIMED_OUT,
        ModelErrorKind.RATE_LIMITED,
        ModelErrorKind.SERVER_ERROR,
    }


# --- 服务器要求的等待 -----------------------------------------------------


def test_the_wait_a_server_asks_for_is_waited_instead_of_the_doubling_one() -> None:
    """服务器要求等 2 秒时，等的是 2.0 秒，不是翻倍的 1 秒。共调用 2 次。"""
    waits = Waits()
    inner, model = retrying([rate_limited(2.0), "the reply"], waits, first=1.0)

    assert model.chat(HELLO).text == "the reply"
    assert waits.seconds == [2.0]
    assert len(inner.calls) == 2


def test_each_wait_asked_for_is_waited_as_asked_and_not_doubled() -> None:
    """连续被限流，要求等 5.0、5.0、0.0 秒，就依次等这 3 个数，不翻倍。"""
    waits = Waits()
    script = [rate_limited(5.0), rate_limited(5.0), rate_limited(0.0), "the reply"]
    _, model = retrying(script, waits, retries=3, first=1.0)

    assert model.chat(HELLO).text == "the reply"
    assert waits.seconds == [5.0, 5.0, 0.0]


def test_a_wait_asked_for_and_a_wait_not_asked_for_mix_in_one_call() -> None:
    """一次调用里依次遇到：没说等多久的限流、要求等 7 秒的限流、503。
    等待依次是 1.0、7.0、4.0 秒。"""
    waits = Waits()
    script = [rate_limited(None), rate_limited(7.0), server_error(503), "the reply"]
    _, model = retrying(script, waits, retries=3, first=1.0)

    assert model.chat(HELLO).text == "the reply"
    # 第 1、3 次等待按第几次重试翻倍，第 2 次照服务器要求的等。
    assert waits.seconds == [1.0, 7.0, 4.0]


def test_a_wait_up_to_the_limit_is_sat_through() -> None:
    """服务器要求等的时间正好是上限（60 秒）时，照等。"""
    waits = Waits()
    _, model = retrying([rate_limited(LONGEST_ASKED_WAIT_SECONDS), "the reply"], waits)

    assert model.chat(HELLO).text == "the reply"
    assert waits.seconds == [LONGEST_ASKED_WAIT_SECONDS]


def test_a_wait_over_the_limit_is_not_sat_through_and_the_error_keeps_it() -> None:
    """要求等 61 秒（超过上限）时，不等，马上抛出原来的错误。
    错误还是 `RATE_LIMITED`，带着 61 秒，只调用 1 次。"""
    asked = LONGEST_ASKED_WAIT_SECONDS + 1
    error = rate_limited(asked)
    waits = Waits()
    inner, model = retrying([error, "never reached"], waits)

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)

    assert caught.value is error
    assert caught.value.kind is ModelErrorKind.RATE_LIMITED
    assert caught.value.retry_after_seconds == asked
    assert len(inner.calls) == 1
    assert waits.seconds == []


def test_every_wait_asked_for_counts_as_a_retry() -> None:
    """重试 2 次时，连着 3 次要求等 2 秒，等了 2 次后抛出第 3 个错误。共调用 3 次。"""
    last = rate_limited(2.0)
    waits = Waits()
    inner, model = retrying([rate_limited(2.0), rate_limited(2.0), last], waits, retries=2)

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)

    assert caught.value is last
    assert len(inner.calls) == 3
    assert waits.seconds == [2.0, 2.0]


def test_with_no_retries_a_wait_asked_for_is_not_waited() -> None:
    """重试次数是 0 时，服务器要求等 2 秒也不等，抛出这个错误。"""
    waits = Waits()
    error = rate_limited(2.0)
    _, model = retrying([error, "never reached"], waits, retries=0)

    with pytest.raises(ModelError) as caught:
        model.chat(HELLO)

    assert caught.value is error
    assert waits.seconds == []


def test_the_limit_is_a_minute() -> None:
    """等待上限 `LONGEST_ASKED_WAIT_SECONDS` 是 60 秒。"""
    assert LONGEST_ASKED_WAIT_SECONDS == 60
