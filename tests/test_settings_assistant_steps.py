"""这个文件测助手一轮最多可以问几次模型这个设置。
它读环境变量 `LEDGER_HAND_ASSISTANT_STEPS`，读法和数据文件夹那个变量一样。
没设或只有空白，用默认值；范围内的整数被收下；别的都拒绝并点名变量。
它不是模型设置，所以设置页和设置表格都不变。
它存在是防这个变量读错、或混进模型设置里。
"""

from __future__ import annotations

import pytest

from ledger_hand.settings import (
    ASSISTANT_STEPS_VARIABLE,
    DEFAULT_ASSISTANT_STEPS,
    ENV_PREFIX,
    FEWEST_ASSISTANT_STEPS,
    MOST_ASSISTANT_STEPS,
    SettingsError,
    Variable,
    load_assistant_steps,
    load_model_settings,
)


def test_not_set_or_blank_is_the_default_of_six() -> None:
    """没设变量、或变量只有空格时，一轮最多问 6 次，也就是默认值 6。"""
    assert DEFAULT_ASSISTANT_STEPS == 6
    assert load_assistant_steps({}) == DEFAULT_ASSISTANT_STEPS
    assert load_assistant_steps({ASSISTANT_STEPS_VARIABLE: "  "}) == DEFAULT_ASSISTANT_STEPS


@pytest.mark.parametrize("steps", [FEWEST_ASSISTANT_STEPS, 9, MOST_ASSISTANT_STEPS])
def test_a_whole_number_within_the_bounds_is_taken(steps: int) -> None:
    """下限、9、上限这三个整数都被收下，值前后的空格不碍事。"""
    assert load_assistant_steps({ASSISTANT_STEPS_VARIABLE: f" {steps} "}) == steps


@pytest.mark.parametrize(
    "value",
    [str(FEWEST_ASSISTANT_STEPS - 1), str(MOST_ASSISTANT_STEPS + 1), "six", "6.0", "-6", "１０"],
)
def test_anything_else_is_refused_naming_the_variable(value: str) -> None:
    """比下限小 1、比上限大 1、`six`、`6.0`、`-6`、全角的 `１０`，都抛 `SettingsError`。

    错误文字里点名变量。
    """
    with pytest.raises(SettingsError) as caught:
        load_assistant_steps({ASSISTANT_STEPS_VARIABLE: value})

    assert ASSISTANT_STEPS_VARIABLE in str(caught.value)


def test_it_is_not_a_model_setting() -> None:
    """这个变量不带模型设置的前缀、不在 `Variable` 里；设了它，模型设置和没设时一样。"""
    assert not ASSISTANT_STEPS_VARIABLE.startswith(ENV_PREFIX)
    assert ASSISTANT_STEPS_VARIABLE not in {variable.value for variable in Variable}
    assert load_model_settings({ASSISTANT_STEPS_VARIABLE: "9"}) == load_model_settings({})
