"""这个文件测云端插头把工具交给模型时怎么发、怎么读：走 OpenAI 的做法。

调用编号由手这边编，写成 `call_<第几轮>_<第几个>`，都从 0 数。每个结果带上它那次调用的编号。
没拿到结果的调用不发，也不在原处补东西。参数发成 JSON 文字，中文原样不转义。
回来的回答被读成程序自己的工具调用。
它存在是为了防止编号对错号、请求被云端拒收，或者读坏参数。值都是编的。
"""

from __future__ import annotations

import json

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.cloud_request import tool_body
from ledger_hand.ports import (
    ChatItem,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    Role,
    ToolCall,
    ToolCallTurn,
    ToolResult,
    ToolSpec,
)
from tests.llm.fake_deepseek import deepseek_settings, sent_body, tool_completion
from tests.llm.fake_server import FakeServer, json_response

TOOLS = [
    ToolSpec(name=name, description=f"Invented {name}.", parameters={"type": "object"})
    for name in ("list_trades", "get_positions", "list_assets")
]
PARAMETERS = ModelParameters(
    temperature=0.0, top_p=1.0, max_reply_tokens=64, context_tokens=64, timeout_seconds=5.0
)
ASKED = Message(Role.USER, "我上个月买了哪些 BTC？")


def messages_of(items: list[ChatItem]) -> list[dict[str, object]]:
    """把 `items` 写成发给云端的消息列表，不真发请求。"""
    body = tool_body("invented-model", items, TOOLS, PARAMETERS)
    messages = body["messages"]
    assert isinstance(messages, list)
    return messages


def call(name: str, **arguments: object) -> ToolCall:
    """造出一次工具调用，名字是 `name`，参数是 `arguments`。"""
    return ToolCall(name=name, arguments=arguments)


# --- 读出两次调用，再把结果按对应的编号送回去 --------------------------------------


def test_two_calls_come_back_and_their_results_go_back_under_this_sides_ids() -> None:
    """模型一次回两个工具调用，手把两个结果送回去。
    送回去的调用编号是 `call_0_0` 和 `call_0_1`，两个结果带同样的编号。
    参数是 JSON 文字，中文原样不转义；服务端自己给的调用编号一个也不发回去。"""
    server = FakeServer(
        [
            json_response(
                200,
                tool_completion(
                    ("list_trades", '{"period": "上个月", "asset": "BTC"}'), ("get_positions", "{}")
                ),
            ),
            json_response(200, tool_completion(content="你上个月买了两次 BTC。")),
        ]
    )
    model = CloudModel(deepseek_settings(), transport=server.transport)

    first = model.chat_with_tools([ASKED], TOOLS)
    items: list[ChatItem] = [
        ASKED,
        ToolCallTurn(text=first.text, calls=first.calls),
        ToolResult(name="list_trades", content='{"trades": []}'),
        ToolResult(name="get_positions", content='{"positions": []}'),
    ]
    second = model.chat_with_tools(items, TOOLS)

    assert first.calls == (
        call("list_trades", period="上个月", asset="BTC"),
        call("get_positions"),
    )
    assert second.text == "你上个月买了两次 BTC。"
    sent = sent_body(server.requests[1])["messages"]
    assert isinstance(sent, list)
    turn, one, other = sent[1:]
    assert [c["id"] for c in turn["tool_calls"]] == ["call_0_0", "call_0_1"]
    assert (one["tool_call_id"], other["tool_call_id"]) == ("call_0_0", "call_0_1")
    assert turn["tool_calls"][0]["function"]["arguments"] == '{"period": "上个月", "asset": "BTC"}'
    assert turn["tool_calls"][1]["function"]["arguments"] == "{}"
    assert "上个月".encode() in server.requests[1].content
    assert b"\\u" not in server.requests[1].content
    assert "call_from_the_service" not in server.requests[1].content.decode("utf-8")


def test_the_tools_are_sent_the_openai_way_with_thinking_off() -> None:
    """用 DeepSeek 的设置发工具时，每个工具写成 OpenAI 的 `function` 样子，
    请求里 `thinking` 是关掉的，也没有 `tool_choice` 和 `parallel_tool_calls`。"""
    server = FakeServer([json_response(200, tool_completion(content="ok"))])

    CloudModel(deepseek_settings(), transport=server.transport).chat_with_tools([ASKED], TOOLS)

    body = sent_body(server.requests[0])
    assert body["tools"][0] == {  # type: ignore[index]
        "type": "function",
        "function": {
            "name": "list_trades",
            "description": "Invented list_trades.",
            "parameters": {"type": "object"},
        },
    }
    assert body["thinking"] == {"type": "disabled"}
    assert "tool_choice" not in body and "parallel_tool_calls" not in body


# --- 没拿到结果的调用 ---------------------------------------------------------------


def test_a_turn_left_wholly_without_results_is_not_sent() -> None:
    """模型的一轮调用完全没拿到结果，也没带文字时，整轮不发。
    发出去的只剩前后两句用户的话。"""
    items: list[ChatItem] = [
        ASKED,
        ToolCallTurn(text="", calls=(call("list_trades", period="上个月"),)),
        Message(Role.USER, "再问一次"),
    ]

    assert messages_of(items) == [
        {"role": "user", "content": "我上个月买了哪些 BTC？"},
        {"role": "user", "content": "再问一次"},
    ]


def test_only_the_calls_with_results_are_sent_and_nothing_is_written_for_the_rest() -> None:
    """一轮三个调用只有 `list_trades` 拿到结果时，只发这一个调用和它的结果。
    另两个调用不发，也不补任何东西；后一轮 `get_positions` 的调用编号是 `call_1_0`。"""
    items: list[ChatItem] = [
        ASKED,
        ToolCallTurn(
            text="我查一下。",
            calls=(call("list_trades"), call("get_positions"), call("list_assets")),
        ),
        ToolResult(name="list_trades", content="[]"),
        Message(Role.USER, "再问一次"),
        ToolCallTurn(text="", calls=(call("get_positions"),)),
        ToolResult(name="get_positions", content="{}"),
    ]

    sent = messages_of(items)

    assert sent[1] == {
        "role": "assistant",
        "content": "我查一下。",
        "tool_calls": [
            {
                "id": "call_0_0",
                "type": "function",
                "function": {"name": "list_trades", "arguments": "{}"},
            }
        ],
    }
    assert sent[2] == {"role": "tool", "tool_call_id": "call_0_0", "content": "[]"}
    assert sent[4]["tool_calls"][0]["id"] == "call_1_0"  # type: ignore[index]
    assert sent[5] == {"role": "tool", "tool_call_id": "call_1_0", "content": "{}"}
    words = json.dumps(sent, ensure_ascii=False)
    assert "get_positions" not in json.dumps(sent[:4], ensure_ascii=False)
    assert len(sent) == 6
    assert words.count('"content"') == 6


def test_a_turn_without_results_keeps_its_words_and_the_ids_after_it_do_not_move() -> None:
    """一轮调用没拿到结果但带着文字「稍等。」时，只发这句话。
    后面一轮里第二个调用的编号仍是 `call_1_1`，不因为前一轮被丢掉而变。"""
    items: list[ChatItem] = [
        ASKED,
        ToolCallTurn(text="稍等。", calls=(call("list_trades"),)),
        ToolCallTurn(text="", calls=(call("list_assets"), call("get_positions"))),
        ToolResult(name="get_positions", content="{}"),
    ]

    sent = messages_of(items)

    assert sent[1] == {"role": "assistant", "content": "稍等。"}
    assert sent[2]["tool_calls"][0]["id"] == "call_1_1"  # type: ignore[index]
    assert sent[3]["tool_call_id"] == "call_1_1"


def test_a_result_that_answers_no_call_is_not_sent() -> None:
    """一个结果对不上任何调用时，不发，发出去的只有那句用户的话。"""
    items: list[ChatItem] = [ASKED, ToolResult(name="list_trades", content="[]")]

    assert messages_of(items) == [{"role": "user", "content": "我上个月买了哪些 BTC？"}]


def test_two_calls_of_one_name_are_matched_in_order() -> None:
    """同一个名字（`list_trades`）连调两次，两个结果按先后对上：
    第一个结果对 `call_0_0`，第二个对 `call_0_1`。"""
    items: list[ChatItem] = [
        ASKED,
        ToolCallTurn(
            text="",
            calls=(call("list_trades", asset="BTC"), call("list_trades", asset="ETH")),
        ),
        ToolResult(name="list_trades", content="btc"),
        ToolResult(name="list_trades", content="eth"),
    ]

    sent = messages_of(items)

    assert [m["tool_call_id"] for m in sent[2:]] == ["call_0_0", "call_0_1"]
    assert [m["content"] for m in sent[2:]] == ["btc", "eth"]


# --- 参数不是一个对象的情况 ---------------------------------------------------------


@pytest.mark.parametrize(
    ("arguments", "read"),
    [("", {}), ("   ", {}), ('{"asset": "比特币"}', {"asset": "比特币"})],
)
def test_arguments_read_as_an_object_or_as_none(arguments: str, read: dict[str, object]) -> None:
    """模型回的参数是空串或只有空格时，读成空参数 `{}`。
    是 `{"asset": "比特币"}` 这样的 JSON 对象时，原样读出。"""
    server = FakeServer([json_response(200, tool_completion(("list_trades", arguments)))])

    reply = CloudModel(deepseek_settings(), transport=server.transport).chat_with_tools(
        [ASKED], TOOLS
    )

    assert reply.calls == (ToolCall(name="list_trades", arguments=read),)


@pytest.mark.parametrize("arguments", ["not json", "[1, 2]", '"text"', "{"])
def test_arguments_that_are_not_an_object_are_a_malformed_reply(arguments: str) -> None:
    """模型回的参数不是 JSON 对象时，报 `MALFORMED_REPLY`。
    例如「not json」、列表 `[1, 2]`、一句带引号的文字，或没写完的 `{`。"""
    server = FakeServer([json_response(200, tool_completion(("list_trades", arguments)))])

    with pytest.raises(ModelError) as caught:
        CloudModel(deepseek_settings(), transport=server.transport).chat_with_tools([ASKED], TOOLS)

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


def test_no_call_and_no_words_is_a_malformed_reply() -> None:
    """模型既没有工具调用，文字又只有空格时，报 `MALFORMED_REPLY`。"""
    server = FakeServer([json_response(200, tool_completion(content="  "))])

    with pytest.raises(ModelError) as caught:
        CloudModel(deepseek_settings(), transport=server.transport).chat_with_tools([ASKED], TOOLS)

    assert caught.value.kind is ModelErrorKind.MALFORMED_REPLY


def test_a_null_text_beside_calls_is_no_text_and_reasoning_is_not_kept() -> None:
    """带着工具调用的回答，文字是 `null` 时，回复文字是空串，调用照常读出。
    思考内容没有混进回复文字；记录里有服务端给的标识和模型名 `deepseek-v4-pro`。"""
    body = tool_completion(("get_positions", "{}"), content=None)
    body["choices"][0]["message"]["reasoning_content"] = "invented thinking"  # type: ignore[index]
    body["system_fingerprint"] = "fp_invented_0001"
    server = FakeServer([httpx.Response(200, content=json.dumps(body).encode("utf-8"))])

    reply = CloudModel(deepseek_settings(), transport=server.transport).chat_with_tools(
        [ASKED], TOOLS
    )

    assert reply.text == ""
    assert reply.calls == (call("get_positions"),)
    assert reply.record.service_fingerprint == "fp_invented_0001"
    assert reply.record.model == "deepseek-v4-pro"
