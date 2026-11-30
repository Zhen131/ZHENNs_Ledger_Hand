"""这个文件测「成交价和市场价差几倍才算可疑」这个设置，读法和助手的步数上限一样。
没设或只有空白，用默认值 5；大于 1、不超过 1000 的小数被收下；别的都拒绝并点名变量。
它不是模型设置。说明书里它那一行写的变量名和默认值，要和这里的一致。
它存在是防这个倍数读错，让买卖该标可疑的没标、不该标的乱标。
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ledger_hand.settings import (
    DEFAULT_PRICE_GAP_TIMES,
    ENV_PREFIX,
    PRICE_GAP_TIMES_VARIABLE,
    SettingsError,
    Variable,
    load_model_settings,
    load_price_gap_times,
)

README = Path(__file__).resolve().parents[1] / "docs" / "manual.md"


def test_not_set_or_blank_is_the_default_of_five() -> None:
    """没设、空字符串、几个空格时，倍数是默认值 5。"""
    assert Decimal(5) == DEFAULT_PRICE_GAP_TIMES
    assert load_price_gap_times({}) == DEFAULT_PRICE_GAP_TIMES
    assert load_price_gap_times({PRICE_GAP_TIMES_VARIABLE: ""}) == DEFAULT_PRICE_GAP_TIMES
    assert load_price_gap_times({PRICE_GAP_TIMES_VARIABLE: "  "}) == DEFAULT_PRICE_GAP_TIMES


@pytest.mark.parametrize(("value", "times"), [("3", "3"), ("2.5", "2.5"), (" 1000 ", "1000")])
def test_a_decimal_above_one_and_at_most_a_thousand_is_taken(value: str, times: str) -> None:
    """3、2.5 被收下，上限 1000（前后带空格）也被收下。"""
    assert load_price_gap_times({PRICE_GAP_TIMES_VARIABLE: value}) == Decimal(times)


@pytest.mark.parametrize(
    "value", ["1", "0.5", "1001", "five", "５", "5 0", "-5", "5e1", "1.0", "NaN", "Infinity"]
)
def test_anything_else_is_refused_naming_the_variable(value: str) -> None:
    """不大于 1 的（`1`、`0.5`、`1.0`）、超过 1000 的、不是朴素数字的都抛 `SettingsError`。
    错误文字点名变量。不是朴素数字的有 `five`、全角 `５`、`5 0`、`-5`、`5e1`、`NaN`、`Infinity`。
    """
    with pytest.raises(SettingsError) as caught:
        load_price_gap_times({PRICE_GAP_TIMES_VARIABLE: value})

    assert PRICE_GAP_TIMES_VARIABLE in str(caught.value)


def test_it_is_not_a_model_setting() -> None:
    """这个变量不带模型设置的前缀、不在 `Variable` 里；设成 3 时模型设置不变。"""
    assert not PRICE_GAP_TIMES_VARIABLE.startswith(ENV_PREFIX)
    assert PRICE_GAP_TIMES_VARIABLE not in {variable.value for variable in Variable}
    assert load_model_settings({PRICE_GAP_TIMES_VARIABLE: "3"}) == load_model_settings({})


def test_the_readme_row_names_the_variable_and_the_default_held_here() -> None:
    """说明书里这个变量只有一行，变量名对，写的默认值等于程序里的默认值。"""
    start = f"| `{PRICE_GAP_TIMES_VARIABLE}` |"
    (line,) = [
        line for line in README.read_text(encoding="utf-8").splitlines() if line.startswith(start)
    ]
    name, default, _sets, _why = (cell.strip() for cell in line.strip().strip("|").split(" | "))

    assert name == f"`{PRICE_GAP_TIMES_VARIABLE}`"
    assert Decimal(default.strip("`")) == DEFAULT_PRICE_GAP_TIMES
