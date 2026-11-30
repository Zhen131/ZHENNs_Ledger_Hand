"""这个文件测数据放在哪：一个环境变量 `LEDGER_HAND_DATA_DIR`、它的默认值，以及读它不会建出任何东西。
这个变量不是模型设置：它不以模型设置的前缀开头，不在 `Variable` 里。
设了它，或设了脚本读的其他 `LEDGER_HAND_` 变量，模型设置也不会因此拒绝任何东西。
它存在是防数据文件夹的读法出错、或这个变量和模型设置互相干扰。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.settings import (
    BOOK_FILE_NAME,
    DATA_DIRECTORY_VARIABLE,
    ENV_PREFIX,
    EXPORTS_DIRECTORY_NAME,
    DataPlaces,
    SettingsError,
    Variable,
    load_data_places,
    load_model_settings,
)


def test_the_default_is_data_in_the_working_directory(tmp_path: Path) -> None:
    """没设变量时，数据文件夹是工作目录下的 `data`，小账文件和导出文件夹都在它里面。
    小账是手自己存在本机的那份买卖记录。
    """
    places = load_data_places({}, working_directory=tmp_path)

    assert places == DataPlaces(tmp_path / "data")
    assert places.book == tmp_path / "data" / BOOK_FILE_NAME
    assert places.exports == tmp_path / "data" / EXPORTS_DIRECTORY_NAME


@pytest.mark.parametrize("blank", ["", "  ", "\t\n"])
def test_a_blank_variable_takes_the_default(tmp_path: Path, blank: str) -> None:
    """变量是空字符串、几个空格、或制表符加换行时，当没设，仍用工作目录下的 `data`。"""
    places = load_data_places({DATA_DIRECTORY_VARIABLE: blank}, working_directory=tmp_path)

    assert places.directory == tmp_path / "data"


def test_an_absolute_folder_is_taken_as_it_is(tmp_path: Path) -> None:
    """变量写的是绝对路径时原样采用（前后的空格去掉），不受工作目录影响。"""
    named = tmp_path / "elsewhere" / "kept"

    places = load_data_places({DATA_DIRECTORY_VARIABLE: f" {named} "}, working_directory=Path("x"))

    assert places.directory == named


def test_a_relative_folder_is_taken_from_the_working_directory(tmp_path: Path) -> None:
    """变量写的是相对路径 `my/book` 时，从工作目录算起。"""
    places = load_data_places({DATA_DIRECTORY_VARIABLE: "my/book"}, working_directory=tmp_path)

    assert places.directory == tmp_path / "my" / "book"


def test_a_leading_tilde_is_the_home_folder(tmp_path: Path) -> None:
    """变量以 `~` 开头时，`~` 是用户的主目录，`~/kept` 就是主目录下的 `kept`。"""
    places = load_data_places({DATA_DIRECTORY_VARIABLE: "~/kept"}, working_directory=tmp_path)

    assert places.directory == Path.home() / "kept"


def test_the_process_environment_and_working_directory_are_read_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不给变量表和工作目录时，读真环境和当前目录。
    环境里没设变量时是当前目录下的 `data`；设成 `other` 后是当前目录下的 `other`。
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(DATA_DIRECTORY_VARIABLE, raising=False)
    assert load_data_places().directory == tmp_path / "data"

    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, "other")
    assert load_data_places().directory == tmp_path / "other"


def test_a_nul_character_is_refused(tmp_path: Path) -> None:
    """文件夹名里有空字符，抛 `SettingsError`，点名数据文件夹变量。"""
    with pytest.raises(SettingsError, match=DATA_DIRECTORY_VARIABLE):
        load_data_places({DATA_DIRECTORY_VARIABLE: "da\0ta"}, working_directory=tmp_path)


def test_reading_where_the_data_is_kept_makes_nothing(tmp_path: Path) -> None:
    """只是读数据放在哪，不会建出任何文件或文件夹，临时目录读完仍是空的。"""
    load_data_places({DATA_DIRECTORY_VARIABLE: "deep/folder"}, working_directory=tmp_path)
    load_data_places({}, working_directory=tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_the_variable_is_not_a_model_setting() -> None:
    """数据文件夹这个变量不带模型设置的前缀，也不在 `Variable` 里。"""
    assert not DATA_DIRECTORY_VARIABLE.startswith(ENV_PREFIX)
    assert DATA_DIRECTORY_VARIABLE not in {variable.value for variable in Variable}


def test_the_scripts_own_variables_never_make_the_model_settings_refuse(tmp_path: Path) -> None:
    """同时设着数据文件夹变量、`LEDGER_HAND_LEDGER_DIR`、`LEDGER_HAND_PYTHON` 时，
    读出的模型设置和什么都没设一样，不会拒绝。
    """
    environ = {
        DATA_DIRECTORY_VARIABLE: str(tmp_path),
        "LEDGER_HAND_LEDGER_DIR": str(tmp_path),
        "LEDGER_HAND_PYTHON": "python",
    }

    assert load_model_settings(environ) == load_model_settings({})
