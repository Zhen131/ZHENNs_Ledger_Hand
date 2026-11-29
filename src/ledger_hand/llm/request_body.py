"""这个文件管两件事：发请求之前先检查这次调用，以及把请求正文写成字节。

两种插头都用它。
check_call 在发出去之前，拒绝形状不对的调用。
消息不是非空的 Message 列表、回复格式不是映射、参数不是 ModelParameters，都算不对。
这些是调用方写错了，抛 TypeError 或 ValueError。它们不算模型失败，也不会被改成模型失败。
check_pictures 管带图片的调用。图片要是非空的 Picture 列表，最后一条消息要是用户说的。
check_tools 管带工具的调用。对话要是非空列表，工具要是非空的 ToolSpec 列表，名字不能重复。
encode 把正文写成 UTF-8 的 JSON 字节，消息文字保持原样。

这个文件不真正发请求，那是 exchange.py 的事。
没有特别的决定。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelParameters,
    Picture,
    Role,
    ToolCallTurn,
    ToolResult,
    ToolSpec,
)


def check_call(
    messages: Sequence[Message], reply_schema: JsonSchema | None, parameters: ModelParameters
) -> None:
    """这个函数拒绝形状不对的调用，形状对就什么也不返回。

    什么时候出错：messages 不是 Message 的列表、reply_schema 不是映射、
    parameters 不是 ModelParameters，抛 TypeError。messages 是空的，抛 ValueError。
    """
    if isinstance(messages, str | bytes) or not isinstance(messages, Sequence):
        raise TypeError("messages must be a sequence of Message")
    if not messages:
        raise ValueError("a call needs at least one message")
    for message in messages:
        if not isinstance(message, Message):
            raise TypeError(f"messages must be Message, not {type(message).__name__}")
    if reply_schema is not None and not isinstance(reply_schema, Mapping):
        raise TypeError(f"a reply schema is a mapping, not {type(reply_schema).__name__}")
    if not isinstance(parameters, ModelParameters):
        raise TypeError(f"parameters must be ModelParameters, not {type(parameters).__name__}")


def check_pictures(messages: Sequence[Message], pictures: Sequence[Picture]) -> None:
    """这个函数拒绝形状不对的图片，或者最后一条不是用户说的消息。

    它要读最后一条消息，所以要先对 messages 跑过 check_call。
    什么时候出错：图片不是 Picture 列表抛 TypeError，是空的或最后一条不是用户说的抛 ValueError。
    """
    if isinstance(pictures, str | bytes) or not isinstance(pictures, Sequence):
        raise TypeError("pictures must be a sequence of Picture")
    if not pictures:
        raise ValueError("a call with pictures needs at least one picture")
    for picture in pictures:
        if not isinstance(picture, Picture):
            raise TypeError(f"pictures must be Picture, not {type(picture).__name__}")
    if messages[-1].role is not Role.USER:
        raise ValueError(
            f"the pictures go with the last message, which must be the user's, "
            f"not the {messages[-1].role.value}'s"
        )


def check_tools(
    items: Sequence[ChatItem], tools: Sequence[ToolSpec], parameters: ModelParameters
) -> None:
    """这个函数拒绝形状不对的带工具调用，形状对就什么也不返回。

    什么时候出错：对话里混进不认识的东西抛 TypeError。
    对话是空的、工具不是非空列表、两个工具重名，抛 ValueError。
    """
    if isinstance(items, str | bytes) or not isinstance(items, Sequence):
        raise TypeError("the conversation must be a sequence of messages, calls and results")
    if not items:
        raise ValueError("a call needs at least one message")
    for item in items:
        if not isinstance(item, Message | ToolCallTurn | ToolResult):
            raise TypeError(f"a conversation holds no {type(item).__name__}")
    if isinstance(tools, str | bytes) or not isinstance(tools, Sequence) or not tools:
        raise ValueError("a call with tools needs a sequence of at least one ToolSpec")
    if not all(isinstance(tool, ToolSpec) for tool in tools):
        raise TypeError("the tools must be ToolSpec values")
    if len({tool.name for tool in tools}) != len(tools):
        raise ValueError("two tools share a name")
    if not isinstance(parameters, ModelParameters):
        raise TypeError(f"parameters must be ModelParameters, not {type(parameters).__name__}")


def encode(body: Mapping[str, object]) -> bytes:
    """这个函数把请求正文写成 UTF-8 的 JSON 字节，写不成 JSON 就抛 ValueError。"""
    try:
        text = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return text.encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError(f"the request cannot be written as JSON: {error}") from None
