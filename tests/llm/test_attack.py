"""这个文件测手对「怪的、坏的、有敌意的回答」的抵抗力：把它们喂给整个本机插头。

每种情况只许两种结局：得到一份回复，或者一个六种失败之一的 `ModelError`。
抛出别的错误，或者永远不结束，测试都算失败。
永不结束的内容会在大小上限处被截断，一点点往外挤的内容会在时限处被放弃。
它存在是为了防止坏回答让手崩溃、卡死或吃光内存。
随机的几条用固定的种子，每次喂的内容一样。
"""

from __future__ import annotations

import gzip
import json
import random

import httpx
import pytest

from ledger_hand.llm.exchange import MAX_ANSWER_BYTES
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.ports import Message, ModelError, ModelErrorKind, ModelReply, Role
from ledger_hand.settings import ModelSettings
from tests.llm.fake_server import SETTINGS, Endless, FakeClock, Pieces, chat_reply, mock_transport

HELLO = [Message(Role.USER, "hello")]
GOOD = json.dumps(chat_reply('{"fruit": "pear"}')).encode("utf-8")
STATUSES = [200, 200, 200, 201, 204, 301, 400, 404, 418, 429, 500, 503, 599]


def outcome(
    response: httpx.Response, settings: ModelSettings = SETTINGS
) -> ModelReply | ModelError:
    """让本机插头问一次，返回它得到的回复或抛出的 `ModelError`。"""
    plug = OllamaModel(settings, transport=mock_transport(lambda _: response))
    try:
        return plug.chat(HELLO)
    except ModelError as error:
        return error


def expect_error(response: httpx.Response) -> ModelError:
    """让插头问一次，并要求结果是 `ModelError`，把它交回。"""
    result = outcome(response)
    assert isinstance(result, ModelError), f"expected a failure, got {result!r}"
    return result


def test_every_prefix_of_a_good_answer_is_malformed_and_only_the_whole_one_succeeds() -> None:
    """一份好回答被截成任何更短的开头（长度从 0 到差一个字节），都报 `MALFORMED_REPLY`。
    只有完整的整份才得到回复。"""
    for end in range(len(GOOD)):
        result = expect_error(httpx.Response(200, content=GOOD[:end]))
        assert result.kind is ModelErrorKind.MALFORMED_REPLY, end
    assert isinstance(outcome(httpx.Response(200, content=GOOD)), ModelReply)


def test_random_bytes_under_any_status_end_in_a_reply_or_a_known_failure() -> None:
    """用固定种子造 400 份随机字节，状态码从 200、201、204、301、400 等十一种里随机挑。
    每份都得到 `ModelError`，种类属于六种之一。"""
    chance = random.Random(20261005)
    for _ in range(400):
        body = bytes(chance.randrange(256) for _ in range(chance.randrange(300)))
        status = chance.choice(STATUSES)
        result = outcome(httpx.Response(status, content=body))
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
FIELDS = ["model", "message", "done", "done_reason", "prompt_eval_count", "eval_count", "content"]


@pytest.mark.parametrize("field", FIELDS)
def test_any_odd_value_in_any_field_ends_in_a_reply_or_a_known_failure(field: str) -> None:
    """回答里的 `model`、`message`、`done`、`content` 等七个字段，逐个换成十五种怪值。
    每个结果要么是 `MALFORMED_REPLY`，要么是文字能编成 UTF-8 的回复。"""
    for value in ODD_VALUES:
        data = chat_reply("text")
        if field == "content":
            data["message"] = {"role": "assistant", "content": value}
        else:
            data[field] = value
        result = outcome(httpx.Response(200, content=json.dumps(data).encode("utf-8")))
        if isinstance(result, ModelError):
            assert result.kind is ModelErrorKind.MALFORMED_REPLY, (field, value)
        else:
            assert isinstance(result.text, str)
            result.text.encode("utf-8")


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (200, ModelErrorKind.MALFORMED_REPLY),
        (404, ModelErrorKind.SERVER_ERROR),
        (429, ModelErrorKind.RATE_LIMITED),
        (500, ModelErrorKind.SERVER_ERROR),
        (302, ModelErrorKind.SERVER_ERROR),
    ],
)
def test_a_body_that_never_ends_is_cut_under_any_status(status: int, kind: ModelErrorKind) -> None:
    """内容是每块 10 万字节、永不结束的数据流，状态码取 200、404、429、500、302。
    读到大小上限就截断，发出的字节数不超过上限加一块。
    200 报 `MALFORMED_REPLY`，404、500、302 报 `SERVER_ERROR`，429 报 `RATE_LIMITED`。"""
    endless = Endless(b"z" * 100_000)

    error = expect_error(httpx.Response(status, stream=endless))

    assert error.kind is kind
    assert endless.sent * 100_000 <= MAX_ANSWER_BYTES + 100_000


def test_a_body_that_trickles_forever_is_abandoned_at_the_deadline() -> None:
    """时限 3 秒，假时钟每读一次走 0.5 秒，内容是永远一次一个空格的数据流。
    应该报 `TIMED_OUT`，而且发出的块数少于 20。"""
    endless = Endless(b" ")
    clock = FakeClock(step=0.5)
    plug = OllamaModel(
        ModelSettings(timeout_seconds=3, retries=0),
        transport=mock_transport(lambda _: httpx.Response(200, stream=endless)),
        clock=clock,
    )

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert caught.value.kind is ModelErrorKind.TIMED_OUT
    assert endless.sent < 20


def test_a_character_split_across_two_pieces_is_put_back_together() -> None:
    """回答里的「中」字被切在两块之间，只有它的第一个字节在前一块。
    拼回来后，回复的文字是「中文」。"""
    body = json.dumps(chat_reply("中文"), ensure_ascii=False).encode("utf-8")
    cut = body.index("中".encode()) + 1

    result = outcome(httpx.Response(200, stream=Pieces([body[:cut], body[cut:]])))

    assert isinstance(result, ModelReply)
    assert result.text == "中文"


def test_a_compressed_bomb_is_malformed_without_being_expanded() -> None:
    """回答文字有大小上限的 8 倍长，被 gzip 压成很小一块发来。
    应该报 `MALFORMED_REPLY`，不能展开到占满内存。"""
    bomb = gzip.compress(json.dumps(chat_reply("0" * (MAX_ANSWER_BYTES * 8))).encode())
    response = httpx.Response(200, stream=Pieces([bomb]), headers={"Content-Encoding": "gzip"})

    assert expect_error(response).kind is ModelErrorKind.MALFORMED_REPLY


def test_an_answer_in_utf16_is_malformed() -> None:
    """回答的内容用 UTF-16 编码时，应该报 `MALFORMED_REPLY`。"""
    body = json.dumps(chat_reply("text")).encode("utf-16")

    assert expect_error(httpx.Response(200, content=body)).kind is ModelErrorKind.MALFORMED_REPLY


def test_terminal_control_codes_in_a_connection_error_are_made_harmless() -> None:
    """连接错误的信息里带终端控制码（清屏、响铃）时，错误文字里不留原始控制字符。
    它们被改写成看得见的 `\\x1b[2J` 这类写法。"""
    plug = OllamaModel(
        SETTINGS,
        transport=mock_transport(_raise(httpx.ConnectError("refused\x1b[2J\x1b[H\x07"))),
    )

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert "\x1b" not in str(caught.value)
    assert "\x07" not in str(caught.value)
    assert "\\x1b[2J" in str(caught.value)


def test_a_huge_server_message_is_cut_short_in_the_error() -> None:
    """连接错误的信息长达 100 万个字符时，错误文字被截短，不到 1000 个字符。"""
    plug = OllamaModel(
        SETTINGS, transport=mock_transport(_raise(httpx.ConnectError("e" * 1_000_000)))
    )

    with pytest.raises(ModelError) as caught:
        plug.chat(HELLO)

    assert len(str(caught.value)) < 1000


def test_a_long_reply_under_the_cap_comes_back_whole() -> None:
    """回复文字长度是大小上限的一半时，没超上限，原样完整地交回。"""
    text = "w" * (MAX_ANSWER_BYTES // 2)

    result = outcome(httpx.Response(200, content=json.dumps(chat_reply(text)).encode()))

    assert isinstance(result, ModelReply)
    assert result.text == text


def test_an_address_with_a_path_keeps_its_path() -> None:
    """地址带路径时，例如 `https://models.example/ollama`，请求发到它后面加 `/api/chat`。"""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=GOOD)

    settings = ModelSettings(base_url="https://models.example/ollama", retries=0)
    OllamaModel(settings, transport=mock_transport(answer)).chat(HELLO)

    assert seen == ["https://models.example/ollama/api/chat"]


def test_an_ipv6_address_is_used_as_given() -> None:
    """地址写成 IPv6 的 `http://[::1]:11434` 时，请求的主机就是 `::1`。"""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        return httpx.Response(200, content=GOOD)

    OllamaModel(
        ModelSettings(base_url="http://[::1]:11434"), transport=mock_transport(answer)
    ).chat(HELLO)

    assert seen == ["::1"]


def test_a_reply_made_only_of_invisible_characters_still_counts_as_text() -> None:
    """回复文字只有一个零宽空格（U+200B）时，它不算空白，仍然得到回复。
    只有真正的空白才算空回复，别的由调用方自己判断。"""
    result = outcome(httpx.Response(200, content=json.dumps(chat_reply("​")).encode()))

    assert isinstance(result, ModelReply)


def _raise(error: Exception) -> object:
    """造出一个一被叫到就抛出 `error` 的回答函数。"""

    def answer(_: httpx.Request) -> httpx.Response:
        raise error

    return answer
