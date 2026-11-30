"""这个文件测「汇率和上一次差百分之几才算可疑」这个设置。
读法和成交价倍数那个设置一样。
没设或只有空白，用默认值 10；大于 0、不超过 1000 的小数被收下；别的都拒绝并点名变量。
它不是模型设置。说明书里它那一行写的变量名和默认值，要和这里的一致。
它存在是防这个百分数读错，让汇率该标可疑的没标、不该标的乱标。
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ledger_hand.settings import (
    DEFAULT_RATE_GAP_PERCENT,
    ENV_PREFIX,
    RATE_GAP_PERCENT_VARIABLE,
    SettingsError,
    Variable,
    load_model_settings,
    load_rate_gap_percent,
)

README = Path(__file__).resolve().parents[1] / "docs" / "manual.md"


def test_not_set_or_blank_is_the_default_of_ten() -> None:
    """没设、空字符串、几个空格时，百分数是默认值 10。"""
    assert Decimal(10) == DEFAULT_RATE_GAP_PERCENT
    assert load_rate_gap_percent({}) == DEFAULT_RATE_GAP_PERCENT
    assert load_rate_gap_percent({RATE_GAP_PERCENT_VARIABLE: ""}) == DEFAULT_RATE_GAP_PERCENT
    assert load_rate_gap_percent({RATE_GAP_PERCENT_VARIABLE: "  "}) == DEFAULT_RATE_GAP_PERCENT


@pytest.mark.parametrize(
    ("value", "percent"), [("10", "10"), ("2.5", "2.5"), ("0.1", "0.1"), (" 1000 ", "1000")]
)
def test_a_decimal_above_zero_and_at_most_a_thousand_is_taken(value: str, percent: str) -> None:
    """10、2.5、0.1 被收下，上限 1000（前后带空格）也被收下。"""
    assert load_rate_gap_percent({RATE_GAP_PERCENT_VARIABLE: value}) == Decimal(percent)


@pytest.mark.parametrize("value", ["0", "0.0", "1001", "ten", "１０", "1 0", "-5", "1e1", "NaN"])
def test_anything_else_is_refused_naming_the_variable(value: str) -> None:
    """不大于 0 的（`0`、`0.0`）、超过 1000 的、不是朴素数字的都抛 `SettingsError`。
    错误文字点名变量。不是朴素数字的有 `ten`、全角 `１０`、`1 0`、`-5`、`1e1`、`NaN`。
    """
    with pytest.raises(SettingsError) as caught:
        load_rate_gap_percent({RATE_GAP_PERCENT_VARIABLE: value})

    assert RATE_GAP_PERCENT_VARIABLE in str(caught.value)


def test_it_is_not_a_model_setting() -> None:
    """这个变量不带模型设置的前缀、不在 `Variable` 里；设成 3 时模型设置不变。"""
    assert not RATE_GAP_PERCENT_VARIABLE.startswith(ENV_PREFIX)
    assert RATE_GAP_PERCENT_VARIABLE not in {variable.value for variable in Variable}
    assert load_model_settings({RATE_GAP_PERCENT_VARIABLE: "3"}) == load_model_settings({})


def test_the_readme_row_names_the_variable_and_the_default_held_here() -> None:
    """说明书里这个变量只有一行，变量名对，写的默认值等于程序里的默认值。"""
    start = f"| `{RATE_GAP_PERCENT_VARIABLE}` |"
    (line,) = [
        line for line in README.read_text(encoding="utf-8").splitlines() if line.startswith(start)
    ]
    name, default, _sets, _why = (cell.strip() for cell in line.strip().strip("|").split(" | "))

    assert name == f"`{RATE_GAP_PERCENT_VARIABLE}`"
    assert Decimal(default.strip("`")) == DEFAULT_RATE_GAP_PERCENT
