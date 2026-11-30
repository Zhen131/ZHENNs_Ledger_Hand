"""这个文件测说明书（`docs/manual.md`）里的模型设置表，和设置模块里存的东西一致。
每个变量「设什么」和「默认值为什么这样」只在 `settings.ABOUT` 里存一份，说明书的表每个变量一行照抄。
这里防两边悄悄不一致，也查表里写的默认值就是设置模块用的那个。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.settings import (
    ABOUT,
    KEY_VARIABLES,
    ModelSettings,
    Variable,
    load_model_settings,
)

README = Path(__file__).resolve().parents[1] / "docs" / "manual.md"


def row(variable: Variable) -> list[str]:
    """这个函数交回说明书里 `variable` 那一行的各格，不含两头的竖线。"""
    start = f"| `{variable.value}` |"
    (line,) = [
        line for line in README.read_text(encoding="utf-8").splitlines() if line.startswith(start)
    ]
    return [cell.strip() for cell in line.strip().strip("|").split(" | ")]


@pytest.mark.parametrize("variable", list(Variable))
def test_the_readme_row_says_what_the_variable_sets_and_why_as_the_data_does(
    variable: Variable,
) -> None:
    """说明书里每个变量那一行，变量名、「设什么」、「默认值为什么」三格，
    和 `ABOUT` 里的一字不差。
    """
    name, _default, sets, reason = row(variable)

    assert name == f"`{variable.value}`"
    assert sets == ABOUT[variable].sets
    assert reason == ABOUT[variable].reason


@pytest.mark.parametrize("variable", [v for v in Variable if v not in KEY_VARIABLES])
def test_the_readme_names_the_default_the_settings_use(variable: Variable) -> None:
    """说明书里写的默认值，当作环境变量的值读进来，得到的就是设置的默认值。

    两把密钥那两项不查。
    """
    default = row(variable)[1].strip("`")
    field = ABOUT[variable].field

    assert getattr(load_model_settings({variable.value: default}), field) == getattr(
        ModelSettings(), field
    )


def test_the_readme_says_there_is_no_key_by_default() -> None:
    """两把密钥在说明书里的默认值都写 `(none)`，设置里默认也都没有密钥。"""
    assert row(Variable.KEY)[1] == "(none)"
    assert ModelSettings().api_key is None
    assert row(Variable.DEEPSEEK_KEY)[1] == "(none)"
    assert ModelSettings().deepseek_key is None
