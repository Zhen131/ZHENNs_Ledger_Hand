"""这个文件测接线模块造出的助手连接保管者，和「助手页先找哪个账本」那个设置。
没有账本文件夹、或端口被拒，就没有保管者，只有一个原因；有文件夹就有一个还没启动的保管者。
新开一页先到演示账本，除非设置指明用账本页；值被拒时仍先到演示账本，并说明原因。
它存在是防保管者造错，或设置写错时助手页悄悄去连真账本。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.ledger.link_keeper import LinkKeeper, LinkState
from ledger_hand.settings import (
    ASSISTANT_LEDGER_VARIABLE,
    LEDGER_DIRECTORY_VARIABLE,
    LEDGER_LINK_PORT_VARIABLE,
    AssistantLedger,
    SettingsError,
    load_assistant_ledger,
)
from ledger_hand.wiring import LinkNotSet, NoLink, _first_ledger, link_keeper


def test_without_the_ledgers_folder_there_is_no_keeper_and_it_says_which_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没设账本文件夹时，造保管者得到「没有文件夹」这个原因，原因里点名账本文件夹变量。"""
    monkeypatch.delenv(LEDGER_DIRECTORY_VARIABLE, raising=False)

    found = link_keeper()

    assert found == NoLink(LinkNotSet.NO_FOLDER)
    assert LEDGER_DIRECTORY_VARIABLE in LinkNotSet.NO_FOLDER.value


def test_a_port_refused_is_said_with_the_settings_words(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """设了账本文件夹、但连接端口写成 `seventy` 时，没有保管者，原因是设置被拒。
    说明里点名连接端口变量。
    """
    monkeypatch.setenv(LEDGER_DIRECTORY_VARIABLE, str(tmp_path))
    monkeypatch.setenv(LEDGER_LINK_PORT_VARIABLE, "seventy")

    found = link_keeper()

    assert isinstance(found, NoLink)
    assert found.reason is LinkNotSet.SETTING_REFUSED
    assert LEDGER_LINK_PORT_VARIABLE in found.detail


def test_with_a_folder_there_is_a_keeper_not_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """设了账本文件夹时，造出一个保管者，状态是还没启动。"""
    monkeypatch.setenv(LEDGER_DIRECTORY_VARIABLE, str(tmp_path))

    found = link_keeper()

    assert isinstance(found, LinkKeeper)
    assert found.state() is LinkState.NOT_STARTED


def test_a_start_in_a_folder_that_is_not_the_ledgers_fails_and_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """账本文件夹设成一个不是账本的空文件夹时，启动返回一个失败，状态仍是还没启动。"""
    monkeypatch.setenv(LEDGER_DIRECTORY_VARIABLE, str(tmp_path))
    found = link_keeper()
    assert isinstance(found, LinkKeeper)

    failure = found.start()

    assert failure is not None
    assert found.state() is LinkState.NOT_STARTED


@pytest.mark.parametrize(
    ("value", "first"),
    [
        ("", AssistantLedger.DEMO),
        ("  ", AssistantLedger.DEMO),
        ("demo", AssistantLedger.DEMO),
        ("page", AssistantLedger.PAGE),
    ],
)
def test_the_first_ledger_is_the_demo_unless_the_page_is_named(
    value: str, first: AssistantLedger
) -> None:
    """变量是空字符串、几个空格、`demo` 时先用演示账本，是 `page` 时先用账本页。
    完全没设变量时也是演示账本。
    """
    assert load_assistant_ledger({ASSISTANT_LEDGER_VARIABLE: value}) is first
    assert load_assistant_ledger({}) is AssistantLedger.DEMO


def test_a_first_ledger_refused_names_the_variable_and_the_two_values() -> None:
    """变量写成 `real` 时抛 `SettingsError`，文字点名变量并列出 `demo` 和 `page` 两个可选值。"""
    with pytest.raises(SettingsError) as raised:
        load_assistant_ledger({ASSISTANT_LEDGER_VARIABLE: "real"})

    assert str(raised.value) == f"{ASSISTANT_LEDGER_VARIABLE}: demo or page, not 'real'"


def test_the_parts_start_with_the_demo_and_say_why_when_the_setting_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """变量写成 `real` 被拒时，接线读出的先用账本是演示账本。
    同时带回被拒的说明，说明里有 `'real'`。
    """
    monkeypatch.setenv(ASSISTANT_LEDGER_VARIABLE, "real")

    first, refused = _first_ledger()

    assert first is AssistantLedger.DEMO
    assert refused is not None and "'real'" in refused
