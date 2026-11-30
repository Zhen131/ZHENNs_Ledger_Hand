"""这个文件测资产名字匹配的两个开关：公司名对照表和记住用户的回答。读法和别的开关一样。
没设或只有空白时：对照表关、记住回答开。`on` 和 `off` 照写才被收下，别的都拒绝并点名变量。
两个都不是模型设置。说明书里每个变量那一行写的变量名和默认值，要和这里的一致。
回答记在数据文件夹里的文件里。它存在是防开关读错、或说明书和程序对不上。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.settings import (
    ASSET_NAMES_FILE_NAME,
    DEFAULT_NAME_TABLE,
    DEFAULT_REMEMBER_NAMES,
    ENV_PREFIX,
    NAME_TABLE_VARIABLE,
    REMEMBER_NAMES_VARIABLE,
    DataPlaces,
    SettingsError,
    Switch,
    Variable,
    load_model_settings,
    load_name_table,
    load_remember_names,
)

README = Path(__file__).resolve().parents[1] / "docs" / "manual.md"
SWITCHES = [(NAME_TABLE_VARIABLE, load_name_table), (REMEMBER_NAMES_VARIABLE, load_remember_names)]


@pytest.mark.parametrize(
    ("variable", "load", "default"),
    [
        (NAME_TABLE_VARIABLE, load_name_table, False),
        (REMEMBER_NAMES_VARIABLE, load_remember_names, True),
    ],
)
def test_not_set_or_blank_is_the_default_the_table_off_the_answers_on(
    variable: str,
    load,  # type: ignore[no-untyped-def]
    default: bool,  # noqa: FBT001
) -> None:
    """没设、空字符串、几个空格时，用默认值：公司名对照表是关，记住回答是开。"""
    assert DEFAULT_NAME_TABLE is Switch.OFF
    assert DEFAULT_REMEMBER_NAMES is Switch.ON
    assert load({}) is default
    assert load({variable: ""}) is default
    assert load({variable: "  "}) is default


@pytest.mark.parametrize(("variable", "load"), SWITCHES)
def test_on_and_off_are_taken(variable: str, load) -> None:  # type: ignore[no-untyped-def]
    """`on` 读成开，前后带空格的 ` off ` 读成关。"""
    assert load({variable: "on"}) is True
    assert load({variable: " off "}) is False


@pytest.mark.parametrize(("variable", "load"), SWITCHES)
@pytest.mark.parametrize("value", ["ON", "Off", "yes", "1", "true", "开"])
def test_anything_else_is_refused_naming_the_variable(
    variable: str,
    load,  # type: ignore[no-untyped-def]
    value: str,
) -> None:
    """`ON`、`Off`、`yes`、`1`、`true`、`开` 都被拒绝，抛 `SettingsError`，文字里点名变量。"""
    with pytest.raises(SettingsError) as caught:
        load({variable: value})

    assert variable in str(caught.value)


@pytest.mark.parametrize("variable", [NAME_TABLE_VARIABLE, REMEMBER_NAMES_VARIABLE])
def test_neither_is_a_model_setting(variable: str) -> None:
    """两个变量都不带模型设置的前缀、不在 `Variable` 里；设成 `off` 时模型设置不变。"""
    assert not variable.startswith(ENV_PREFIX)
    assert variable not in {one.value for one in Variable}
    assert load_model_settings({variable: "off"}) == load_model_settings({})


@pytest.mark.parametrize(
    ("variable", "default"),
    [(NAME_TABLE_VARIABLE, DEFAULT_NAME_TABLE), (REMEMBER_NAMES_VARIABLE, DEFAULT_REMEMBER_NAMES)],
)
def test_the_readme_row_names_the_variable_and_the_default_held_here(
    variable: str, default: Switch
) -> None:
    """说明书（`docs/manual.md`）里每个变量只有一行。
    那一行写的变量名对，写的默认值和程序里的默认值一致。
    """
    start = f"| `{variable}` |"
    (line,) = [
        line for line in README.read_text(encoding="utf-8").splitlines() if line.startswith(start)
    ]
    name, written, _sets, _why = (cell.strip() for cell in line.strip().strip("|").split(" | "))

    assert name == f"`{variable}`"
    assert written.strip("`") == default.value


def test_the_file_of_answers_is_in_the_data_folder(tmp_path: Path) -> None:
    """记录用户回答的文件是数据文件夹里的 `asset-names.json`。"""
    assert DataPlaces(tmp_path).asset_names == tmp_path / ASSET_NAMES_FILE_NAME
    assert ASSET_NAMES_FILE_NAME == "asset-names.json"
