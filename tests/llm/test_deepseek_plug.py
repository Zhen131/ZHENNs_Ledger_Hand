"""这个文件测 DeepSeek 插头发出去什么，和怎么读回来的东西。

用 DeepSeek 插头时，请求发到 DeepSeek 自己的地址，带它自己的密钥。
回复格式要的是一个 JSON 对象，不是回复格式表，思考也关掉。
云端插头在自己设的地址上，发法和以前一样。点名要的模型就照名字去问。
它存在是为了防止两种插头的发法串了，或者 DeepSeek 的密钥和报错内容漏出去。
值都是编的，没有东西离开本进程。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel, forget_dropped_formats, reply_format_now
from ledger_hand.llm.connect import check_plug, connect_model
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from ledger_hand.settings import (
    DEEPSEEK_ADDRESS,
    DEEPSEEK_MODEL,
    ModelSettings,
    Plug,
    ReplyFormat,
    Secret,
    SettingsError,
    Thinking,
    Variable,
)
from tests.llm.fake_cloud import CLOUD_SETTINGS, completion, error_body
from tests.llm.fake_deepseek import GENERAL_KEY, KEY, deepseek_settings, sent_body
from tests.llm.fake_server import FakeServer, json_response

HELLO = [Message(Role.SYSTEM, "Reply with a JSON object."), Message(Role.USER, "hello")]
TABLE = {"type": "object", "properties": {"fruit": {"type": "string"}}, "required": ["fruit"]}
# 提示里没有 json 这个词时，DeepSeek 回的那句话，照它文档里写的。
NO_JSON_WORD = "Prompt must contain the word 'json' in some form to use 'response_format'"


@pytest.fixture(autouse=True)
def every_service_asks_its_own_way() -> Iterator[None]:
    """每条测试前后，都忘掉「哪个服务不收 JSON 对象」这条记忆，免得测试之间互相影响。"""
    forget_dropped_formats()
    yield
    forget_dropped_formats()


def one_call(settings: ModelSettings, *answers: object) -> FakeServer:
    """用 `settings` 带回复格式表问一次，不给回答就用一份正常回答，交回假服务。"""
    steps = [json_response(200, completion())] if not answers else list(answers)
    server = FakeServer(steps)  # type: ignore[arg-type]
    CloudModel(settings, transport=server.transport).chat(HELLO, reply_schema=TABLE)
    return server


# --- 发到哪、发什么 -----------------------------------------------------------------


def test_a_call_with_a_table_goes_to_deepseek_asking_for_a_json_object() -> None:
    """带回复格式表的调用发到 `https://api.deepseek.com/chat/completions`，带 DeepSeek 的假密钥。
    模型是 `deepseek-v4-pro`，思考关掉，回复格式只要 JSON 对象，内容里没有 `json_schema`。
    请求里的字段按固定顺序排：模型、消息、温度、`top_p`、`max_tokens`、回复格式、思考。"""
    (sent,) = one_call(deepseek_settings()).requests

    body = sent_body(sent)
    assert str(sent.url) == "https://api.deepseek.com/chat/completions"
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert body["model"] == "deepseek-v4-pro"
    assert body["thinking"] == {"type": "disabled"}
    assert body["response_format"] == {"type": "json_object"}
    assert "json_schema" not in sent.content.decode("utf-8")
    assert list(body) == [
        "model",
        "messages",
        "temperature",
        "top_p",
        "max_tokens",
        "response_format",
        "thinking",
    ]


def test_a_call_without_a_table_sends_no_response_format_but_still_turns_thinking_off() -> None:
    """调用没带回复格式表时，请求里没有 `response_format`。
    思考照样关掉。"""
    server = FakeServer([json_response(200, completion("hi"))])

    CloudModel(deepseek_settings(), transport=server.transport).chat(HELLO)

    body = sent_body(server.requests[0])
    assert "response_format" not in body
    assert body["thinking"] == {"type": "disabled"}


def test_the_effective_settings_fill_in_the_address_and_the_model() -> None:
    """DeepSeek 插头实际生效的设置，地址和模型名是 DeepSeek 自己的那一对。"""
    settings = deepseek_settings()

    assert (settings.base_url, settings.model) == (DEEPSEEK_ADDRESS, DEEPSEEK_MODEL)


# --- 点名的模型照名字去问 -----------------------------------------------------------


@pytest.mark.parametrize("model", ["deepseek-flash", "qwen2.5:7b"])
def test_a_model_named_is_asked_as_named(model: str) -> None:
    """点名的模型就照名字发出去：`deepseek-flash`，或 `qwen2.5:7b` 这样不属于 DeepSeek 的名字。
    请求里的模型名和点的名一样。"""
    named = deepseek_settings(model="deepseek-flash") if model == "deepseek-flash" else None
    settings = named or dataclasses.replace(deepseek_settings(), model=model)

    (sent,) = one_call(settings).requests

    assert sent_body(sent)["model"] == model


# --- 云端插头在自己设的地址上，发法和以前一样 -----------------------------------------


def test_the_cloud_plug_sends_as_before_with_the_general_key() -> None:
    """云端插头即使设了 DeepSeek 的密钥，发法也和以前一样。
    回复格式是严格的 `json_schema`，没有 `thinking` 字段，`Authorization` 头里用云端自己的密钥。"""
    settings = dataclasses.replace(
        CLOUD_SETTINGS, plug=Plug.CLOUD, deepseek_key=Secret("sk-invented-other-0123456789ab")
    )

    (sent,) = one_call(settings).requests

    body = sent_body(sent)
    assert body["response_format"]["type"] == "json_schema"  # type: ignore[index]
    assert body["response_format"]["json_schema"]["strict"] is True  # type: ignore[index]
    assert "thinking" not in body
    assert sent.headers["authorization"] == f"Bearer {CLOUD_SETTINGS.api_key.reveal()}"  # type: ignore[union-attr]


def test_the_general_key_is_never_sent_to_deepseek() -> None:
    """DeepSeek 插头的设置里同时放了一把通用密钥时，这把通用密钥不发给 DeepSeek。
    请求头和内容里都找不到它。"""
    settings = deepseek_settings(api_key=Secret(GENERAL_KEY))

    (sent,) = one_call(settings).requests

    assert GENERAL_KEY not in sent.headers["authorization"]
    assert GENERAL_KEY.encode() not in sent.content


# --- 回答前面有空行 -----------------------------------------------------------------


def test_blank_lines_before_the_answer_are_read_past() -> None:
    """回答的内容前面多了四个空行，读的时候跳过，回复文字是 `{"fruit": "apple"}`。"""
    body = b"\n\n\n\n" + json.dumps(completion()).encode("utf-8")
    server = FakeServer([httpx.Response(200, content=body)])

    reply = CloudModel(deepseek_settings(), transport=server.transport).chat(HELLO)

    assert reply.text == '{"fruit": "apple"}'


# --- 思考 ---------------------------------------------------------------------------


def test_thinking_on_is_refused_naming_the_variable() -> None:
    """设置里要求开思考时，检查和造插头都抛 `SettingsError`。
    报错以思考这个设置的变量名开头。"""
    with pytest.raises(SettingsError) as caught:
        check_plug(deepseek_settings(think=Thinking.ON))
    with pytest.raises(SettingsError):
        connect_model(deepseek_settings(think=Thinking.ON))

    assert str(caught.value).startswith(f"{Variable.THINK.value}: ")


@pytest.mark.parametrize("think", [Thinking.MODEL, Thinking.OFF])
def test_thinking_model_or_off_still_turns_thinking_off(think: Thinking) -> None:
    """思考设成「由模型定」或「关」时，发出去的 `thinking` 都是关掉，
    请求里也没有 `think` 这个字段。"""
    (sent,) = one_call(deepseek_settings(think=think)).requests

    assert sent_body(sent)["thinking"] == {"type": "disabled"}
    assert "think" not in sent_body(sent)


# --- 提示里没有 json 这个词 --------------------------------------------------------


def test_a_refusal_for_want_of_the_word_json_drops_the_json_object_for_good() -> None:
    """DeepSeek 回 400，说提示里没有 json 这个词，插头就不再要 JSON 对象，当场重发一次。
    之后的调用都不带 `response_format`，思考始终关掉。
    DeepSeek 记成「不发」，云端仍是 `json_schema`。"""
    server = FakeServer(
        [
            json_response(400, error_body(NO_JSON_WORD, kind="invalid_request_error")),
            json_response(200, completion()),
            json_response(200, completion()),
            json_response(200, completion()),
        ]
    )
    model = CloudModel(deepseek_settings(), transport=server.transport)

    first = model.chat(HELLO, reply_schema=TABLE)
    for _ in range(2):
        model.chat(HELLO, reply_schema=TABLE)

    assert first.text == '{"fruit": "apple"}'
    bodies = [sent_body(request) for request in server.requests]
    assert bodies[0]["response_format"] == {"type": "json_object"}
    assert all("response_format" not in body for body in bodies[1:])
    assert all(body["thinking"] == {"type": "disabled"} for body in bodies)
    assert reply_format_now(Plug.DEEPSEEK) is ReplyFormat.NOT_SENT
    assert reply_format_now(Plug.CLOUD) is ReplyFormat.JSON_SCHEMA


@pytest.mark.parametrize(
    "answer",
    [
        json_response(400, error_body("invalid model parameters")),
        json_response(422, error_body("json is wrong here")),
    ],
    ids=["400 without the word", "not 400"],
)
def test_other_refusals_keep_the_json_object(answer: object) -> None:
    """别的拒绝不触发这个办法：一个是 400 但没说缺 json 这个词，一个是话里有 json 但不是 400。
    两种都只发出一个请求，抛 `ModelError`，DeepSeek 仍然要 JSON 对象。"""
    server = FakeServer([answer])  # type: ignore[list-item]

    with pytest.raises(ModelError):
        CloudModel(deepseek_settings(), transport=server.transport).chat(HELLO, reply_schema=TABLE)

    assert len(server.requests) == 1
    assert reply_format_now(Plug.DEEPSEEK) is ReplyFormat.JSON_OBJECT


def test_a_call_without_a_table_never_drops_the_json_object() -> None:
    """调用本来就没带回复格式表时，就算回 400 说缺 json 这个词，也不改成「不发」。
    DeepSeek 仍然要 JSON 对象。"""
    server = FakeServer([json_response(400, error_body(NO_JSON_WORD))])

    with pytest.raises(ModelError):
        CloudModel(deepseek_settings(), transport=server.transport).chat(HELLO)

    assert reply_format_now(Plug.DEEPSEEK) is ReplyFormat.JSON_OBJECT


# --- DeepSeek 没有的模型（2026-11-27 实测，状态码是 400）------------------------------


@pytest.mark.parametrize("plug", [Plug.DEEPSEEK, Plug.CLOUD])
def test_a_model_name_it_does_not_take_is_a_missing_model(plug: Plug) -> None:
    """DeepSeek 对不认识的模型名回 400，列出它支持的名字，说「you passed」那个名字。
    DeepSeek 插头和云端插头都报 `MODEL_NOT_FOUND`，状态码 400，不留回话开头。"""
    said = (
        "The supported API model names are deepseek-flash, deepseek-v4-pro, "
        "but you passed invented-model-x."
    )
    server = FakeServer([json_response(400, error_body(said, kind="invalid_request_error"))])
    settings = dataclasses.replace(
        deepseek_settings() if plug is Plug.DEEPSEEK else CLOUD_SETTINGS,
        plug=plug,
        model="invented-model-x",
    )

    with pytest.raises(ModelError) as caught:
        CloudModel(settings, transport=server.transport).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert caught.value.status == 400
    assert caught.value.snippet is None


def test_a_400_that_names_another_model_is_not_a_missing_model() -> None:
    """400 里说的「you passed」是别的模型名，不是这次请求的那个时，不算找不到模型。
    报 `SERVER_ERROR`。"""
    said = "The supported API model names are deepseek-flash, but you passed other-model."
    server = FakeServer([json_response(400, error_body(said))])

    with pytest.raises(ModelError) as caught:
        CloudModel(deepseek_settings(), transport=server.transport).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR


# --- 用云端类插头时，服务端回的话不留在报错里 --------------------------------------------


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 429, 500])
@pytest.mark.parametrize("plug", [Plug.DEEPSEEK, Plug.CLOUD])
def test_no_error_keeps_what_the_service_answered(plug: Plug, status: int) -> None:
    """两种插头各试 400、401、402、403、404、429、500 这七个状态码。
    错误里都保留状态码，但不留回话开头，报错文字里也找不到服务端那句话。"""
    server = FakeServer([json_response(status, error_body("Invented refusal ****cdef"))])
    settings = dataclasses.replace(
        deepseek_settings() if plug is Plug.DEEPSEEK else CLOUD_SETTINGS, plug=plug
    )

    with pytest.raises(ModelError) as caught:
        CloudModel(settings, transport=server.transport).chat(HELLO)

    assert caught.value.status == status
    assert caught.value.snippet is None
    assert "Invented refusal" not in str(caught.value)
    assert "cdef" not in str(caught.value)
