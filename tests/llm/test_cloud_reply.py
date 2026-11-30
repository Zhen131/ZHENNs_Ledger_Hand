"""这个文件测云端插头读回来的东西：一份回复和它的记录，或者一次失败。

正常回答给出文字、模型名、两个词元数，和模型为什么停下。
`stop` 是自己停的，`length` 是写到回复长度上限被截断，别的值或没写都算没报。
状态码 200 却不是约好的样子，一律算 `MALFORMED_REPLY`。
它存在是为了防止云端的怪回答被读错，或者读出错的记录。值都是编的。
"""

from __future__ import annotations

import json

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.ports import FinishReason, Message, ModelError, ModelErrorKind, ModelReply, Role
from tests.llm.fake_cloud import CLOUD_SETTINGS, MODEL, completion
from tests.llm.fake_server import FakeClock, FakeServer, json_response

HELLO = [Message(Role.USER, "Greet the invented baker.")]


def answered(response: httpx.Response, clock: FakeClock | None = None) -> ModelReply:
    """让云端插头问一次，把 `response` 当作服务端的回答，返回读出的回复。"""
    server = FakeServer([response])
    if clock is None:
        return CloudModel(CLOUD_SETTINGS, transport=server.transport).chat(HELLO)
    return CloudModel(CLOUD_SETTINGS, transport=server.transport, clock=clock).chat(HELLO)


def fails_as(response: httpx.Response) -> ModelError:
    """要求这份回答读不成回复，把抛出的 `ModelError` 交回。"""
    with pytest.raises(ModelError) as caught:
        answered(response)
    return caught.value


# --- 正常的回答 ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("finish", "expected"),
    [
        ("stop", FinishReason.STOPPED),
        ("length", FinishReason.LENGTH_LIMIT),
        ("content_filter", FinishReason.NOT_REPORTED),
        (None, FinishReason.NOT_REPORTED),
    ],
)
def test_a_normal_answer_gives_the_text_the_model_the_tokens_and_why_it_stopped(
    finish: str | None, expected: FinishReason
) -> None:
    """正常回答读出文字 `{"trades": []}`、模型名、812 个提问词元和 9 个回复词元。
    停下的原因按 `finish_reason` 来：`stop` 是停了，`length` 是到上限，
    `content_filter` 和没写（`None`）都算没报。"""
    reply = answered(json_response(200, completion('{"trades": []}', finish=finish)))

    assert reply.text == '{"trades": []}'
    assert reply.record.model == MODEL
    assert reply.record.prompt_tokens == 812
    assert reply.record.reply_tokens == 9
    assert reply.record.finish is expected


def test_an_answer_without_a_finish_reason_at_all_says_not_reported() -> None:
    """回答里连 `finish_reason` 这个字段都没有时，停下的原因算没报。"""
    body = completion()
    choices = body["choices"]
    assert isinstance(choices, list)
    del choices[0]["finish_reason"]

    assert answered(json_response(200, body)).record.finish is FinishReason.NOT_REPORTED


def test_the_time_spent_is_measured_on_this_side() -> None:
    """耗时由本机的时钟量，不看服务端说的。
    假时钟每读一次走 0.5 秒，记录里的耗时是读的次数减 1 再乘 0.5 秒。"""
    clock = FakeClock(step=0.5)

    reply = answered(json_response(200, completion()), clock)

    assert reply.record.elapsed_seconds == pytest.approx(0.5 * (clock.reads - 1))


def test_text_with_surrounding_blanks_is_kept_as_it_came() -> None:
    """回复文字前后带空格和换行时（「  padded 」加换行），原样保留，不去掉。"""
    assert answered(json_response(200, completion("  padded \n"))).text == "  padded \n"


def test_only_the_first_choice_is_read() -> None:
    """回答里有两个选项时，只读第一个，回复文字是「first」。"""
    body = completion("first")
    choices = body["choices"]
    assert isinstance(choices, list)
    choices.append({"index": 1, "message": {"role": "assistant", "content": "second"}})

    assert answered(json_response(200, body)).text == "first"


@pytest.mark.parametrize(
    ("fields", "model", "prompt_tokens", "reply_tokens"),
    [
        ({"usage": None}, MODEL, None, None),
        ({"usage": []}, MODEL, None, None),
        ({"usage": {"prompt_tokens": -1, "completion_tokens": True}}, MODEL, None, None),
        ({"usage": {"prompt_tokens": 1.5, "completion_tokens": "9"}}, MODEL, None, None),
        ({"usage": {"prompt_tokens": 10**30}}, MODEL, 10**30, None),
        ({"model": 7}, CLOUD_SETTINGS.model, 812, 9),
        ({"model": ""}, CLOUD_SETTINGS.model, 812, 9),
        ({"model": "x" * 257}, CLOUD_SETTINGS.model, 812, 9),
        ({"model": "\x1b[31m"}, CLOUD_SETTINGS.model, 812, 9),
        ({"model": "invented-cloud-model-2026-10-01"}, "invented-cloud-model-2026-10-01", 812, 9),
    ],
)
def test_odd_record_fields_say_not_reported_rather_than_fail(
    fields: dict[str, object], model: str, prompt_tokens: int | None, reply_tokens: int | None
) -> None:
    """记录里的词元数或模型名写得怪时不报错：词元数算没报，模型名退回请求的那个。
    例如 `usage` 是 `None`，或词元数是负数、布尔、小数；`model` 是 7、空串或 257 个字符。
    例外：提问词元数是 10 的 30 次方时原样保留，别的合法模型名则采用它。"""
    reply = answered(json_response(200, completion(**fields)))

    assert reply.record.model == model
    assert reply.record.prompt_tokens == prompt_tokens
    assert reply.record.reply_tokens == reply_tokens


def test_a_record_without_usage_or_model_names_the_model_asked() -> None:
    """回答里没有 `usage` 也没有 `model` 时，记录里的模型名是请求的那个。
    两个词元数和停下的原因都算没报。"""
    body = {"choices": [{"message": {"content": "text"}}]}

    reply = answered(json_response(200, body))

    assert reply.record.model == CLOUD_SETTINGS.model
    assert reply.record.prompt_tokens is None
    assert reply.record.reply_tokens is None
    assert reply.record.finish is FinishReason.NOT_REPORTED


# --- 状态码 200 但样子不对 ---------------------------------------------------------


MALFORMED = [
    pytest.param(b"<html>", "is not JSON", id="not json"),
    pytest.param(b"\xff\xfe", "is not UTF-8 text", id="not utf-8"),
    pytest.param(b"[]", "is not a JSON object", id="a list"),
    pytest.param(b'{"value": NaN}', "is not JSON", id="nan"),
    pytest.param(b"{}", "has no choices", id="no choices"),
    pytest.param(b'{"choices": []}', "has no choices", id="no choice in the list"),
    pytest.param(b'{"choices": {"0": {}}}', "has no choices", id="choices not a list"),
    pytest.param(b'{"choices": ["text"]}', "is not an object", id="a choice that is text"),
    pytest.param(b'{"choices": [{}]}', "has no message", id="no message"),
    pytest.param(b'{"choices": [{"message": "hi"}]}', "has no message", id="message not object"),
    pytest.param(b'{"choices": [{"message": {}}]}', "has no text", id="no content"),
    pytest.param(
        b'{"choices": [{"message": {"content": null, "refusal": "no"}}]}',
        "has no text",
        id="content null",
    ),
    pytest.param(b'{"choices": [{"message": {"content": ["a"]}}]}', "has no text", id="a list"),
    pytest.param(b'{"choices": [{"message": {"content": ""}}]}', "empty reply", id="empty"),
    pytest.param(b'{"choices": [{"message": {"content": " \\n"}}]}', "empty reply", id="blank"),
    pytest.param(
        b'{"choices": [{"message": {"content": "\\ud800"}}]}', "not valid Unicode", id="surrogate"
    ),
    pytest.param(
        json.dumps({"error": {"message": "invented"}}).encode(), "has no choices", id="an error"
    ),
]


@pytest.mark.parametrize(("body", "why"), MALFORMED)
def test_status_200_in_any_other_shape_is_a_malformed_reply(body: bytes, why: str) -> None:
    """状态码 200 的内容是表里 17 种坏样子之一，例如不是 JSON、缺选项、文字为空白。
    每一种都报 `MALFORMED_REPLY`，信息里带表里写的那句原因，状态码是 200。"""
    error = fails_as(httpx.Response(200, content=body))

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert why in error.message
    assert error.status == 200
