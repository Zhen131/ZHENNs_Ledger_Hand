"""这个文件管一件事：读 Ollama 聊天接口回来的东西，是一条回复，或者是哪一种失败。

read_chat_answer 读一次聊天的回答，返回回复，或抛 ModelError。
只有格式认得的回答才算数。认不得的，归到最合适的那种失败，并带上原始状态码和正文开头。
read_message 和 call_record 是读回答的两个零件，带工具的回答（ollama_tool_reply.py）也用。

回答的内容是不是合法 JSON、合不合表格，这里不查：模型的回复不可信，由调用方查。
读正文成 JSON，和每种聊天回复都有的几个字段，在 reply_json.py。

一个决定：思考多出来的词数，照服务器说的记，不标成「被截断」。
实测依据在 call_record 的说明里。
"""

from __future__ import annotations

from ledger_hand.llm.error_text import snippet
from ledger_hand.llm.exchange import Answer, Endpoint, failure_for_status, malformed
from ledger_hand.llm.reply_json import (
    count,
    is_valid_unicode,
    json_object_or_none,
    model_name,
    read_json_object,
)
from ledger_hand.ports import FinishReason, ModelError, ModelErrorKind, ModelReply, ReplyRecord

_FINISH_REASONS = {"stop": FinishReason.STOPPED, "length": FinishReason.LENGTH_LIMIT}


def read_chat_answer(
    answer: Answer, endpoint: Endpoint, *, requested_model: str, elapsed_seconds: float
) -> ModelReply:
    """这个函数读一次聊天的回答，返回回复，读不出就抛 ModelError 说明原因。

    回复要求：状态码 200，是 JSON 对象，message.content 是非空白的合法文字，done 是 true。

    什么时候出错：状态码 200 但别的形状，抛 MALFORMED_REPLY。
    状态码 404 且错误里同时有 not found 和模型，抛 MODEL_NOT_FOUND。
    其他状态码按 exchange.failure_for_status 分类。

    会想的模型把思考单独写在 message.thinking 里。
    文字是空白、只有思考的回复，仍算空回复，信息里说明模型只写了思考。
    回答说 length 时，还说明已经到了回复长度上限。
    「has an empty reply」这几个字在每条这样的信息里都原样保留：以前几轮的结果是按它数的。
    """
    data, message = read_message(answer, endpoint, requested_model=requested_model)
    text = message.get("content")
    if not isinstance(text, str):
        raise malformed("has no text in its message", answer, endpoint)
    if not text.strip():
        raise malformed(_why_empty(message, data), answer, endpoint)
    if not is_valid_unicode(text):
        raise malformed("has a reply that is not valid Unicode text", answer, endpoint)
    if data.get("done") is not True:
        raise malformed("is not marked as complete", answer, endpoint)
    return ModelReply(text=text, record=call_record(data, requested_model, elapsed_seconds))


def read_message(
    answer: Answer, endpoint: Endpoint, *, requested_model: str
) -> tuple[dict[str, object], dict[object, object]]:
    """这个函数把回答读成 JSON 对象和它的 message，读不出就抛 ModelError 说明原因。

    这里不看文字，因为带工具的回复可以没有文字。

    什么时候出错：状态码 404 且 error 文字里同时有 not found 和模型，抛 MODEL_NOT_FOUND。
    只写「Not Found」的 404 是这个地址上别的东西回的，按其他状态码分类。
    没有 message，抛 MALFORMED_REPLY。
    """
    if answer.status == 404 and _says_not_found(answer):
        raise ModelError(
            ModelErrorKind.MODEL_NOT_FOUND,
            f"the model server at {endpoint.base_url} does not have the model {requested_model!r}",
            status=404,
            snippet=snippet(answer.body, endpoint.api_key),
        )
    if answer.status != 200:
        raise failure_for_status(answer, endpoint)
    data = read_json_object(answer, endpoint)
    message = data.get("message")
    if not isinstance(message, dict):
        raise malformed("has no message", answer, endpoint)
    return data, message


def call_record(
    data: dict[str, object], requested_model: str, elapsed_seconds: float
) -> ReplyRecord:
    """这个函数从回答里取出这次调用的记录：模型名、两个词数、停下的原因。

    取的是 prompt_eval_count、eval_count、done_reason（stop 或 length）。
    这几样没报或格式不对，就写「没报」（请求的模型名、None、NOT_REPORTED），不让调用失败。
    文字才是要紧的。

    Ollama 把思考的词也数进它写的词数，所以 reply_tokens 是思考加回复。
    用 Ollama 0.34.3 和 qwen3-vl:8b 实测：
    不带回复格式时，回复长度上限（num_predict）管思考加回复，到了就说 length，文字被截短或为空。
    带回复格式（format）时，思考结束后回复可以超过上限，回答仍说 stop。
    举例：上限 290 个词，实际写了 297 个词就自己停了，文字完整。
    reply_tokens 超过上限、又标 STOPPED 的记录，就是这种调用。
    它照服务器说的留着，不标成被截断。
    文字是完整的，标成被截断会把完整的回复退回去。
    """
    return ReplyRecord(
        model=model_name(data.get("model"), requested_model),
        elapsed_seconds=elapsed_seconds,
        prompt_tokens=count(data.get("prompt_eval_count")),
        reply_tokens=count(data.get("eval_count")),
        finish=_finish(data.get("done_reason")),
    )


def _why_empty(message: dict[object, object], data: dict[str, object]) -> str:
    """这个函数说明空白回复为什么是空的：是真空白，还是模型只写了思考。"""
    said = "has an empty reply"
    thinking = message.get("thinking")
    if not isinstance(thinking, str) or not thinking.strip():
        return said
    if data.get("done_reason") == "length":
        return f"{said}; the model wrote only its thinking, and reached the longest reply"
    return f"{said}; the model wrote only its thinking"


def _says_not_found(answer: Answer) -> bool:
    data = json_object_or_none(answer)
    error = None if data is None else data.get("error")
    if not isinstance(error, str):
        return False
    said = error.lower()
    return "not found" in said and "model" in said


def _finish(value: object) -> FinishReason:
    if isinstance(value, str):
        return _FINISH_REASONS.get(value, FinishReason.NOT_REPORTED)
    return FinishReason.NOT_REPORTED
