"""这个文件测带工具的调用用到的几种形状，和账本接口的错误。
这些形状要拒绝不可能的东西。
例如既没有工具调用又没有文字的回复、没有调用的一轮、键不是文字的参数。
`Role` 和 `FinishReason` 的取值在 `tests/test_ports.py` 里钉住，带工具的调用不加新的。
"""

from __future__ import annotations

import pytest

from ledger_hand.ports import (
    LedgerError,
    LedgerErrorKind,
    ToolCall,
    ToolCallTurn,
    ToolReply,
    ToolResult,
    ToolSpec,
)
from tests.fakes.scripted_model import scripted_record


def test_a_reply_with_no_call_needs_text() -> None:
    """工具回复没有工具调用时，文字不能是空白（`" "` 抛 `ValueError`）。
    有一个工具调用时，文字可以是空字符串。
    """
    with pytest.raises(ValueError):
        ToolReply(text=" ", calls=(), record=scripted_record())

    assert ToolReply(text="", calls=(ToolCall(name="a", arguments={}),), record=scripted_record())


def test_a_tool_call_turn_holds_at_least_one_call() -> None:
    """模型要工具的一轮里一个调用都没有，抛 `ValueError`。"""
    with pytest.raises(ValueError):
        ToolCallTurn(text="", calls=())


@pytest.mark.parametrize("arguments", [["a"], {1: "a"}, "a"])
def test_a_tool_calls_arguments_are_a_mapping_with_text_keys(arguments: object) -> None:
    """工具调用的参数是列表、键为数字的字典、文字时，抛 `TypeError`。"""
    with pytest.raises(TypeError):
        ToolCall(name="a", arguments=arguments)  # type: ignore[arg-type]


def test_a_tool_needs_a_name_and_a_schema() -> None:
    """工具说明的名字是空的，抛 `ValueError`。
    参数格式给成文字 `"{}"`，不是映射，抛 `TypeError`。
    """
    with pytest.raises(ValueError):
        ToolSpec(name="", description="", parameters={})
    with pytest.raises(TypeError):
        ToolSpec(name="a", description="", parameters="{}")  # type: ignore[arg-type]


def test_a_tool_result_is_a_name_and_text() -> None:
    """工具结果的内容是数字 3，不是文字，抛 `TypeError`。"""
    with pytest.raises(TypeError):
        ToolResult(name="a", content=3)  # type: ignore[arg-type]


def test_a_ledger_error_says_its_kind_code_and_sentence() -> None:
    """账本错误的文字是「种类 (错误码): 说明」，例如 `not_found (trade_not_found): No such trade.`。
    账本错误的种类按顺序正好七种，从 `unreachable` 到 `other`。
    """
    error = LedgerError(LedgerErrorKind.NOT_FOUND, "trade_not_found", "No such trade.")

    assert str(error) == "not_found (trade_not_found): No such trade."
    assert (error.kind, error.code, error.message) == (
        LedgerErrorKind.NOT_FOUND,
        "trade_not_found",
        "No such trade.",
    )
    assert [kind.value for kind in LedgerErrorKind] == [
        "unreachable",
        "unknown_asset",
        "asset_is_currency",
        "not_found",
        "timed_out",
        "result_unknown",
        "other",
    ]
