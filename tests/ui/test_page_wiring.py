"""这个文件测 Record 页的零件从哪来：没有现成的，就走真的建零件流程。

会话里什么都没放时，页面自己用建零件流程造零件。造零件时不建出任何文件或文件夹。
造不出来时，页面说清原因，别的什么都不显示。
这里不发任何一段话，没有请求发到网上。
它存在是为了防页面起不来时一片空白，或者造零件时偷偷建了文件。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import tzlocal
from streamlit.testing.v1 import AppTest

from ledger_hand.settings import BOOK_FILE_NAME, Variable
from ledger_hand.storage.sqlite_store import SqliteStore
from ledger_hand.wiring import Parts
from tests.ui.app_harness import APP_FILE, INPUT_KEY, PARTS_KEY, SAVE_KEY


def bare_page() -> AppTest:
    """这个函数在会话里什么都不放的情况下打开程序，再切到 Record 页。"""
    return (
        AppTest.from_file(str(APP_FILE), default_timeout=30)
        .run()
        .switch_page("record_page.py")
        .run()
    )


def test_the_page_builds_its_parts_with_the_wiring_module_and_opens_nothing(
    machine: Path, tmp_path: Path
) -> None:
    """页面自己造零件：时区 Europe/Budapest，小账是数据文件夹里的那个文件，页面没有红字。

    小账是手自己存在本机的那份买卖记录。聊天框在，「Save」是灰的，数据文件夹和临时文件夹里都没建出东西。
    """
    page = bare_page()

    assert not page.exception
    assert not page.error
    parts = page.session_state[PARTS_KEY]
    assert isinstance(parts, Parts)
    assert parts.zone == "Europe/Budapest"
    assert isinstance(parts.book, SqliteStore)
    assert parts.book.path == machine / BOOK_FILE_NAME
    assert page.chat_input(key=INPUT_KEY) is not None
    assert page.button(key=SAVE_KEY).disabled
    assert not machine.exists()
    assert list(tmp_path.iterdir()) == []


def test_a_refused_setting_is_said_on_the_page_and_nothing_else_is_shown(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里把温度设成「warm」（不是数字）时，页面只有一条红字：「The program cannot start: …」。

    红字点名温度那项设置；页面上没有聊天框，也没有任何按钮。
    """
    monkeypatch.setenv(Variable.TEMPERATURE.value, "warm")

    page = bare_page()

    assert not page.exception
    (error,) = page.error
    assert error.value.startswith("The program cannot start: a setting was refused: ")
    assert Variable.TEMPERATURE.value in error.value
    assert len(page.chat_input) == 0
    assert len(page.button) == 0


def test_a_machine_zone_without_a_name_is_said_on_the_page(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """机器的时区名是「Not/AZone」（程序不认）时，页面只有一条红字，话里提到时区。

    页面上没有聊天框。
    """
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Not/AZone")

    page = bare_page()

    assert not page.exception
    (error,) = page.error
    assert "time zone" in error.value
    assert len(page.chat_input) == 0
