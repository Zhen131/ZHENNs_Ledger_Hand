"""这个文件测模型接口里的几种基本形状：消息、调用参数、结束原因和模型错误。
它存在是防这些形状的取值、取值范围和错误文字被悄悄改掉。
别的代码靠它们判断出了什么错，也靠它们和模型服务对话。
"""

from __future__ import annotations

import pytest

from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    Role,
)

VALID = {
    "temperature": 0.0,
    "top_p": 1.0,
    "max_reply_tokens": 1,
    "context_tokens": 1,
    "timeout_seconds": 0.5,
}


def parameters(**changes: object) -> ModelParameters:
    """这个函数造一组合法的模型参数，再用 `changes` 里的值覆盖其中几项。"""
    return ModelParameters(**{**VALID, **changes})  # type: ignore[arg-type]


def test_the_six_kinds_of_failure_are_exactly_these() -> None:
    """模型失败的种类正好六种。

    它们是连不上、超时、没有这个模型、请求太频繁、服务端出错、回复读不懂。
    """
    assert {kind.value for kind in ModelErrorKind} == {
        "unreachable",
        "timed_out",
        "model_not_found",
        "rate_limited",
        "server_error",
        "malformed_reply",
    }


def test_roles_carry_the_names_model_servers_use() -> None:
    """说话的角色按顺序是 `system`、`user`、`assistant`，和模型服务用的名字一致。"""
    assert [role.value for role in Role] == ["system", "user", "assistant"]


def test_finish_reasons_are_exactly_these() -> None:
    """回复结束的原因正好三种：`stopped`、`length_limit`、`not_reported`。"""
    assert {reason.value for reason in FinishReason} == {"stopped", "length_limit", "not_reported"}


@pytest.mark.parametrize(
    ("role", "content", "error"),
    [("user", "hi", TypeError), (Role.USER, None, TypeError), (Role.USER, b"hi", TypeError)],
)
def test_a_message_refuses_the_wrong_types(role: object, content: object, error: type) -> None:
    """消息的角色是文字 `"user"`，或内容是 `None` 或字节，都抛 `TypeError`。"""
    with pytest.raises(error):
        Message(role, content)  # type: ignore[arg-type]


def test_a_message_may_be_empty_text() -> None:
    """消息的内容可以是空字符串。"""
    assert Message(Role.USER, "").content == ""


@pytest.mark.parametrize(
    "changes",
    [
        {"temperature": 0},
        {"temperature": 1.7},
        {"top_p": 0.01},
        {"top_p": 1},
        {"max_reply_tokens": 32768, "context_tokens": 32768},
        {"timeout_seconds": 600},
    ],
)
def test_parameters_inside_the_ranges_are_taken(changes: dict[str, object]) -> None:
    """范围内的值被收下：温度 0 和 1.7，top_p 0.01 和 1，
    两个 token 数都是 32768，超时 600 秒。
    """
    built = parameters(**changes)
    for name, value in changes.items():
        assert getattr(built, name) == value


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"temperature": -0.1}, ValueError),
        ({"temperature": float("nan")}, ValueError),
        ({"temperature": float("inf")}, ValueError),
        ({"temperature": True}, TypeError),
        ({"temperature": "0"}, TypeError),
        ({"top_p": 0}, ValueError),
        ({"top_p": 1.01}, ValueError),
        ({"top_p": float("nan")}, ValueError),
        ({"max_reply_tokens": 0}, ValueError),
        ({"max_reply_tokens": 10.0}, TypeError),
        ({"max_reply_tokens": True}, TypeError),
        ({"context_tokens": -1}, ValueError),
        ({"context_tokens": None}, TypeError),
        ({"timeout_seconds": 0}, ValueError),
        ({"timeout_seconds": -1}, ValueError),
        ({"timeout_seconds": float("inf")}, ValueError),
        ({"timeout_seconds": False}, TypeError),
    ],
)
def test_parameters_outside_the_ranges_are_refused(
    changes: dict[str, object], error: type[Exception]
) -> None:
    """值不合要求就报错，错的种类按原因分。
    `ValueError`：温度小于 0，top_p 是 0 或大于 1，token 数小于 1，超时不大于 0，或值不是有限数。
    `TypeError`：布尔值、文字 `"0"`、小数 10.0 当 token 数、`None`。
    """
    with pytest.raises(error):
        parameters(**changes)


def test_an_error_names_its_kind_and_message() -> None:
    """错误种类是超时、说明是 `no reply within 5 seconds` 时，文字是 `timed_out: ` 加说明。
    没给状态码和回复开头，这两项都是 `None`。
    """
    error = ModelError(ModelErrorKind.TIMED_OUT, "no reply within 5 seconds")

    assert error.kind is ModelErrorKind.TIMED_OUT
    assert str(error) == "timed_out: no reply within 5 seconds"
    assert error.status is None
    assert error.snippet is None


def test_an_error_shows_the_status_and_the_start_of_the_reply() -> None:
    """带状态码 418 和回复开头 `teapot` 时，错误文字里两者都有。
    `repr` 里有状态码，没有回复开头。
    """
    error = ModelError(ModelErrorKind.SERVER_ERROR, "odd answer", status=418, snippet="teapot")

    assert str(error) == "server_error: odd answer (status 418); the reply began 'teapot'"
    assert repr(error) == "ModelError(SERVER_ERROR, 'odd answer', status=418)"


def test_an_error_can_be_caught_as_an_exception() -> None:
    """`ModelError` 能被当作普通异常抛出和接住，种类还在。"""
    with pytest.raises(ModelError) as caught:
        raise ModelError(ModelErrorKind.UNREACHABLE, "refused")
    assert caught.value.kind is ModelErrorKind.UNREACHABLE
