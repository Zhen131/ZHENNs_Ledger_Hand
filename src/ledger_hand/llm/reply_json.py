"""这个文件把模型服务器回的内容读成 JSON，并读每种聊天回复都有的几个字段。

read_json_object 把回话的正文读成 JSON 对象，读不成就抛 MALFORMED_REPLY 并说明原因。
json_object_or_none 读成功给对象，读不成给 None，用在已经失败的回话上，免得再失败一次。
两个都拒绝 NaN 和 Infinity，因为它们不是 JSON，虽然 Python 默认收。

count、model_name、is_valid_unicode 对两种插头用同一套读法。
词数（token 数）要是 0 或更大的整数。模型名要是能打印的文字，最多 MAX_MODEL_NAME 个字符。
文字里有残缺的半个字符（JSON 能带、UTF-8 不能）就算不合法。

这个文件不管发请求，那是 exchange.py 的事。
没有特别的决定。
"""

from __future__ import annotations

import json

from ledger_hand.llm.exchange import Answer, Endpoint, malformed

MAX_MODEL_NAME = 256


def read_json_object(answer: Answer, endpoint: Endpoint) -> dict[str, object]:
    """这个函数把回话正文读成 JSON 对象。

    什么时候出错：正文读不出、不是 UTF-8 文字、不是 JSON、或不是对象，
    都抛 MALFORMED_REPLY，并说明是哪一种。
    """
    if answer.body_problem is not None:
        raise malformed(answer.body_problem, answer, endpoint)
    try:
        text = answer.body.decode("utf-8")
    except UnicodeDecodeError:
        raise malformed("is not UTF-8 text", answer, endpoint) from None
    try:
        data = json.loads(text, parse_constant=_refuse_constant)
    except (ValueError, RecursionError):
        raise malformed("is not JSON", answer, endpoint) from None
    if not isinstance(data, dict):
        raise malformed("is not a JSON object", answer, endpoint)
    return data


def json_object_or_none(answer: Answer) -> dict[str, object] | None:
    """这个函数把回话正文读成 JSON 对象，读不成就返回 None，不抛错。"""
    if answer.body_problem is not None:
        return None
    try:
        data = json.loads(answer.body.decode("utf-8"), parse_constant=_refuse_constant)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def count(value: object) -> int | None:
    """这个函数取服务器给的词数（token 数），不是 0 或更大的整数就返回 None。

    举例：value 是 87，答 87。
    举例：value 是 -1、True 或 "87"，都答 None。
    """
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def model_name(value: object, requested_model: str) -> str:
    """这个函数取服务器报的模型名，名字不合格就改用我们请求的那个名字。

    合格是指：能打印、不是空的、不超过 MAX_MODEL_NAME 个字符。
    """
    if isinstance(value, str) and value.isprintable() and 0 < len(value) <= MAX_MODEL_NAME:
        return value
    return requested_model


def is_valid_unicode(text: str) -> bool:
    """这个函数判断文字能不能存成 UTF-8，有残缺的半个字符就返回 False。"""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _refuse_constant(name: str) -> object:
    # NaN 和 Infinity 不是 JSON，但 Python 的读法默认收，所以这里拒绝。
    raise ValueError(f"{name} is not JSON")
