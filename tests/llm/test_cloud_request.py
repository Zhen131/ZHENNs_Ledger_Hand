"""这个文件测云端插头发出去什么：发到哪、带哪把密钥、请求内容是什么。

每次调用发到「地址加 `/chat/completions`」，密钥放在 `Authorization` 头里当持有者令牌。
内容里有模型名、消息、三个采样参数，有回复格式表时还有严格的 `response_format`。
模型一次读多少、本机等多久这两样永远不发。
它存在是为了防止密钥漏进地址或内容，或者多发、少发字段。值都是编的，请求不出本进程。
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.cloud_request import CHAT_PATH, PARAMETER_FIELDS, SCHEMA_NAME, chat_body
from ledger_hand.ports import Message, ModelParameters, Role
from tests.llm.fake_cloud import ADDRESS, CLOUD_SETTINGS, KEY, MODEL, completion
from tests.llm.fake_server import FakeServer, json_response

QUESTION = [
    Message(Role.SYSTEM, "You answer about an invented fruit stall."),
    Message(Role.USER, "两万三 apples were sold at the invented stall. Which fruit?"),
]
SCHEMA = {
    "type": "object",
    "properties": {"fruit": {"type": "string"}},
    "required": ["fruit"],
    "additionalProperties": False,
}
UNUSUAL = ModelParameters(
    temperature=0.7, top_p=0.8, max_reply_tokens=77, context_tokens=3333, timeout_seconds=9.5
)


def sent(reply_schema: object = SCHEMA, parameters: ModelParameters | None = None) -> FakeServer:
    """让云端插头问一次，交回记下了这个请求的假服务。"""
    server = FakeServer([json_response(200, completion())])
    CloudModel(CLOUD_SETTINGS, transport=server.transport).chat(
        QUESTION,
        reply_schema=reply_schema,  # type: ignore[arg-type]
        parameters=parameters,
    )
    return server


def test_the_endpoint_is_the_openai_style_chat() -> None:
    """聊天接口的路径常量 `CHAT_PATH` 是 OpenAI 风格的 `/chat/completions`。"""
    assert CHAT_PATH == "/chat/completions"


def test_each_parameter_goes_into_the_field_such_an_endpoint_reads() -> None:
    """三个采样参数写进请求时的字段名：`max_reply_tokens` 写成 `max_tokens`，其余同名。
    这张表是照聊天接口的文档手写的，不是从代码里算出来的。"""
    assert PARAMETER_FIELDS == {
        "temperature": "temperature",
        "top_p": "top_p",
        "max_reply_tokens": "max_tokens",
    }


def test_the_call_goes_to_the_address_and_path_with_the_key_as_a_bearer_token() -> None:
    """请求是 POST，发到「地址加 `/chat/completions`」，内容类型是 JSON。
    密钥只出现在 `Authorization` 头里（`Bearer` 加密钥），地址和内容里都没有。"""
    server = sent()

    (request,) = server.requests
    assert request.method == "POST"
    assert str(request.url) == f"{ADDRESS}/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"] == "application/json"
    assert KEY not in str(request.url)
    assert KEY.encode() not in request.content


def test_the_body_holds_every_field_and_the_strict_schema_and_nothing_else() -> None:
    """带回复格式表和一组特别的参数时，请求内容正好是这些字段，再没有别的。
    有模型名、两条消息、温度 0.7、`top_p` 0.8、`max_tokens` 77，和严格的 `response_format`。"""
    body = sent(parameters=UNUSUAL).sent_json()

    assert body == {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": QUESTION[0].content},
            {"role": "user", "content": QUESTION[1].content},
        ],
        "temperature": 0.7,
        "top_p": 0.8,
        "max_tokens": 77,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": SCHEMA_NAME, "schema": SCHEMA, "strict": True},
        },
    }


def test_how_much_the_model_reads_at_once_and_the_time_allowed_are_never_sent() -> None:
    """参数里模型一次读的长度 3333 和时限 9.5 秒，都不发出去。
    请求内容里找不到 `num_ctx`、`3333`、`timeout`、`9.5`、`options`、`stream` 这些字样。"""
    raw = sent(parameters=UNUSUAL).requests[0].content.decode("utf-8")

    for never in ("num_ctx", "context", "3333", "timeout", "9.5", "options", "stream"):
        assert never not in raw


def test_without_parameters_the_settings_defaults_are_sent() -> None:
    """调用没带参数时，发出的是设置里的默认值：
    温度 0.2、`top_p` 0.9、`max_tokens` 55。"""
    settings = dataclasses.replace(CLOUD_SETTINGS, temperature=0.2, top_p=0.9, max_reply_tokens=55)
    server = FakeServer([json_response(200, completion())])

    CloudModel(settings, transport=server.transport).chat(QUESTION)

    body = server.sent_json()
    assert isinstance(body, dict)
    assert (body["temperature"], body["top_p"], body["max_tokens"]) == (0.2, 0.9, 55)


def test_without_a_schema_no_response_format_is_sent() -> None:
    """调用没带回复格式表时，请求内容里没有 `response_format`。"""
    body = sent(reply_schema=None).sent_json()

    assert isinstance(body, dict)
    assert "response_format" not in body


def test_text_is_sent_as_written() -> None:
    """消息里的中文「两万三」按 UTF-8 原样发出，不改写成转义码。
    读回来的第二条消息内容和原来一样。"""
    raw = sent().requests[0].content

    assert "两万三".encode() in raw
    assert json.loads(raw)["messages"][1]["content"] == QUESTION[1].content


def test_the_schema_object_is_put_in_as_it_is() -> None:
    """`chat_body` 把回复格式表放进 `response_format` 时用的就是同一个对象，没有复制。"""
    body = chat_body(MODEL, QUESTION, SCHEMA, UNUSUAL)

    response_format = body["response_format"]
    assert isinstance(response_format, dict)
    assert response_format["json_schema"]["schema"] is SCHEMA


@pytest.mark.parametrize(
    ("messages", "schema"),
    [
        ([], None),
        ("hello", None),
        (["hello"], None),
        (QUESTION, ["not", "a", "mapping"]),
        (QUESTION, {"a": {1, 2}}),
        (QUESTION, {"a": float("nan")}),
    ],
)
def test_a_call_in_the_wrong_shape_is_refused_before_sending(
    messages: object, schema: object
) -> None:
    """六种形状不对的调用，都在发出之前就被拒绝，抛 `TypeError` 或 `ValueError`。
    例如空消息列表、一句文字当消息、格式表不是字典、格式表里有集合或 NaN。
    拒绝之后，一个请求都没发出。"""
    server = FakeServer([])

    with pytest.raises((TypeError, ValueError)):
        CloudModel(CLOUD_SETTINGS, transport=server.transport).chat(
            messages,  # type: ignore[arg-type]
            reply_schema=schema,  # type: ignore[arg-type]
        )
    assert server.requests == []


def test_building_the_plug_sends_nothing() -> None:
    """只是造出云端插头，不发出任何请求。"""
    server = FakeServer([])

    CloudModel(CLOUD_SETTINGS, transport=server.transport)

    assert server.requests == []


def test_the_plug_itself_does_not_show_the_key() -> None:
    """把插头对象打印出来（它自己和它的属性字典），里面都看不到密钥。"""
    plug = CloudModel(CLOUD_SETTINGS)

    assert KEY not in repr(plug)
    assert KEY not in repr(vars(plug))


def test_settings_that_are_not_settings_are_refused() -> None:
    """造插头时传进去的不是设置对象（给的是一个字典），抛 `TypeError`。"""
    with pytest.raises(TypeError):
        CloudModel({"base_url": ADDRESS})  # type: ignore[arg-type]
