"""这个文件测本机插头带工具的调用，对着假的 Ollama 服务器。
发出去：工具按 Ollama 的形状写，前面的工具调用和结果放回消息里，不带回答格式。
回来：回答文字和按顺序排的调用；调用读不懂就报 `MALFORMED_REPLY`。
云端插头发这种调用用 OpenAI 的写法（其余在 `test_cloud_tools`），重试也和别的调用一样处理。
工具和回答都是编的。
"""

from __future__ import annotations

import dataclasses
import json

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    Role,
    ToolCall,
    ToolCallTurn,
    ToolReply,
    ToolResult,
    ToolSpec,
)
from ledger_hand.settings import Plug
from tests.fakes.scripted_model import ScriptedModel, scripted_record
from tests.llm.fake_cloud import CLOUD_SETTINGS, completion
from tests.llm.fake_server import SETTINGS, FakeServer, chat_reply, json_response

TOOL = ToolSpec(
    name="count_apples",
    description="Counts the invented apples.",
    parameters={"type": "object", "properties": {"colour": {"type": "string"}}},
)
ASKED = [Message(Role.SYSTEM, "You count apples."), Message(Role.USER, "How many red ones?")]


def plug(server: FakeServer) -> OllamaModel:
    """造出对着假服务器的本机插头。"""
    return OllamaModel(SETTINGS, transport=server.transport)


def calling(*calls: object, content: str = "") -> FakeServer:
    """造出只回一份回答的假服务器：这份回答带着传进来的工具调用，文字默认是空的。"""
    message = {"role": "assistant", "content": content, "tool_calls": list(calls)}
    return FakeServer([json_response(200, chat_reply(message=message))])


def function(name: object, arguments: object) -> dict[str, object]:
    """造出回答里的一个工具调用，名字和参数由调用者给，不检查对不对。"""
    return {"id": "call_invented", "function": {"index": 0, "name": name, "arguments": arguments}}


# --- 发出去的请求 ------------------------------------------------------------


def test_the_tools_go_in_ollamas_shape_and_no_schema_is_sent() -> None:
    """带 1 个工具时，请求里的 `tools` 是 Ollama 的形状：类型 function，带名字、说明、参数。
    不带 `format`，`stream` 为假，消息是原来的 2 条。"""
    server = FakeServer([json_response(200, chat_reply("Three."))])

    plug(server).chat_with_tools(ASKED, [TOOL])

    sent = server.sent_json()
    assert isinstance(sent, dict)
    assert sent["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "count_apples",
                "description": "Counts the invented apples.",
                "parameters": {"type": "object", "properties": {"colour": {"type": "string"}}},
            },
        }
    ]
    assert "format" not in sent
    assert sent["stream"] is False
    assert sent["messages"] == [
        {"role": "system", "content": "You count apples."},
        {"role": "user", "content": "How many red ones?"},
    ]


def test_earlier_calls_and_their_results_are_sent_back_in_ollamas_shape() -> None:
    """前面有一次工具调用和它的结果时，放回消息里是 Ollama 的写法。
    助手那条带 `tool_calls`，结果是角色为 `tool` 的一条，带 `tool_name`。"""
    server = FakeServer([json_response(200, chat_reply("Three red ones."))])
    turn = ToolCallTurn(text="", calls=(ToolCall(name="count_apples", arguments={"colour": "红"}),))
    result = ToolResult(name="count_apples", content='{"apples": "3"}')

    plug(server).chat_with_tools([*ASKED, turn, result], [TOOL])

    sent = server.sent_json()
    assert isinstance(sent, dict)
    assert sent["messages"][2:] == [  # type: ignore[index]
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "count_apples", "arguments": {"colour": "红"}}}],
        },
        {"role": "tool", "tool_name": "count_apples", "content": '{"apples": "3"}'},
    ]


@pytest.mark.parametrize(
    "tools",
    [[], [TOOL, TOOL], ["count_apples"]],
    ids=["no tool", "a name twice", "not a ToolSpec"],
)
def test_a_call_with_tools_in_the_wrong_shape_is_refused_before_sending(
    tools: list[object],
) -> None:
    """3 种工具形状不对的调用：没有工具、同一个名字出现两次、里面不是 `ToolSpec`。
    都在发请求前被拒绝，报 `TypeError` 或 `ValueError`，服务器一个请求也没收到。"""
    server = FakeServer([])

    with pytest.raises((TypeError, ValueError)):
        plug(server).chat_with_tools(ASKED, tools)  # type: ignore[arg-type]

    assert server.requests == []


# --- 回来的回答 ---------------------------------------------------------


def test_a_reply_with_calls_and_no_text_gives_the_calls_in_order() -> None:
    """回答里有 2 个工具调用、没有文字时，文字是空的，调用按原来的顺序给出：
    `count_apples`（颜色 red），然后 `count_pears`。记录里的模型名是默认模型。"""
    server = calling(function("count_apples", {"colour": "red"}), function("count_pears", {}))

    reply = plug(server).chat_with_tools(ASKED, [TOOL])

    assert reply.text == ""
    assert reply.calls == (
        ToolCall(name="count_apples", arguments={"colour": "red"}),
        ToolCall(name="count_pears", arguments={}),
    )
    assert reply.record.model == SETTINGS.model


def test_a_reply_with_text_only_gives_the_text_and_no_call() -> None:
    """回答里只有文字时，拿到文字，调用是空的。"""
    server = FakeServer([json_response(200, chat_reply("There are three."))])

    reply = plug(server).chat_with_tools(ASKED, [TOOL])

    assert (reply.text, reply.calls) == ("There are three.", ())


@pytest.mark.parametrize(
    "tool_calls",
    [
        "count_apples",
        ["count_apples"],
        [{"function": "count_apples"}],
        [function(7, {})],
        [function(None, {})],
        [function("count_apples", '{"colour": "red"}')],
        [function("count_apples", ["red"])],
        [function("count_apples", {"colour": "\ud800"})],
    ],
    ids=[
        "calls not a list",
        "a call not an object",
        "no function object",
        "a name that is a number",
        "no name",
        "arguments as a string",
        "arguments as a list",
        "arguments with a lone surrogate",
    ],
)
def test_calls_that_cannot_be_read_are_a_malformed_reply(tool_calls: object) -> None:
    """8 种读不懂的工具调用都报 `MALFORMED_REPLY`。
    例如调用清单是字符串，`function` 不是对象，名字是数字或没有。
    参数是字符串或列表，或参数里含不能编码的字符。"""
    message = {"role": "assistant", "content": "", "tool_calls": tool_calls}
    server = FakeServer([json_response(200, chat_reply(message=message))])

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_tools(ASKED, [TOOL])

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


def test_a_reply_with_neither_text_nor_a_call_is_a_malformed_reply() -> None:
    """回答文字只有空白、也没有调用时，报 `MALFORMED_REPLY`。"""
    server = FakeServer([json_response(200, chat_reply("  "))])

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_tools(ASKED, [TOOL])

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


def test_a_value_that_is_not_json_in_the_arguments_is_a_malformed_reply() -> None:
    """调用的参数里有 `NaN`（不是合法 JSON）时，报 `MALFORMED_REPLY`。"""
    body = (
        b'{"model": "m", "message": {"role": "assistant", "content": "", "tool_calls": '
        b'[{"function": {"name": "count_apples", "arguments": {"colour": NaN}}}]}, "done": true}'
    )
    server = FakeServer([httpx.Response(200, content=body)])

    with pytest.raises(ModelError) as caught:
        plug(server).chat_with_tools(ASKED, [TOOL])

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


# --- 云端插头和重试 -----------------------------------------


def test_the_cloud_plug_hands_the_model_tools_and_reads_its_calls() -> None:
    """云端插头收到带 1 个调用的回答，参数写成 JSON 字符串时，读成参数字典。
    发出的请求里 `tools` 的名字清单恰好是 `count_apples`。"""
    called = completion(
        "",
        finish="tool_calls",
    )
    called["choices"][0]["message"]["tool_calls"] = [  # type: ignore[index]
        {
            "id": "call_from_the_service",
            "type": "function",
            "function": {"name": "count_apples", "arguments": '{"colour": "red"}'},
        }
    ]
    server = FakeServer([json_response(200, called)])
    cloud = dataclasses.replace(CLOUD_SETTINGS, plug=Plug.CLOUD)

    reply = CloudModel(cloud, transport=server.transport).chat_with_tools(ASKED, [TOOL])

    assert reply.calls == (ToolCall(name="count_apples", arguments={"colour": "red"}),)
    (sent,) = server.requests
    assert [tool["function"]["name"] for tool in json.loads(sent.content)["tools"]] == [
        "count_apples"
    ]


def test_a_call_with_tools_is_tried_again_by_the_same_rules_as_any_other() -> None:
    """带工具的调用先遇到超时、再遇到 503，第 3 次成功。
    加重试外壳（最多重试 2 次、第一次等 1 秒）后，等了 1 秒、2 秒，每次都带着同一份工具。"""
    called = ToolReply(
        text="", calls=(ToolCall(name="count_apples", arguments={}),), record=scripted_record()
    )
    inner = ScriptedModel(
        [
            ModelError(ModelErrorKind.TIMED_OUT, "slow"),
            ModelError(ModelErrorKind.SERVER_ERROR, "busy", status=503),
            called,
        ]
    )
    waits: list[float] = []
    model = RetryingModel(inner, retries=2, first_wait_seconds=1.0, sleep=waits.append)

    reply = model.chat_with_tools(ASKED, [TOOL])

    assert reply is called
    assert waits == [1.0, 2.0]
    assert [call.tools for call in inner.calls] == [(TOOL,)] * 3


def test_a_malformed_reply_to_a_call_with_tools_is_not_tried_again() -> None:
    """带工具的调用遇到 `MALFORMED_REPLY` 时不重试，只调用 1 次，错误照样抛出。"""
    inner = ScriptedModel([ModelError(ModelErrorKind.MALFORMED_REPLY, "garbled")])
    model = RetryingModel(inner, retries=2, first_wait_seconds=1.0, sleep=lambda _: None)

    with pytest.raises(ModelError):
        model.chat_with_tools(ASKED, [TOOL])

    assert len(inner.calls) == 1
