"""这个文件是设置页 Settings：从上到下六个区，主次分明，点一下就生效。

1. 页头：标题、一行说明、「改动立刻生效，只管这个标签页」，右边「Reset all」按钮。
   每次操作后的那句话（成功、没变、被拒）也显示在这里。
2. Model 主卡：谁在回答、换服务、和所选服务有关的设置（``settings_model_card``）。
3. Screenshots 卡，4. Fine tuning 折叠区（``settings_tuning``）。
5. 数据和记录，分三个页签：数据文件夹、资产名字的两个开关、助手记录（``record_panel``）。
6. 「Every setting, its default and why」折叠区：每项设置一行，五栏，照 ``settings.ABOUT`` 写。

零件建不起来时页面照样打开。
它说为什么，只显示默认值和原因，不显示现值，也不给任何控件。
因为环境里被拒的设置要回环境里改。
为什么这样分区：产品负责人要主次分明、方便操作（2026-11-29 定，W28 50A 第二节）。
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
from ledger_hand.ui import (
    notes,
    record_panel,
    sayings,
    session,
    settings_form,
    settings_look,
    settings_model_card,
    settings_tuning,
)
from ledger_hand.ui.session import Place
from ledger_hand.ui.setting_text import shown
from ledger_hand.wiring import AssemblyError, Parts

PAGE_KEY = "settings_page"
TABLE_KEY = "settings_table"
FOLDER_KEY = "settings_data_folder"
NAMES_KEY = "settings_asset_names"
DATA_KEY = "settings_data"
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
    "Changes take effect at once and last for this browser tab only. Nothing is written "
    "to a file or to the environment."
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
    with st.container(key=PAGE_KEY):
        try:
            parts = session.parts()
        except AssemblyError as error:
            _head(usable=False)
            settings_look.draw()
            st.error(sayings.assembly_failed(error))
            st.caption(
                "Until then nothing can be changed here. Every setting, its default and why:"
            )
            _table(None, expanded=True)
            return
        _head(usable=True)
        settings_look.draw()
        notes.draw(session.note(Place.SETTINGS), settings_form.NOTE_KEY)
        settings_model_card.draw(parts.settings)
        settings_tuning.screenshots(parts.settings)
        settings_tuning.fine_tuning(parts.settings)
        _data(parts)
        _table(parts.settings, expanded=False)


def _head(*, usable: bool) -> None:
    words, button = st.columns([5, 1], vertical_alignment="bottom")
    with words:
        st.header("Settings")
        st.markdown(PAGE_ABOUT)
        st.caption(f":material/bolt: {SCOPE}")
    if usable:
        with button:
            st.button(
                "Reset all",
                key=settings_form.RESET_KEY,
                icon=":material/restart_alt:",
                help="Undo every change made on this page: back to the environment "
                "variables and the defaults the program started with.",
                on_click=settings_form.reset,
                width="stretch",
            )


def _data(parts: Parts) -> None:
    with st.container(border=True, key=DATA_KEY):
        st.subheader(":material/folder_open: Data and records")
        folder, names, record = st.tabs(
            [
                ":material/folder: Data folder",
                ":material/badge: Asset names",
                ":material/history: Assistant record",
            ]
        )
        with folder:
            _data_folder(parts.places)
        with names:
            _names(parts)
        with record:
            record_panel.draw(parts.places)


def _table(settings: ModelSettings | None, *, expanded: bool) -> None:
    with (
        st.expander(
            "Every setting, its default and why", icon=":material/table_view:", expanded=expanded
        ),
        st.container(key=TABLE_KEY),
    ):
        st.table(rows(settings), hide_index=True)


def _data_folder(places: DataPlaces | None) -> None:
    with st.container(key=FOLDER_KEY):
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
        place = parts.places.asset_names if parts.places is not None else "none (no data folder)"
        table = "on" if parts.name_table else "off"
        answers = "on" if parts.remember_names else "off"
        st.text(
            f"{NAME_TABLE_VARIABLE}: {table}\n{REMEMBER_NAMES_VARIABLE}: {answers}\n"
            f"File:    {place}"
        )
        st.caption(NAMES_WORDS)


main()
