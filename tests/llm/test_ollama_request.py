"""这个文件测发给 Ollama 聊天接口的请求内容怎么写出来：字段、选项、编码。
它存在是为了防参数放进了 Ollama 读不到的字段名，或形状不对、不能写成 JSON 的调用被发出去。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.llm.ollama_request import CHAT_PATH, OPTION_FIELDS, chat_body, encode
from ledger_hand.ports import Message, ModelParameters, Role

PARAMETERS = ModelParameters(
    temperature=0.3, top_p=0.95, max_reply_tokens=256, context_tokens=4096, timeout_seconds=60
)
MESSAGES = [Message(Role.USER, "两万三 at 9:40, an invented line")]


def test_the_endpoint_is_ollamas_own_chat() -> None:
    """聊天路径是 Ollama 自己的 `/api/chat`。"""
    assert CHAT_PATH == "/api/chat"


def test_each_parameter_goes_into_the_option_ollama_reads() -> None:
    """4 个采样参数各对应 Ollama 读的选项名：
    温度、top_p 同名，最多回答的 token 数是 `num_predict`，能装下的是 `num_ctx`。"""
    # 这张对照表是照 Ollama 聊天接口的文档手写的。
    assert OPTION_FIELDS == {
        "temperature": "temperature",
        "top_p": "top_p",
        "max_reply_tokens": "num_predict",
        "context_tokens": "num_ctx",
    }


def test_the_body_holds_the_model_messages_options_and_no_streaming() -> None:
    """不带回答格式时，请求内容恰好是模型、消息、`stream` 为假、选项 4 个字段。
    温度 0.3、top_p 0.95、最多回答 256、能装下 4096。"""
    body = chat_body("qwen2.5:7b", MESSAGES, None, PARAMETERS)

    assert body == {
        "model": "qwen2.5:7b",
        "messages": [{"role": "user", "content": MESSAGES[0].content}],
        "stream": False,
        "options": {"temperature": 0.3, "top_p": 0.95, "num_predict": 256, "num_ctx": 4096},
    }


def test_a_schema_goes_into_format_as_the_same_object() -> None:
    """给了回答格式，就放进 `format`，而且是同一个对象，没有复制。"""
    schema = {"type": "object", "properties": {"b": {}, "a": {}}}

    body = chat_body("m", MESSAGES, schema, PARAMETERS)

    assert body["format"] is schema


def test_the_encoded_body_is_utf8_json_and_keeps_text_as_written() -> None:
    """编码后是 UTF-8 的 JSON，读回来的消息和原来一样。
    中文「两万三」原样写进去，不写成转义。"""
    raw = encode(chat_body("m", MESSAGES, None, PARAMETERS))

    assert json.loads(raw.decode("utf-8"))["messages"][0]["content"] == MESSAGES[0].content
    assert "两万三".encode() in raw


@pytest.mark.parametrize(
    "body",
    [
        {"format": {1, 2}},
        {"x": float("nan")},
        {"x": float("inf")},
        {"x": object()},
        {"x": "\ud800"},
    ],
)
def test_a_body_that_cannot_be_written_as_json_is_refused(body: dict[str, object]) -> None:
    """5 种写不成 JSON 的内容报 `ValueError`，信息里有「cannot be written as JSON」。
    例如集合、`nan`、`inf`、一个普通对象、不能编码的字符。"""
    with pytest.raises(ValueError, match="cannot be written as JSON"):
        encode(body)


def test_a_deeply_nested_schema_is_refused_not_crashed() -> None:
    """回答格式套了 100000 层时，报 `ValueError`，程序不崩。"""
    nested: dict[str, object] = {}
    for _ in range(100_000):
        nested = {"a": nested}

    with pytest.raises(ValueError):
        encode({"format": nested})


@pytest.mark.parametrize(
    ("messages", "schema", "parameters", "error"),
    [
        ([], None, PARAMETERS, ValueError),
        ((), None, PARAMETERS, ValueError),
        ("text", None, PARAMETERS, TypeError),
        (b"bytes", None, PARAMETERS, TypeError),
        (None, None, PARAMETERS, TypeError),
        ([Message(Role.USER, "a"), "b"], None, PARAMETERS, TypeError),
        (MESSAGES, ["not", "a", "mapping"], PARAMETERS, TypeError),
        (MESSAGES, "json", PARAMETERS, TypeError),
        (MESSAGES, None, {"temperature": 0}, TypeError),
    ],
)
def test_a_call_in_the_wrong_shape_is_refused(
    messages: object, schema: object, parameters: object, error: type[Exception]
) -> None:
    """9 种形状不对的调用被拒绝：空的消息列表和元组报 `ValueError`。
    消息不是列表、列表里混进字符串、格式是列表或字符串、参数是字典，报 `TypeError`。"""
    with pytest.raises(error):
        chat_body("m", messages, schema, parameters)  # type: ignore[arg-type]
