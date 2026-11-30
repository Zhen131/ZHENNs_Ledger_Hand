"""这个文件测怎样读聊天请求的回答：读成回复加记录，或判定是哪一种失败。
它存在是为了防三种出错。
一是把奇怪的回答当成功收下，二是把失败分错类。
三是极端的 JSON（套几十万层、上千位的数）把程序弄崩。
记录里的模型名、词数、结束原因读不出时，写「没报」，不让调用失败。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.llm.exchange import Answer, Endpoint
from ledger_hand.llm.ollama_reply import read_chat_answer
from ledger_hand.ports import FinishReason, ModelError, ModelErrorKind, ModelReply
from tests.llm.fake_server import chat_reply

ENDPOINT = Endpoint(base_url="http://127.0.0.1:11434", api_key=None)
ASKED = "qwen2.5:7b"


def read(status: int, body: bytes, problem: str | None = None) -> ModelReply:
    """把一份 `Answer` 交给 `read_chat_answer` 读，假定请求的是 `ASKED`、耗时 2.5 秒。"""
    answer = Answer(status, body, problem)
    return read_chat_answer(answer, ENDPOINT, requested_model=ASKED, elapsed_seconds=2.5)


def read_json(data: object, status: int = 200) -> ModelReply:
    """把 `data` 写成 JSON 当回答正文来读，状态码默认 200。"""
    return read(status, json.dumps(data).encode("utf-8"))


def fails_as(status: int, body: bytes, problem: str | None = None) -> ModelError:
    """读一份回答，要求它抛 `ModelError`，把这个错误交回来。"""
    with pytest.raises(ModelError) as caught:
        read(status, body, problem)
    return caught.value


def test_a_normal_answer_gives_the_text_and_every_part_of_the_record() -> None:
    """正常回答给出回答文字和完整的记录。
    模型名 `qwen2.5:7b-instruct`，耗时 2.5 秒，
    提问用了 44 个 token，回答用了 14 个，正常停止。"""
    reply = read_json(chat_reply("the text", model="qwen2.5:7b-instruct"))

    assert reply.text == "the text"
    assert reply.record.model == "qwen2.5:7b-instruct"
    assert reply.record.elapsed_seconds == 2.5
    assert reply.record.prompt_tokens == 44
    assert reply.record.reply_tokens == 14
    assert reply.record.finish is FinishReason.STOPPED


def test_text_with_surrounding_blanks_is_kept_as_it_came() -> None:
    """回答文字前后的空白和换行原样保留，不去掉。"""
    assert read_json(chat_reply("  padded \n")).text == "  padded \n"


@pytest.mark.parametrize(
    ("fields", "model", "prompt_tokens", "reply_tokens", "finish"),
    [
        ({"done_reason": "length"}, ASKED, 44, 14, FinishReason.LENGTH_LIMIT),
        ({"done_reason": "unload"}, ASKED, 44, 14, FinishReason.NOT_REPORTED),
        ({"done_reason": None}, ASKED, 44, 14, FinishReason.NOT_REPORTED),
        ({"done_reason": ["stop"]}, ASKED, 44, 14, FinishReason.NOT_REPORTED),
        ({"done_reason": {"why": "stop"}}, ASKED, 44, 14, FinishReason.NOT_REPORTED),
        ({"prompt_eval_count": -1, "eval_count": True}, ASKED, None, None, FinishReason.STOPPED),
        ({"prompt_eval_count": 1.5, "eval_count": "14"}, ASKED, None, None, FinishReason.STOPPED),
        ({"prompt_eval_count": None, "eval_count": [1]}, ASKED, None, None, FinishReason.STOPPED),
        ({"prompt_eval_count": 10**30}, ASKED, 10**30, 14, FinishReason.STOPPED),
        ({"model": 7}, ASKED, 44, 14, FinishReason.STOPPED),
        ({"model": ""}, ASKED, 44, 14, FinishReason.STOPPED),
        ({"model": "evil\x1b[2J"}, ASKED, 44, 14, FinishReason.STOPPED),
        ({"model": "m" * 257}, ASKED, 44, 14, FinishReason.STOPPED),
    ],
)
def test_odd_record_fields_say_not_reported_instead_of_failing(
    fields: dict[str, object],
    model: str,
    prompt_tokens: int | None,
    reply_tokens: int | None,
    finish: FinishReason,
) -> None:
    """结束原因、词数、模型名里有一项怪时，调用仍成功，文字照拿，只有这一项写成「没报」。
    没报的写法：`NOT_REPORTED`、词数为空、模型名改用请求的那个。
    另有 `length` 记成 `LENGTH_LIMIT`，10 的 30 次方的词数照收。"""
    body = chat_reply("text", model=ASKED)
    body.update(fields)

    reply = read_json(body)

    assert reply.text == "text"
    assert reply.record.model == model
    assert reply.record.prompt_tokens == prompt_tokens
    assert reply.record.reply_tokens == reply_tokens
    assert reply.record.finish is finish


def test_missing_record_fields_say_not_reported() -> None:
    """回答里只有消息和 `done` 时，模型名用请求的那个，
    词数没有，结束原因是 `NOT_REPORTED`。"""
    reply = read_json({"message": {"content": "text"}, "done": True})

    assert reply.record.model == ASKED
    assert reply.record.prompt_tokens is None
    assert reply.record.reply_tokens is None
    assert reply.record.finish is FinishReason.NOT_REPORTED


@pytest.mark.parametrize(
    "error_text",
    [
        'model "qwen9:1b" not found, try pulling it first',
        "model 'qwen9:1b' not found",
        "Model Not Found",
    ],
)
def test_a_404_saying_not_found_is_model_not_found(error_text: str) -> None:
    """404 的 `error` 文字里有「not found」和「model」时，报 `MODEL_NOT_FOUND`，带状态码 404，
    信息里有请求的模型名。共 3 种说法：两种引号和一句大小写混写的。"""
    error = fails_as(404, json.dumps({"error": error_text}).encode())

    assert error.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert error.status == 404
    assert ASKED in error.message


@pytest.mark.parametrize(
    "body",
    [
        b"404 page not found",
        b"",
        b'{"error": "no route"}',
        b'{"error": ["not found"]}',
        b'{"message": "not found"}',
        b'["not found"]',
        b"\xff not found",
    ],
)
def test_any_other_404_is_a_server_error_with_the_raw_status(body: bytes) -> None:
    """其余 7 种 404，报 `SERVER_ERROR`，带状态码 404。
    例如纯文字、空的、`error` 里没有「model」、`error` 是列表、没有 `error`、不是 UTF-8。"""
    error = fails_as(404, body)

    assert error.kind is ModelErrorKind.SERVER_ERROR
    assert error.status == 404


def test_a_404_whose_body_could_not_be_read_is_a_server_error() -> None:
    """404 的正文因为超长没读成时，报 `SERVER_ERROR`。"""
    assert fails_as(404, b"", "is longer than 4194304 bytes").kind is ModelErrorKind.SERVER_ERROR


def test_a_500_whose_body_could_not_be_read_is_still_a_server_error() -> None:
    """500 的正文因为解不出来没读成时，仍报 `SERVER_ERROR`。"""
    assert fails_as(500, b"", "cannot be decoded").kind is ModelErrorKind.SERVER_ERROR


def test_a_429_is_rate_limited_whatever_its_body() -> None:
    """429 不管正文是什么（这里是两个乱字节），都报 `RATE_LIMITED`。"""
    assert fails_as(429, b"\x00\xff").kind is ModelErrorKind.RATE_LIMITED


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (b"", "not JSON"),
        (b"   ", "not JSON"),
        (b"not json", "not JSON"),
        (b'{"message": {"content": "hi"}', "not JSON"),
        (b'{"message": {"content": "hi"}, "done": true, "eval_count": NaN}', "not JSON"),
        (b'{"message": {"content": "hi"}, "done": true, "x": Infinity}', "not JSON"),
        (b"\xef\xbb\xbf{}", "not JSON"),
        (b"\xff\xfe{\x00}\x00", "not UTF-8"),
        (b"\xc3\x28", "not UTF-8"),
        (b"null", "not a JSON object"),
        (b"[]", "not a JSON object"),
        (b'"text"', "not a JSON object"),
        (b"42", "not a JSON object"),
        (b"{}", "has no message"),
        (b'{"message": "hi", "done": true}', "has no message"),
        (b'{"message": ["hi"], "done": true}', "has no message"),
        (b'{"message": {}, "done": true}', "has no text"),
        (b'{"message": {"content": null}, "done": true}', "has no text"),
        (b'{"message": {"content": 7}, "done": true}', "has no text"),
        (b'{"message": {"content": ["a"]}, "done": true}', "has no text"),
        (b'{"message": {"content": ""}, "done": true}', "empty reply"),
        (b'{"message": {"content": " \\n\\t "}, "done": true}', "empty reply"),
        (b'{"message": {"content": "a\\ud800b"}, "done": true}', "not valid Unicode"),
        (b'{"message": {"content": "hi"}}', "not marked as complete"),
        (b'{"message": {"content": "hi"}, "done": false}', "not marked as complete"),
        (b'{"message": {"content": "hi"}, "done": "true"}', "not marked as complete"),
        (b'{"message": {"content": "hi"}, "done": 1}', "not marked as complete"),
        (b'{"error": "something failed"}', "has no message"),
    ],
)
def test_a_200_in_any_other_shape_is_malformed(body: bytes, why: str) -> None:
    """状态码 200 但形状不对的 28 种回答，都报 `MALFORMED_REPLY`，带状态码 200。
    信息里写明原因：不是 JSON、不是 UTF-8、不是对象、没有 message、没有文字、
    空回复、文字不合法、没标完成。"""
    error = fails_as(200, body)

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert why in error.message
    assert error.status == 200


def test_a_200_whose_body_could_not_be_read_is_malformed_and_says_why() -> None:
    """状态码 200 但正文因为超长没读成时，报 `MALFORMED_REPLY`，信息里有「longer than」。"""
    error = fails_as(200, b"", "is longer than 4194304 bytes")

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert "longer than" in error.message


@pytest.mark.parametrize(
    "body",
    [
        # 测试名用短名字，因为内容本身太长，放不进测试名。
        pytest.param(b"[" * 200_000, id="deep-brackets"),
        pytest.param(b'{"a":' * 200_000, id="deep-objects"),
        b'{"n": ' + b"9" * 5000 + b"}",
    ],
)
def test_extreme_json_is_malformed_not_a_crash(body: bytes) -> None:
    """回答是极端的 JSON：20 万个左方括号、20 万层嵌套对象，或 5000 位的数。
    都报 `MALFORMED_REPLY`，程序不崩。"""
    assert fails_as(200, body).kind is ModelErrorKind.MALFORMED_REPLY
