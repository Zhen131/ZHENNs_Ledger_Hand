"""这个文件测启动账本助手连接用的设置。
测的有账本文件夹、两个端口、交给连接的几个环境变量。
这些只在这里读，包里别处不读。它们都不是模型设置，设了它们模型设置也不会拒绝任何东西。
它存在是防端口或文件夹读错、防多交环境变量给连接。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.settings import (
    DEFAULT_LEDGER_LINK_PORT,
    DEFAULT_LEDGER_PAGE_PORT,
    LEDGER_DIRECTORY_VARIABLE,
    LEDGER_LINK_PORT_VARIABLE,
    LEDGER_PAGE_PORT_VARIABLE,
    LedgerLinkSettings,
    SettingsError,
    load_ledger_link_settings,
    load_model_settings,
)


def test_nothing_set_names_no_folder_and_the_ledgers_own_ports() -> None:
    """什么都没设时，账本文件夹是 `None`，两个端口取账本自己的默认值：连接 47651，账本页 3000。"""
    read = load_ledger_link_settings({})

    assert read == LedgerLinkSettings(directory=None)
    assert (read.link_port, read.page_port) == (DEFAULT_LEDGER_LINK_PORT, DEFAULT_LEDGER_PAGE_PORT)
    assert (DEFAULT_LEDGER_LINK_PORT, DEFAULT_LEDGER_PAGE_PORT) == (47651, 3000)


def test_the_folder_and_both_ports_are_read() -> None:
    """文件夹 `" ledger "`（前后有空格）读成 `ledger`；连接端口 47668，账本页端口 3068。"""
    read = load_ledger_link_settings(
        {
            LEDGER_DIRECTORY_VARIABLE: " ledger ",
            LEDGER_LINK_PORT_VARIABLE: "47668",
            LEDGER_PAGE_PORT_VARIABLE: "3068",
        }
    )

    assert read.directory == Path("ledger")
    assert (read.link_port, read.page_port) == (47668, 3068)


def test_a_leading_tilde_is_the_home_folder() -> None:
    """文件夹以 `~` 开头时，`~` 是用户主目录，`~/ledger` 读成主目录下的 `ledger`。"""
    read = load_ledger_link_settings({LEDGER_DIRECTORY_VARIABLE: "~/ledger"})

    assert read.directory == Path.home() / "ledger"


@pytest.mark.parametrize("blank", ["", "  "])
def test_blank_values_take_the_defaults(blank: str) -> None:
    """文件夹和两个端口都是空字符串或几个空格时，当没设，全用默认值。"""
    read = load_ledger_link_settings(
        {
            LEDGER_DIRECTORY_VARIABLE: blank,
            LEDGER_LINK_PORT_VARIABLE: blank,
            LEDGER_PAGE_PORT_VARIABLE: blank,
        }
    )

    assert read == LedgerLinkSettings(directory=None)


@pytest.mark.parametrize("variable", [LEDGER_LINK_PORT_VARIABLE, LEDGER_PAGE_PORT_VARIABLE])
@pytest.mark.parametrize("value", ["0", "65536", "-1", "port", "1.5", "123456"])
def test_a_port_out_of_range_is_refused_naming_the_variable(variable: str, value: str) -> None:
    """两个端口变量各设成 `0`、`65536`、`-1`、`port`、`1.5`、`123456`，都抛 `SettingsError`。
    错误文字里点名那个变量。
    """
    with pytest.raises(SettingsError) as raised:
        load_ledger_link_settings({variable: value})

    assert variable in str(raised.value)


def test_a_folder_with_a_nul_is_refused() -> None:
    """文件夹名里有空字符，抛 `SettingsError`。"""
    with pytest.raises(SettingsError):
        load_ledger_link_settings({LEDGER_DIRECTORY_VARIABLE: "led\0ger"})


def test_only_path_and_home_are_handed_on_to_the_link() -> None:
    """环境里有 `PATH`、`HOME`、`LEDGER_HAND_MODEL_KEY`、`OTHER` 时，
    只把 `PATH` 和 `HOME` 交给连接。
    """
    read = load_ledger_link_settings(
        {"PATH": "/usr/bin", "HOME": "home-folder", "LEDGER_HAND_MODEL_KEY": "k", "OTHER": "x"}
    )

    assert dict(read.environment) == {"PATH": "/usr/bin", "HOME": "home-folder"}


def test_these_variables_are_not_model_settings() -> None:
    """账本文件夹和两个端口的变量设了，读模型设置也不抛错。"""
    load_model_settings(
        {
            LEDGER_DIRECTORY_VARIABLE: "ledger",
            LEDGER_LINK_PORT_VARIABLE: "47668",
            LEDGER_PAGE_PORT_VARIABLE: "3068",
        }
    )
