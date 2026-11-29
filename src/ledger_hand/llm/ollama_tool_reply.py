"""这个文件管一件事：读 Ollama 聊天接口在模型拿到工具时回来的东西。

read_tool_answer 读一次带工具的回答，返回模型的文字和它要的工具（ToolReply），或抛 ModelError。
整个回答的失败，分类办法和普通聊天一样（ollama_reply.read_message）。

模型要的工具在 message.tool_calls 里，是一个列表。
每项的 function 有工具的 name，和用 JSON 对象写的 arguments。
对照 Ollama 0.34.3 看过的样子：
{"id": "call_...", "function": {"index": 0, "name": ..., "arguments": {}}}。
id 和 index 不留：Ollama 按工具名把结果对到调用，调用按顺序读。

这个文件不查工具在不在清单里、参数合不合它的格式，那是调用方的事。
"""

from __future__ import annotations

import json

from ledger_hand.llm.exchange import Answer, Endpoint, malformed
from ledger_hand.llm.ollama_reply import call_record, read_message
from ledger_hand.llm.reply_json import is_valid_unicode
from ledger_hand.ports import ToolCall, ToolReply


def read_tool_answer(
    answer: Answer, endpoint: Endpoint, *, requested_model: str, elapsed_seconds: float
) -> ToolReply:
    """这个函数读一次带工具的回答，返回文字和工具调用，读不出就抛 ModelError。

    模型要工具时常常不写文字，所以有工具调用时，文字可以是空白。
    没有工具调用时，文字要和普通回复一样合格：非空白、合法。
    调用的内容不可信。
    工具调用不是列表、某一项不是对象、名字不是文字、参数不是 JSON 对象，都抛 MALFORMED_REPLY。
    NaN 和 Infinity 到不了这里：正文会先被当成不是 JSON 拒绝。
    有残缺半个字符的文字（JSON 能带、UTF-8 不能）在这里拒绝。
    """
    data, message = read_message(answer, endpoint, requested_model=requested_model)
    calls = _calls(message.get("tool_calls"), answer, endpoint)
    text = message.get("content", "")
    if not isinstance(text, str):
        raise malformed("has text that is not text in its message", answer, endpoint)
    if not calls and not text.strip():
        raise malformed("has an empty reply and no tool call", answer, endpoint)
    if not is_valid_unicode(text):
        raise malformed("has a reply that is not valid Unicode text", answer, endpoint)
    if data.get("done") is not True:
        raise malformed("is not marked as complete", answer, endpoint)
    return ToolReply(
        text=text, calls=calls, record=call_record(data, requested_model, elapsed_seconds)
    )


def _calls(value: object, answer: Answer, endpoint: Endpoint) -> tuple[ToolCall, ...]:
    """这个函数读一条消息里的工具调用，没有就返回空。"""
    if value is None:
        return ()
    if not isinstance(value, list):
        raise malformed("has tool calls that are not a list", answer, endpoint)
    calls: list[ToolCall] = []
    for item in value:
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict):
            raise malformed("has a tool call with no function", answer, endpoint)
        name = function.get("name")
        if not isinstance(name, str) or not is_valid_unicode(name):
            raise malformed("has a tool call whose name is not text", answer, endpoint)
        arguments = function.get("arguments", {})
        if not isinstance(arguments, dict):
            raise malformed("has a tool call whose arguments are not an object", answer, endpoint)
        if not is_valid_unicode(json.dumps(arguments, ensure_ascii=False)):
            raise malformed("has a tool call whose arguments are not valid text", answer, endpoint)
        calls.append(ToolCall(name=name, arguments=arguments))
    return tuple(calls)
