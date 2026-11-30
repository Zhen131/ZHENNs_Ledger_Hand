"""这个文件测真模型那一档用的小检查 `problems_with`。不调模型，平时的快档就会跑。

它存在是防小检查自己出错：该报的问题没报出来，让坏回答混过去；
或者把合规的回答当成违规，让真模型那一档白白变红。
"""

from __future__ import annotations

import pytest

from tests.live.schema_check import problems_with
from tests.live.small_table import SMALL_TABLE


@pytest.mark.parametrize(
    "value",
    [{"fruit": "apple", "count": 3}, {"fruit": "", "count": 0}, {"fruit": "pear", "count": -2}],
)
def test_values_that_follow_the_small_table_pass(value: object) -> None:
    """三组符合小表的值（苹果 3、空文字加 0、梨 -2）各自返回空列表，没有问题。"""
    assert problems_with(value, SMALL_TABLE) == []


@pytest.mark.parametrize(
    ("value", "complaint"),
    [
        ({"fruit": "apple"}, "'count' is missing"),
        ({"count": 3}, "'fruit' is missing"),
        ({"fruit": "apple", "count": 3, "colour": "red"}, "not in the table"),
        ({"fruit": "apple", "count": "3"}, "expected integer"),
        ({"fruit": "apple", "count": 3.0}, "expected integer"),
        ({"fruit": "apple", "count": True}, "expected integer"),
        ({"fruit": 7, "count": 3}, "expected string"),
        ({"fruit": None, "count": 3}, "expected string"),
        (["apple", 3], "expected object"),
        ("apple", "expected object"),
        (None, "expected object"),
    ],
)
def test_values_that_break_the_small_table_are_reported(value: object, complaint: str) -> None:
    """十一组违反小表的值，各自至少报出一条问题，且话里含对应的词。
    缺 `count` 或 `fruit`，多出 `colour`，`count` 不是整数（"3"、3.0、`True`），
    `fruit` 不是文字（7、`None`），整个值不是对象（列表、文字、`None`）。"""
    found = problems_with(value, SMALL_TABLE)

    assert found
    assert any(complaint in problem for problem in found)


def test_enumerations_are_checked() -> None:
    """表限定只能是 `buy` 或 `sell` 时，"buy" 没有问题，"hold" 有问题。"""
    schema = {"type": "string", "enum": ["buy", "sell"]}

    assert problems_with("buy", schema) == []
    assert problems_with("hold", schema) != []


def test_a_keyword_the_check_does_not_know_is_refused() -> None:
    """表里用了小检查不认识的关键字 `minProperties` 时，抛 `ValueError`，不悄悄放过。"""
    with pytest.raises(ValueError, match="does not know"):
        problems_with({"a": 1}, {"type": "object", "minProperties": 1})


def test_a_type_the_check_does_not_know_is_refused() -> None:
    """表里写了小检查不认识的类型 `decimal` 时，抛 `ValueError`。"""
    with pytest.raises(ValueError, match="does not know the type"):
        problems_with(1, {"type": "decimal"})
