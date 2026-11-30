"""这个文件测读服务器的 `Retry-After` 头：被限流时它叫我们再等多久。
这个头写的是几秒，或一个日期。日期按传进来的当前时间算，所以结果是确定的，也不真等。
它存在是为了防读错等待时间，或给不该有等待时间的错误也带上等待。
本机插头会把读到的等待放进「被限流」的错误。值都是编的。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from ledger_hand.llm.exchange import MAX_ANSWER_BYTES, Answer, Endpoint, failure_for_status
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.retry_after import LONGEST_READ_SECONDS, seconds_to_wait
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from tests.llm.fake_server import SETTINGS, FakeServer

# 2026 年 10 月 21 日 07:28:00（GMT），换成从 1970 年起的秒数。
NOW = datetime(2026, 10, 21, 7, 28, 0, tzinfo=UTC).timestamp()
HELLO = [Message(Role.USER, "hello")]


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("2", 2.0),
        ("0", 0.0),
        (" 17 ", 17.0),
        ("120", 120.0),
        ("007", 7.0),
        ("1.5", 1.5),
        ("999999999", 999_999_999.0),
    ],
)
def test_a_number_of_seconds_is_read_as_it_stands(value: str, seconds: float) -> None:
    """7 种几秒的写法照数读出：「2」是 2 秒，「0」是 0 秒，前后带空格的「 17 」是 17 秒。
    「007」是 7 秒，带小数的「1.5」是 1.5 秒，「999999999」照读。"""
    assert seconds_to_wait(value, NOW) == seconds


@pytest.mark.parametrize("value", ["1000000000", "9" * 400, "12345678901.5"])
def test_a_number_too_long_to_be_meant_is_the_longest_wait_read(value: str) -> None:
    """小数点前超过 9 位的数（例如 10 位、400 个 9），都读成最长的等待 `LONGEST_READ_SECONDS`。"""
    assert seconds_to_wait(value, NOW) == LONGEST_READ_SECONDS


@pytest.mark.parametrize(
    "value",
    [
        "Wed, 21 Oct 2026 07:28:02 GMT",
        "Wednesday, 21-Oct-26 07:28:02 GMT",
        "Wed Oct 21 07:28:02 2026",
        "Wed, 21 Oct 2026 07:28:02 +0000",
    ],
)
def test_a_date_two_seconds_ahead_in_any_of_the_three_http_forms_is_two_seconds(
    value: str,
) -> None:
    """比现在晚 2 秒的日期，读成 2.0 秒。共 4 种写法：
    标准的 GMT 写法、带短横线的老式写法、不带时区的写法、带 `+0000` 的写法。"""
    assert seconds_to_wait(value, NOW) == 2.0


def test_a_date_already_past_is_no_wait() -> None:
    """日期比现在早 1 分钟（已经过去）时，读成 0.0 秒，不用等。"""
    assert seconds_to_wait("Wed, 21 Oct 2026 07:27:00 GMT", NOW) == 0.0


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "   ",
        "soon",
        "-2",
        "+2",
        "2s",
        "1e3",
        "2, 3",
        "0x10",
        "Wed, 99 Oct 2026 07:28 GMT",
    ],
)
def test_anything_else_says_no_wait(value: str | None) -> None:
    """11 种读不懂的值都读成「没说」（`None`）。例如没有这个头、空的、「soon」、
    带正负号的「-2」「+2」、带单位的「2s」、科学计数的「1e3」、不合法的日期。"""
    assert seconds_to_wait(value, NOW) is None


# --- 状态码 429 的回答 ------------------------------------------------------


def endpoint() -> Endpoint:
    """造出请求目的地，当前时间固定在 `NOW`。"""
    return Endpoint(base_url="http://127.0.0.1:11434", api_key=None, wall_clock=lambda: NOW)


@pytest.mark.parametrize(
    ("header", "seconds"),
    [("2", 2.0), ("Wed, 21 Oct 2026 07:28:30 GMT", 30.0), (None, None), ("later", None)],
)
def test_a_429_carries_the_wait_its_header_asks_for(header: str | None, seconds: float) -> None:
    """状态码 429 的回答，报 `RATE_LIMITED`，带状态码 429。
    错误里的等待：头是「2」得 2.0 秒，晚 30 秒的日期得 30.0 秒。
    没有这个头，或头是「later」，得 `None`。"""
    error = failure_for_status(Answer(429, b"slow down", retry_after=header), endpoint())

    assert error.kind is ModelErrorKind.RATE_LIMITED
    assert error.status == 429
    assert error.retry_after_seconds == seconds


@pytest.mark.parametrize("status", [500, 503, 404, 400])
def test_no_other_status_carries_a_wait_even_with_the_header(status: int) -> None:
    """状态码是 500、503、404、400 时，就算回答带了 `Retry-After: 2`，错误里也不带等待。"""
    error = failure_for_status(Answer(status, b"busy", retry_after="2"), endpoint())

    assert error.retry_after_seconds is None


def rate_limited(header: dict[str, str]) -> httpx.Response:
    """造出一份状态码 429 的回答，带传进来的响应头。"""
    body = json.dumps({"error": "too many requests"}).encode()
    return httpx.Response(429, headers=header, content=body)


@pytest.mark.parametrize(
    ("header", "seconds"),
    [
        ({"Retry-After": "2"}, 2.0),
        ({"retry-after": "Wed, 21 Oct 2026 07:28:02 GMT"}, 2.0),
        ({}, None),
    ],
)
def test_the_local_plug_reads_the_header_of_a_429(
    header: dict[str, str], seconds: float | None
) -> None:
    """本机插头收到 429 时，报 `RATE_LIMITED`，等待取自响应头。
    头是「2」得 2.0 秒，小写 `retry-after` 加晚 2 秒的日期得 2.0 秒，没有头得 `None`。"""
    server = FakeServer([rate_limited(header)])
    plug = OllamaModel(SETTINGS, transport=server.transport, wall_clock=lambda: NOW)

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert caught.value.kind is ModelErrorKind.RATE_LIMITED
    assert caught.value.retry_after_seconds == seconds


def test_the_header_is_kept_when_the_body_of_a_429_is_too_long() -> None:
    """429 的正文超过大小上限、没读成时，响应头里的 3 秒照样读到，等待是 3.0 秒。"""
    server = FakeServer(
        [httpx.Response(429, headers={"Retry-After": "3"}, content=b"z" * (MAX_ANSWER_BYTES + 1))]
    )
    plug = OllamaModel(SETTINGS, transport=server.transport, wall_clock=lambda: NOW)

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert caught.value.retry_after_seconds == 3.0


# --- 错误本身 ---------------------------------------------------------------


def test_an_error_says_how_long_the_server_asked_to_wait() -> None:
    """带等待 2 秒的错误，文字和 `repr` 里都写着等待的秒数。"""
    error = ModelError(
        ModelErrorKind.RATE_LIMITED, "too often", status=429, retry_after_seconds=2.0
    )

    assert str(error) == (
        "rate_limited: too often (status 429); the server asked to wait 2 seconds"
    )
    assert repr(error) == (
        "ModelError(RATE_LIMITED, 'too often', status=429, retry_after_seconds=2.0)"
    )


def test_an_error_without_a_wait_is_written_as_before() -> None:
    """不带等待的错误，等待是 `None`，文字和 `repr` 里不提等待。"""
    error = ModelError(ModelErrorKind.RATE_LIMITED, "too often", status=429)

    assert error.retry_after_seconds is None
    assert str(error) == "rate_limited: too often (status 429)"
    assert repr(error) == "ModelError(RATE_LIMITED, 'too often', status=429)"


@pytest.mark.parametrize("wait", [-1.0, float("nan"), float("inf"), True, "2"])
def test_a_wait_that_is_not_a_finite_number_of_seconds_is_refused(wait: object) -> None:
    """等待不是有限的非负数时，造错误对象就被拒绝。
    共 5 种：-1.0、`nan`、`inf`、`True`、字符串「2」，报 `TypeError` 或 `ValueError`。"""
    with pytest.raises((TypeError, ValueError)):
        ModelError(ModelErrorKind.RATE_LIMITED, "x", retry_after_seconds=wait)  # type: ignore[arg-type]
