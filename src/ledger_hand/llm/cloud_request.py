"""这个文件管一件事：写出发给 OpenAI 式聊天接口的一个请求正文。

大多数云端服务都有同一个聊天接口：POST <地址>/chat/completions。
设置里的地址以服务的版本结尾，比如 https://api.example.com/v1。
chat_body 把一次普通调用写成字段：模型、消息、采样参数。
tool_body 写带工具的调用，工具、上一轮的工具调用、工具结果都按 OpenAI 的写法。
call_id 给每个工具调用起 id，因为程序自己不记 id。

这个文件不发请求（exchange.py 管），形状对不对由 request_body.py 的检查管。
一个决定：timeout_seconds 不发，它是这边等多久。
context_tokens 也不发：这个接口没有这个字段，由服务定。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from ledger_hand.llm.request_body import check_call, check_tools
from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelParameters,
    ToolCallTurn,
    ToolResult,
    ToolSpec,
)
from ledger_hand.settings import ReplyFormat

CHAT_PATH = "/chat/completions"

# 要发的采样参数，和它放进的字段名。
PARAMETER_FIELDS = {
    "temperature": "temperature",
    "top_p": "top_p",
    "max_reply_tokens": "max_tokens",
}

# 回复格式发出去时用的名字，服务只是原样回显。
SCHEMA_NAME = "reply"


def chat_body(
    model: str,
    messages: Sequence[Message],
    reply_schema: JsonSchema | None,
    parameters: ModelParameters,
    *,
    reply_format: ReplyFormat = ReplyFormat.JSON_SCHEMA,
    fields: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """这个函数把一次调用写成请求正文，里面都是普通的 JSON 值。

    举例：parameters.max_reply_tokens 是 2048，正文里 max_tokens 就是 2048。

    回复格式怎么要，看 reply_format。
    JSON_SCHEMA：回复格式放进 response_format，要服务严格照着它来，名字用 SCHEMA_NAME。
    这是对着自己设地址的服务的做法。
    JSON_OBJECT：只发 {"type": "json_object"}，只要求回一个 JSON 对象，不要求照表格。
    DeepSeek 只收这个，所以程序仍像平时一样，自己拿回复去对表格。
    NOT_SENT：什么也不发。
    有固定设置的服务要加的字段（DeepSeek：关思考）放在最后，每次调用都一样。

    什么时候出错：调用形状不对，抛 TypeError 或 ValueError（request_body.check_call）。
    """
    check_call(messages, reply_schema, parameters)
    body: dict[str, object] = {
        "model": model,
        "messages": [
            {"role": message.role.value, "content": message.content} for message in messages
        ],
    }
    for name, field in PARAMETER_FIELDS.items():
        body[field] = getattr(parameters, name)
    if reply_schema is not None and reply_format is ReplyFormat.JSON_SCHEMA:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": SCHEMA_NAME, "schema": reply_schema, "strict": True},
        }
    if reply_schema is not None and reply_format is ReplyFormat.JSON_OBJECT:
        body["response_format"] = {"type": "json_object"}
    body.update(_plain_fields(fields))
    return body


def tool_body(
    model: str,
    items: Sequence[ChatItem],
    tools: Sequence[ToolSpec],
    parameters: ModelParameters,
    *,
    fields: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """这个函数把一次给模型工具的调用写成请求正文，里面都是普通的 JSON 值。

    工具写成 tools 里的 {"type": "function", "function": {...}}。
    模型上一轮的工具调用写成助手消息的 tool_calls。
    每个调用带 id、类型、函数的名字和参数，参数是 JSON 文字。
    每个结果写成角色为 tool 的消息，带它那次调用的 tool_call_id。
    没有结果的调用不发，因为接口会拒绝后面没有结果的调用。
    只剩空壳的一轮、对不上任何调用的结果，也都不发，不在原处补什么。
    本机插头把这些原样发出去，这是已知的差别。

    什么时候出错：调用形状不对，抛 TypeError 或 ValueError（request_body.check_tools）。
    """
    check_tools(items, tools, parameters)
    body: dict[str, object] = {
        "model": model,
        "messages": _messages(items),
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": dict(tool.parameters),
                },
            }
            for tool in tools
        ],
    }
    for name, field in PARAMETER_FIELDS.items():
        body[field] = getattr(parameters, name)
    body.update(_plain_fields(fields))
    return body


def call_id(turn: int, call: int) -> str:
    """这个函数给一次工具调用起 id：这边自己编，因为程序不记服务给的 id。

    举例：turn 是 3、call 是 1，答 "call_3_1"，也就是第 4 轮的第 2 个调用。
    两个数都从 0 数起。不管对话后来怎么长，同一个调用的 id 不变。
    """
    return f"call_{turn}_{call}"


class _Matched:
    """这个类记下哪些调用有了结果（按轮和调用号），以及每个结果回答的是哪个 id。"""

    def __init__(self) -> None:
        self.calls: set[tuple[int, int]] = set()
        self.results: dict[int, str] = {}


def _match(items: Sequence[ChatItem]) -> _Matched:
    """这个函数把每个结果对到它前面最近一轮里、名字相同又还没配过的第一个调用。

    程序总是在一轮调用之后，按顺序把结果交回来，所以这样对。
    """
    matched = _Matched()
    turn_number = -1
    turn: ToolCallTurn | None = None
    for place, item in enumerate(items):
        if isinstance(item, ToolCallTurn):
            turn_number += 1
            turn = item
        elif isinstance(item, ToolResult) and turn is not None:
            for number, call in enumerate(turn.calls):
                if call.name == item.name and (turn_number, number) not in matched.calls:
                    matched.calls.add((turn_number, number))
                    matched.results[place] = call_id(turn_number, number)
                    break
    return matched


def _messages(items: Sequence[ChatItem]) -> list[dict[str, object]]:
    """这个函数把对话写成消息列表，每个结果带上它那次调用的 id。"""
    answered = _match(items)
    messages: list[dict[str, object]] = []
    turn_number = -1
    for place, item in enumerate(items):
        if isinstance(item, Message):
            messages.append({"role": item.role.value, "content": item.content})
        elif isinstance(item, ToolCallTurn):
            turn_number += 1
            message = _turn_message(item, turn_number, answered)
            if message is not None:
                messages.append(message)
        elif place in answered.results:
            messages.append(
                {"role": "tool", "tool_call_id": answered.results[place], "content": item.content}
            )
    return messages


def _turn_message(
    turn: ToolCallTurn, turn_number: int, answered: _Matched
) -> dict[str, object] | None:
    """这个函数写一轮工具调用的助手消息，只带有结果的那些调用。

    调用和文字都没有，就返回 None，这一轮不发。
    """
    calls = [
        {
            "id": call_id(turn_number, number),
            "type": "function",
            "function": {"name": call.name, "arguments": _arguments(call.arguments)},
        }
        for number, call in enumerate(turn.calls)
        if (turn_number, number) in answered.calls
    ]
    if not calls and not turn.text:
        return None
    message: dict[str, object] = {"role": "assistant", "content": turn.text}
    if calls:
        message["tool_calls"] = calls
    return message


def _arguments(arguments: Mapping[str, object]) -> str:
    """这个函数把参数写成 JSON 文字：键保持原来的顺序，中文不转义，没有参数写成 {}。"""
    return json.dumps(dict(arguments), ensure_ascii=False)


def _plain_fields(fields: Mapping[str, object] | None) -> dict[str, object]:
    """这个函数把字段里的映射都换成普通 dict，这样才能写成 JSON。"""
    return {str(key): _plain(value) for key, value in (fields or {}).items()}


def _plain(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    return value
