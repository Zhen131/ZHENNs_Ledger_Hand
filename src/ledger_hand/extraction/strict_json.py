"""这个文件管一件事：把模型的回答严格地当 JSON 读，每张表都用同一种读法。

Python 自带的读法会放过两样东西：同一个键在一个对象里写两遍，
还有 NaN 和 Infinity。这里两样都不收，因为分不出模型到底想要哪个值。
文件里还有一个小函数，查一个值是不是合法文字。

这个文件不管 JSON 读出来之后长什么样，那是 reply_parser.py 等文件的事。
没有特别的决定。
"""

from __future__ import annotations

import json
from collections.abc import Callable


class RepeatedKeyError(ValueError):
    """这个类表示回答里有一个对象把同一个键写了两遍。"""


def strict_json(
    text: str,
    *,
    parse_int: Callable[[str], object] | None = None,
    parse_float: Callable[[str], object] | None = None,
) -> object:
    """这个函数把 text 严格地当 JSON 读出来。

    parse_int 和 parse_float 原样交给 json.loads，用来换掉数字的读法。

    什么时候出错：键写了两遍抛 RepeatedKeyError；
    出现 NaN 或 Infinity，或者不是 JSON，抛 ValueError。
    """
    return json.loads(
        text,
        object_pairs_hook=_without_repeated_keys,
        parse_constant=_refuse_constant,
        parse_int=parse_int,
        parse_float=parse_float,
    )


def is_text(value: object) -> bool:
    """这个函数查 value 是不是合法文字：是字符串，而且没有落单的半个字符。"""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _without_repeated_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise RepeatedKeyError
    return found


def _refuse_constant(name: str) -> object:
    # NaN 和 Infinity 不是 JSON，可是 Python 默认的读法会收下。
    raise ValueError(f"{name} is not JSON")
