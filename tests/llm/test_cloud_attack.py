"""这个文件测云端插头对「怪的、坏的、有敌意的回答」的抵抗力：把它们喂给整个云端插头。

每种情况只许两种结局：得到一份回复，或者一个六种失败之一的 `ModelError`。
抛出别的错误，或者永远不结束，测试都算失败。
永不结束的内容会在大小上限处被截断，一点点往外挤的内容会在时限处被放弃。
它存在是为了防止云端的坏回答让手崩溃或卡死。随机的几条用固定种子，值都是编的。
"""

from __future__ import annotations

import dataclasses
import json
import random

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.exchange import MAX_ANSWER_BYTES
from ledger_hand.ports import Message, ModelError, ModelErrorKind, ModelReply, Role
from tests.llm.fake_cloud import CLOUD_SETTINGS, completion
from tests.llm.fake_server import Endless, FakeClock, mock_transport

HELLO = [Message(Role.USER, "hello")]
GOOD = json.dumps(completion('{"fruit": "pear"}')).encode("utf-8")
STATUSES = [200, 200, 200, 201, 204, 301, 400, 401, 403, 404, 418, 429, 500, 503, 599]


def outcome(response: httpx.Response) -> ModelReply | ModelError:
    """让云端插头问一次，返回它得到的回复或抛出的 `ModelError`。"""
    plug = CloudModel(CLOUD_SETTINGS, transport=mock_transport(lambda _: response))
    try:
        return plug.chat(HELLO)
    except ModelError as error:
        return error


def test_every_prefix_of_a_good_answer_is_malformed_and_only_the_whole_one_succeeds() -> None:
    """一份好回答被截成任何更短的开头（长度从 0 到差一个字节），都报 `MALFORMED_REPLY`。
    只有完整的整份才得到回复。"""
    for end in range(len(GOOD)):
        result = outcome(httpx.Response(200, content=GOOD[:end]))
        assert isinstance(result, ModelError), end
        assert result.kind is ModelErrorKind.MALFORMED_REPLY, end
    assert isinstance(outcome(httpx.Response(200, content=GOOD)), ModelReply)


def test_random_bytes_under_any_status_end_in_a_known_failure() -> None:
    """用固定种子造 400 份随机字节，状态码从 200、201、204、301、400 等十三种里随机挑。
    每份还随机带一个 `Retry-After`（例如 "2"、"soon"、"-1"、30 个 9 或空串）。
    每份都得到 `ModelError`，种类属于六种之一。"""
    chance = random.Random(20261009)
    for _ in range(400):
        body = bytes(chance.randrange(256) for _ in range(chance.randrange(300)))
        status = chance.choice(STATUSES)
        headers = {"Retry-After": chance.choice(["2", "soon", "-1", "9" * 30, ""])}
        result = outcome(httpx.Response(status, headers=headers, content=body))
        assert isinstance(result, ModelError)
        assert result.kind in set(ModelErrorKind)


# 十五种怪值：空、布尔、负数、超大数、空串、控制字符、嵌套空容器、一万个字符等。
ODD_VALUES: list[object] = [
    None,
    True,
    0,
    -1,
    1e308,
    "",
    " ",
    "\u0000",
    "\x1b[31m",
    "\ud800",
    [],
    {},
    [[[[[]]]]],
    {"content": {"content": "x"}},
    "x" * 10_000,
]
PLACES = ["model", "choices", "usage", "choice", "message", "content", "finish_reason"]


def with_odd_value(place: str, value: object) -> dict[str, object]:
    """造出一份正常回答，把 `place` 指的那个位置换成怪值 `value`。"""
    body = completion("text")
    choices = body["choices"]
    assert isinstance(choices, list)
    if place in ("model", "choices", "usage"):
        body[place] = value
    elif place == "choice":
        choices[0] = value
    elif place == "message":
        choices[0]["message"] = value
    elif place == "content":
        choices[0]["message"] = {"role": "assistant", "content": value}
    else:
        choices[0]["finish_reason"] = value
    return body


@pytest.mark.parametrize("place", PLACES)
def test_any_odd_value_in_any_place_ends_in_a_reply_or_a_malformed_reply(place: str) -> None:
    """回答里的七个位置（`model`、`choices`、`usage`、第一个选项、`message`、
    `content`、`finish_reason`）逐个换成十五种怪值。
    每个结果要么是 `MALFORMED_REPLY`，要么是文字能编成 UTF-8 的回复。"""
    for value in ODD_VALUES:
        result = outcome(httpx.Response(200, content=json.dumps(with_odd_value(place, value))))
        if isinstance(result, ModelError):
            assert result.kind is ModelErrorKind.MALFORMED_REPLY, (place, value)
        else:
            assert isinstance(result.text, str)
            result.text.encode("utf-8")


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (200, ModelErrorKind.MALFORMED_REPLY),
        (404, ModelErrorKind.SERVER_ERROR),
        (401, ModelErrorKind.SERVER_ERROR),
        (429, ModelErrorKind.RATE_LIMITED),
        (500, ModelErrorKind.SERVER_ERROR),
    ],
)
def test_a_body_that_never_ends_is_cut_under_any_status(status: int, kind: ModelErrorKind) -> None:
    """内容是每块 10 万字节、永不结束的数据流，状态码取 200、404、401、429、500。
    读到大小上限就截断，发出的字节数不超过上限加一块。
    200 报 `MALFORMED_REPLY`，429 报 `RATE_LIMITED`，其余三个报 `SERVER_ERROR`。"""
    endless = Endless(b"z" * 100_000)

    result = outcome(httpx.Response(status, stream=endless))

    assert isinstance(result, ModelError)
    assert result.kind is kind
    assert endless.sent * 100_000 <= MAX_ANSWER_BYTES + 100_000


def test_a_body_that_trickles_forever_is_abandoned_at_the_deadline() -> None:
    """时限 3 秒，假时钟每读一次走 0.5 秒，内容是永远一次一个空格的数据流。
    应该报 `TIMED_OUT`，而且发出的块数少于 20。"""
    endless = Endless(b" ")
    plug = CloudModel(
        dataclasses.replace(CLOUD_SETTINGS, timeout_seconds=3),
        transport=mock_transport(lambda _: httpx.Response(200, stream=endless)),
        clock=FakeClock(step=0.5),
    )

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert caught.value.kind is ModelErrorKind.TIMED_OUT
    assert endless.sent < 20


def test_a_redirect_is_not_followed() -> None:
    """服务端回 307 并要求改去别的地址时，插头不跟过去，只发出这一个请求。
    结果报 `SERVER_ERROR`，状态码保留 307。"""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        """记下请求的地址，回一个 307。"""
        seen.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://elsewhere.example/v1"})

    plug = CloudModel(CLOUD_SETTINGS, transport=mock_transport(answer))

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert caught.value.status == 307
    assert len(seen) == 1
