"""这个文件管一件事：写出发给 Ollama 聊天接口（POST /api/chat）的一个请求正文。

chat_body 把一次调用写成字段。
字段有模型、消息、format 里的回复格式、options 里的采样参数。
还有 stream 设成 false，让整个回复一次回来。
timeout_seconds 不在其中：它是这边等多久，从不发出去。
picture_body 写带图片的调用，tool_body 写带工具的调用。
要不要让模型先想，不是调用的参数，是插头的设置（settings.Thinking）。

这个文件不发请求（exchange.py 管），形状对不对由 request_body.py 的检查管。
encode 也可以从这里引入，它的原身在 request_body.py。
"""

from __future__ import annotations

import base64
from collections.abc import Sequence

from ledger_hand.llm.request_body import check_call, check_pictures, check_tools
from ledger_hand.llm.request_body import encode as encode
from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelParameters,
    Picture,
    ToolCallTurn,
    ToolSpec,
)
from ledger_hand.settings import Thinking

CHAT_PATH = "/api/chat"

# 每个采样参数，和它在 Ollama 的 options 里对应的字段名。
OPTION_FIELDS = {
    "temperature": "temperature",
    "top_p": "top_p",
    "max_reply_tokens": "num_predict",
    "context_tokens": "num_ctx",
}

# 思考设置要发的几种，各自发成什么值。
THINK_VALUES = {Thinking.ON: True, Thinking.OFF: False}


def chat_body(
    model: str,
    messages: Sequence[Message],
    reply_schema: JsonSchema | None,
    parameters: ModelParameters,
    *,
    thinking: Thinking = Thinking.MODEL,
) -> dict[str, object]:
    """这个函数把一次调用写成请求正文，里面都是普通的 JSON 值。

    举例：parameters.max_reply_tokens 是 2048，正文 options 里的 num_predict 就是 2048。

    要不要让模型先想，写进 Ollama 自己的顶层 think 字段，值是 true 或 false（THINK_VALUES）。
    设置是「由模型定」时，不写这个字段。不会想的模型收到 true，会以状态码 400 拒绝。

    什么时候出错：调用形状不对，抛 TypeError 或 ValueError（request_body.check_call）。
    thinking 不是 Thinking，抛 TypeError。
    """
    check_call(messages, reply_schema, parameters)
    if not isinstance(thinking, Thinking):
        raise TypeError(f"thinking must be a Thinking, not {type(thinking).__name__}")
    body: dict[str, object] = {
        "model": model,
        "messages": [
            {"role": message.role.value, "content": message.content} for message in messages
        ],
        "stream": False,
        "options": {field: getattr(parameters, name) for name, field in OPTION_FIELDS.items()},
    }
    if thinking in THINK_VALUES:
        body["think"] = THINK_VALUES[thinking]
    if reply_schema is not None:
        body["format"] = reply_schema
    return body


def picture_body(
    model: str,
    messages: Sequence[Message],
    pictures: Sequence[Picture],
    parameters: ModelParameters,
    *,
    thinking: Thinking = Thinking.MODEL,
) -> dict[str, object]:
    """这个函数把带图片的调用写成请求正文，里面都是普通的 JSON 值。

    做法：正文同 chat_body，但不带回复格式，图片放在最后一条消息的 images 字段里。
    每张图是它字节的标准 base64（不是网址安全的那种，也不带 data: 前缀）。
    图片的类型不发，Ollama 自己从字节认出来。

    什么时候出错：图片形状不对，或最后一条消息不是用户说的，抛 TypeError 或 ValueError。
    """
    body = chat_body(model, messages, None, parameters, thinking=thinking)
    check_pictures(messages, pictures)
    *earlier, last = messages
    images = [base64.b64encode(picture.data).decode("ascii") for picture in pictures]
    body["messages"] = [
        *({"role": message.role.value, "content": message.content} for message in earlier),
        {"role": last.role.value, "content": last.content, "images": images},
    ]
    return body


def tool_body(
    model: str,
    items: Sequence[ChatItem],
    tools: Sequence[ToolSpec],
    parameters: ModelParameters,
    *,
    thinking: Thinking = Thinking.MODEL,
) -> dict[str, object]:
    """这个函数把一次给模型工具的调用写成请求正文，里面都是普通的 JSON 值。

    写法照 Ollama 自己的聊天接口（对照过 Ollama 0.34.3 和它的工具调用文档）：
    工具写成 tools 里的 {"type": "function", "function": {...}}。
    模型上一轮的工具调用写成助手消息的 tool_calls，每个是 {"function": {"name", "arguments"}}。
    每个结果写成角色为 tool 的消息，工具的名字放在 tool_name。
    不发回复格式，因为工具已经决定了回复长什么样。

    什么时候出错：调用形状不对，抛 TypeError 或 ValueError（request_body.check_tools）。
    """
    check_tools(items, tools, parameters)
    if not isinstance(thinking, Thinking):
        raise TypeError(f"thinking must be a Thinking, not {type(thinking).__name__}")
    body: dict[str, object] = {
        "model": model,
        "messages": [_item(item) for item in items],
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
        "stream": False,
        "options": {field: getattr(parameters, name) for name, field in OPTION_FIELDS.items()},
    }
    if thinking in THINK_VALUES:
        body["think"] = THINK_VALUES[thinking]
    return body


def _item(item: ChatItem) -> dict[str, object]:
    """这个函数把对话里的一项，写成 Ollama 聊天接口的一条消息。"""
    if isinstance(item, Message):
        return {"role": item.role.value, "content": item.content}
    if isinstance(item, ToolCallTurn):
        return {
            "role": "assistant",
            "content": item.text,
            "tool_calls": [
                {"function": {"name": call.name, "arguments": dict(call.arguments)}}
                for call in item.calls
            ],
        }
    return {"role": "tool", "tool_name": item.name, "content": item.content}
