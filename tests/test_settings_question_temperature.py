"""这个文件测「写追问用的温度」这个设置。
它是唯一默认值大于 0 的温度。
写追问可以有点变化，而判断一段话、提取买卖、读回答仍用别的调用共用的温度。
它存在是防追问温度和普通温度混在一起，或写错的值被收下。
"""

from __future__ import annotations

import pytest

from ledger_hand.settings import (
    DEFAULT_QUESTION_TEMPERATURE,
    DEFAULT_TEMPERATURE,
    ModelSettings,
    SettingsError,
    Variable,
    load_model_settings,
)


def test_the_question_temperature_is_its_own_default_and_above_the_other() -> None:
    """什么都没设时，追问温度是它自己的默认值，而且比默认的普通温度高，普通温度是 0。"""
    loaded = load_model_settings({})

    assert loaded.question_temperature == DEFAULT_QUESTION_TEMPERATURE
    assert DEFAULT_QUESTION_TEMPERATURE > DEFAULT_TEMPERATURE == 0


def test_the_question_temperature_is_read_from_its_variable_alone() -> None:
    """只设追问温度变量为 1.2 时，追问温度是 1.2，普通温度仍是默认值。"""
    loaded = load_model_settings({Variable.QUESTION_TEMPERATURE.value: "1.2"})

    assert loaded.question_temperature == 1.2
    assert loaded.temperature == DEFAULT_TEMPERATURE
    assert Variable.QUESTION_TEMPERATURE.value == "LEDGER_HAND_MODEL_QUESTION_TEMPERATURE"


@pytest.mark.parametrize("text", ["-0.1", "warm", "1e1", "nan"])
def test_a_malformed_question_temperature_is_refused_by_name(text: str) -> None:
    """追问温度写成 `-0.1`、`warm`、`1e1`、`nan`，抛 `SettingsError`，文字里点名这个变量。"""
    with pytest.raises(SettingsError, match="QUESTION_TEMPERATURE"):
        load_model_settings({Variable.QUESTION_TEMPERATURE.value: text})


@pytest.mark.parametrize("value", [-1.0, float("inf"), True])
def test_a_question_temperature_out_of_range_is_refused(value: float) -> None:
    """在代码里造设置时，追问温度是 -1.0、无穷大或布尔值，抛 `SettingsError`，点名这个变量。"""
    with pytest.raises(SettingsError, match="QUESTION_TEMPERATURE"):
        ModelSettings(question_temperature=value)
