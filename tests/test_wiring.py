"""这个文件测接线模块 `wiring` 按设置和这台机器的情况，把各个零件接在一起。
接线时不发请求、不打开文件；机器的时区由 `tzlocal` 读出，测试里换成了假的。
设置被拒，或机器时区没有程序认的名字，会抛 `AssemblyError`，并说明是哪一种。
它存在是防程序启动时零件接错、接线时偷偷联网或建文件，或出错时说不清原因。
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
import tzlocal

from ledger_hand import wiring
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.flows.recording import tuning_from
from ledger_hand.settings import (
    BOOK_FILE_NAME,
    DATA_DIRECTORY_VARIABLE,
    ModelSettings,
    SettingsError,
    Variable,
)
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.wiring import AssemblyError, AssemblyProblem, Parts, assemble


def test_the_parts_are_built_from_the_settings_and_the_machine(machine: Path) -> None:
    """什么都没设时，接出的零件是这样的。
    时区是 `Europe/Budapest`，资产表用内置的币表，调用参数和默认设置算出的一样。
    小账（手存在本机的买卖记录）是 `SqliteStore`，文件在数据文件夹里，模型有聊天的方法。
    """
    parts = assemble()

    assert isinstance(parts, Parts)
    assert parts.zone == "Europe/Budapest"
    assert parts.assets.coins is BUILT_IN_TABLE
    assert parts.tuning == tuning_from(ModelSettings())
    assert isinstance(parts.book, SqliteStore)
    assert parts.book.path == machine / BOOK_FILE_NAME
    assert callable(parts.model.chat)


def test_building_the_parts_opens_nothing_and_makes_nothing(machine: Path, tmp_path: Path) -> None:
    """接线之后数据文件夹还没建出来，临时目录里也没多出任何文件。"""
    before = sorted(tmp_path.rglob("*"))

    assemble()

    assert not machine.exists()
    assert sorted(tmp_path.rglob("*")) == before


def test_the_settings_reach_the_tuning(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """环境里把追问温度设成 0.3，接出的零件里，追问用的温度就是 0.3。"""
    monkeypatch.setenv(Variable.QUESTION_TEMPERATURE.value, "0.3")

    parts = assemble()

    assert parts.tuning.question_parameters is not None
    assert parts.tuning.question_parameters.temperature == 0.3


def test_the_clock_gives_the_current_moment_with_an_offset() -> None:
    """程序的钟读出的时刻带时区、偏移是 0（UTC），连读两次，后一次不早于前一次。"""
    first = wiring.read_clock()
    second = wiring.read_clock()

    assert first.utcoffset() == timedelta(0)
    assert first <= second


def test_a_refused_model_setting_is_an_assembly_error(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里温度设成 `warm` 时，接线抛 `AssemblyError`，原因是设置被拒，文字里点名温度变量。"""
    monkeypatch.setenv(Variable.TEMPERATURE.value, "warm")

    with pytest.raises(AssemblyError) as raised:
        assemble()

    assert raised.value.problem is AssemblyProblem.SETTING_REFUSED
    assert Variable.TEMPERATURE.value in str(raised.value)


def test_a_refused_data_setting_is_an_assembly_error(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数据文件夹的设置被拒时，接线抛 `AssemblyError`，原因是设置被拒，文字里点名数据文件夹变量。
    环境变量带不了它拒绝的空字符，所以用一个假的读取函数来演被拒。
    """

    def refused() -> None:
        raise SettingsError(f"{DATA_DIRECTORY_VARIABLE}: refused")

    monkeypatch.setattr(wiring, "load_data_places", refused)

    with pytest.raises(AssemblyError) as raised:
        assemble()

    assert raised.value.problem is AssemblyProblem.SETTING_REFUSED
    assert DATA_DIRECTORY_VARIABLE in str(raised.value)


@pytest.mark.parametrize("name", ["Not/AZone", "localtime", ""])
def test_a_machine_zone_the_program_does_not_take_is_an_assembly_error(
    machine: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """机器的时区名是 `Not/AZone`、`localtime` 或空字符串，程序都不认，接线抛 `AssemblyError`。
    原因是时区没有程序认的名字。
    """
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: name)

    with pytest.raises(AssemblyError) as raised:
        assemble()

    assert raised.value.problem is AssemblyProblem.NO_ZONE_NAME


@pytest.mark.parametrize("error", [LookupError("none"), OSError("unreadable"), ValueError("odd")])
def test_a_machine_zone_that_cannot_be_read_is_an_assembly_error(
    machine: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """读机器时区时抛 `LookupError`、`OSError` 或 `ValueError`，接线都抛 `AssemblyError`。
    原因同样是时区没有程序认的名字。
    """

    def unreadable() -> str:
        raise error

    monkeypatch.setattr(tzlocal, "get_localzone_name", unreadable)

    with pytest.raises(AssemblyError) as raised:
        assemble()

    assert raised.value.problem is AssemblyProblem.NO_ZONE_NAME
