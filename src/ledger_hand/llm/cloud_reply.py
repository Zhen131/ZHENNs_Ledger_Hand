"""这个文件管一件事：读 OpenAI 式聊天接口回来的东西，是一条回复，或者是哪一种失败。

read_completion 读一次聊天的回答，返回回复，或抛 ModelError。
只有格式认得的回答才算数。
认不得的，归到最合适的那种失败，并带上原始状态码和正文开头。
read_tool_completion 读带工具那次调用的回答，工具调用在 message.tool_calls 里。
两个函数各自的规矩，写在它们自己的说明里。

回答的内容是不是合法 JSON、合不合表格，这里不查：模型的回复不可信，由调用方查。
有的服务（DeepSeek）在排队时会先发空行，JSON 允许，所以读的时候跳过。
没有特别的决定。
"""

from __future__ import annotations

import json

from ledger_hand.llm.error_text import snippet
from ledger_hand.llm.exchange import Answer, Endpoint, failure_for_status, malformed
from ledger_hand.llm.reply_json import (
    count,
    is_valid_unicode,
    json_object_or_none,
    model_name,
    read_json_object,
)
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelReply,
    ReplyRecord,
    ToolCall,
    ToolReply,
)

_FINISH_REASONS = {
    "stop": FinishReason.STOPPED,
    "length": FinishReason.LENGTH_LIMIT,
    "tool_calls": FinishReason.STOPPED,
}
_MODEL_NOT_FOUND_CODE = "model_not_found"
_NOT_THERE = ("not found", "does not exist")


def read_completion(
    answer: Answer, endpoint: Endpoint, *, requested_model: str, elapsed_seconds: float
) -> ModelReply:
    """这个函数读一次聊天的回答，返回回复，读不出就抛 ModelError 说明原因。

    回复要求：状态码 200，是 JSON 对象，choices 是列表，第一个是对象，
    message.content 是非空白、合法的文字。
    回复的记录取模型名、两个词数、停下的原因、system_fingerprint。
    这几样没报或格式不对，就写「没报」（NOT_REPORTED 或 None），不让调用失败。

    什么时候出错：状态码 200 但别的形状，抛 MALFORMED_REPLY。
    错误说模型不存在，抛 MODEL_NOT_FOUND，判断办法见 _says_model_not_found。
    其他状态码按 exchange.failure_for_status 分类：429 是 RATE_LIMITED，
    500 到 599 是 SERVER_ERROR，密钥被拒、没钱了也是 SERVER_ERROR，带原始状态码。
    """
    data, choice, message = _read_message(answer, endpoint, requested_model)
    text = message.get("content")
    if not isinstance(text, str):
        raise malformed("has no text in its message", answer, endpoint)
    if not text.strip():
        raise malformed("has an empty reply", answer, endpoint)
    if not is_valid_unicode(text):
        raise malformed("has a reply that is not valid Unicode text", answer, endpoint)
    return ModelReply(text=text, record=_record(data, choice, requested_model, elapsed_seconds))


def read_tool_completion(
    answer: Answer, endpoint: Endpoint, *, requested_model: str, elapsed_seconds: float
) -> ToolReply:
    """这个函数读带工具那次调用的回答，返回文字和工具调用，读不出就抛 ModelError。

    工具调用在 message.tool_calls 里，是一个列表。
    每个调用的 function 有文字的 name，和用 JSON 文字写的参数。
    参数必须是对象；空文字或没有参数，都算没有参数。
    服务给的 id 不留，这边自己编（cloud_request.call_id）。
    有工具调用时，文字可以是空或 null；没有工具调用时，文字要和普通回复一样合格。
    别的情况抛 MALFORMED_REPLY。服务如果发了 reasoning_content，不留。
    """
    data, choice, message = _read_message(answer, endpoint, requested_model)
    calls = _calls(message.get("tool_calls"), answer, endpoint)
    text = message.get("content")
    if text is None and calls:
        text = ""
    if not isinstance(text, str):
        raise malformed("has no text in its message", answer, endpoint)
    if not calls and not text.strip():
        raise malformed("has an empty reply and no tool call", answer, endpoint)
    if not is_valid_unicode(text):
        raise malformed("has a reply that is not valid Unicode text", answer, endpoint)
    record = _record(data, choice, requested_model, elapsed_seconds)
    return ToolReply(text=text, calls=calls, record=record)


def _read_message(
    answer: Answer, endpoint: Endpoint, requested_model: str
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """这个函数取出回答正文、第一个 choice 和它的 message，取不出就抛对应的失败。"""
    if answer.status in (400, 404) and _says_model_not_found(answer, requested_model):
        raise ModelError(
            ModelErrorKind.MODEL_NOT_FOUND,
            f"the model server at {endpoint.base_url} does not have the model {requested_model!r}",
            status=answer.status,
            snippet=snippet(answer.body, endpoint.api_key),
        )
    if answer.status != 200:
        raise failure_for_status(answer, endpoint)
    data = read_json_object(answer, endpoint)
    choice = _first_choice(data, answer, endpoint)
    message = choice.get("message")
    if not isinstance(message, dict):
        raise malformed("has no message in its first choice", answer, endpoint)
    return data, choice, message


def _first_choice(data: dict[str, object], answer: Answer, endpoint: Endpoint) -> dict[str, object]:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise malformed("has no choices", answer, endpoint)
    choice = choices[0]
    if not isinstance(choice, dict):
        raise malformed("has a first choice that is not an object", answer, endpoint)
    return choice


def _record(
    data: dict[str, object],
    choice: dict[str, object],
    requested_model: str,
    elapsed_seconds: float,
) -> ReplyRecord:
    usage = data.get("usage")
    tokens = usage if isinstance(usage, dict) else {}
    fingerprint = model_name(data.get("system_fingerprint"), "")
    return ReplyRecord(
        model=model_name(data.get("model"), requested_model),
        elapsed_seconds=elapsed_seconds,
        prompt_tokens=count(tokens.get("prompt_tokens")),
        reply_tokens=count(tokens.get("completion_tokens")),
        finish=_finish(choice.get("finish_reason")),
        service_fingerprint=fingerprint or None,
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
        arguments = _arguments(function.get("arguments"), answer, endpoint)
        calls.append(ToolCall(name=name, arguments=arguments))
    return tuple(calls)


def _arguments(value: object, answer: Answer, endpoint: Endpoint) -> dict[str, object]:
    """这个函数读一个调用的参数：是对象的 JSON 文字，空文字或没有就是没有参数。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return {}
    if not isinstance(value, str) or not is_valid_unicode(value):
        raise malformed("has a tool call whose arguments are not text", answer, endpoint)
    try:
        read = json.loads(value)
    except (ValueError, RecursionError):
        raise malformed("has a tool call whose arguments are not JSON", answer, endpoint) from None
    if not isinstance(read, dict):
        raise malformed("has a tool call whose arguments are not an object", answer, endpoint)
    return read


def _says_model_not_found(answer: Answer, requested_model: str) -> bool:
    """这个函数判断一个 400 或 404 的回答，是不是在说我们请求的模型不存在。

    状态码 404：错误里 code 是 model_not_found，
    或 message 点名模型并说 not found 或 does not exist。
    状态码 400 或 404：错误信息点名我们请求的模型，并说 not found、does not exist，
    或同时有 supported 和 you passed。
    DeepSeek 对不认识的模型名就这样回：状态码 400，写着 supported API model names 和 you passed。
    这是 2026-11-27 实测的。
    """
    data = json_object_or_none(answer)
    error = None if data is None else data.get("error")
    if not isinstance(error, dict):
        return False
    said = error.get("message")
    lowered = said.lower() if isinstance(said, str) else ""
    if answer.status == 404 and (
        error.get("code") == _MODEL_NOT_FOUND_CODE
        or ("model" in lowered and any(words in lowered for words in _NOT_THERE))
    ):
        return True
    if not isinstance(said, str) or requested_model not in said:
        return False
    passed = "supported" in lowered and "you passed" in lowered
    return passed or any(words in lowered for words in _NOT_THERE)


def _finish(value: object) -> FinishReason:
    if isinstance(value, str):
        return _FINISH_REASONS.get(value, FinishReason.NOT_REPORTED)
    return FinishReason.NOT_REPORTED
