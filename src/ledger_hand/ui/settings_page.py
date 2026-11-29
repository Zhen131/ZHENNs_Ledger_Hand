"""这个文件是设置页 Settings：每项模型设置的现值、默认值和为什么这样默认，以及改动。

表上面一行话，说现在哪个插头在跟模型说话、连到哪个地址、有没有密钥。
表里每项模型设置一行（``Variable``）：现值、默认值、它管什么、为什么默认是这个。
这些都照 ``settings.ABOUT`` 存的写。设置模块里加了新的一项，这里自动出现。
temperature、最长回复这些模型参数都在这里看。
表下面的表单能改除密钥外的设置（``settings_form``），只对这个浏览器标签页有效。
重开页面或重启程序，就回到环境变量和默认值。数据文件夹只显示，不能改。
再往下是助手页「按名字对上资产」的两个开关，和存人回答的文件（``NAMES_WORDS``）。
最后是助手记录（``record_panel``）。

零件建不起来时页面照样打开。
它说为什么，只显示默认值和原因，不显示现值，也不给输入框。
因为环境里被拒的设置要回环境里改。
没有特别的决定。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.settings import (
    ABOUT,
    DATA_DIRECTORY_VARIABLE,
    NAME_TABLE_VARIABLE,
    REMEMBER_NAMES_VARIABLE,
    DataPlaces,
    ModelSettings,
    Variable,
)
from ledger_hand.ui import record_panel, sayings, session, settings_form
from ledger_hand.ui.setting_text import plug_in_use, shown
from ledger_hand.wiring import AssemblyError, Parts

PLUG_KEY = "settings_plug"
TABLE_KEY = "settings_table"
FOLDER_KEY = "settings_data_folder"
NAMES_KEY = "settings_asset_names"
# 这段话说两个名字对照开关管什么、关掉会怎样、以及那个文件。
NAMES_WORDS = (
    'When a name of an asset the ledger\'s list does not know is said ("微软"), the '
    "Assistant page matches it by the program's table of common company names "
    f'({NAME_TABLE_VARIABLE}) and by your earlier answers to "which asset" '
    f"({REMEMBER_NAMES_VARIABLE}); each is on or off, set before the program starts: the "
    "table is off by default, the answers on. With the table off, such a name is asked "
    "about, and a code answered is recorded as before. With answers not remembered, no "
    "answer is kept or used. The answers are kept in the file above, apart for the demo "
    "ledger and the ledger page; it is plain JSON you can open, change or delete, and "
    "deleting it forgets every answer."
)
# 标题下的一行说明，说这一页干什么（2026-11-29，产品负责人要求每页都有）。
PAGE_ABOUT = "Choose the model, set its options and see where your data is kept."
SCOPE = (
    "Changes made here last for this browser tab only. Opening the page again, or starting "
    "the program again, goes back to the environment variables and the defaults. Nothing is "
    "written to a file or to the environment."
)
_DEFAULTS = ModelSettings()


def rows(settings: ModelSettings | None) -> dict[str, list[str]]:
    """这个函数给出表的各列，每项设置一行；``settings`` 是 ``None`` 就没有「现值」那一列。"""
    table: dict[str, list[str]] = {"Setting": [variable.value for variable in Variable]}
    if settings is not None:
        table["Now"] = [shown(settings, variable) for variable in Variable]
    table["Default"] = [shown(_DEFAULTS, variable) for variable in Variable]
    table["What it sets"] = [ABOUT[variable].sets for variable in Variable]
    table["Why this default"] = [ABOUT[variable].reason for variable in Variable]
    return table


def main() -> None:
    """这个函数画整个设置页。"""
    st.header("Settings")
    st.markdown(PAGE_ABOUT)
    st.caption(SCOPE)
    try:
        parts = session.parts()
    except AssemblyError as error:
        st.error(sayings.assembly_failed(error))
        st.caption("Until then nothing can be changed here. Every setting, its default and why:")
        _table(None)
        return
    with st.container(key=PLUG_KEY):
        st.text(plug_in_use(parts.settings))
    _table(parts.settings)
    settings_form.draw(parts.settings)
    _data_folder(parts.places)
    _names(parts)
    record_panel.draw(parts.places)


def _table(settings: ModelSettings | None) -> None:
    with st.container(key=TABLE_KEY):
        st.table(rows(settings), hide_index=True)


def _data_folder(places: DataPlaces | None) -> None:
    with st.container(key=FOLDER_KEY):
        st.subheader("Data folder")
        if places is None:
            st.text(
                "None: these parts were handed in without a data folder, so nothing is exported."
            )
        else:
            st.text(
                f"Folder:  {places.directory}\nBook:    {places.book}\nExports: {places.exports}"
            )
        st.caption(
            f"Read only here: set {DATA_DIRECTORY_VARIABLE} before the program starts to keep "
            "the data somewhere else."
        )


def _names(parts: Parts) -> None:
    with st.container(key=NAMES_KEY):
        st.subheader("Names of assets")
        place = parts.places.asset_names if parts.places is not None else "none (no data folder)"
        table = "on" if parts.name_table else "off"
        answers = "on" if parts.remember_names else "off"
        st.text(
            f"{NAME_TABLE_VARIABLE}: {table}\n{REMEMBER_NAMES_VARIABLE}: {answers}\n"
            f"File:    {place}"
        )
        st.caption(NAMES_WORDS)


main()
