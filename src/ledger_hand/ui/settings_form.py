"""这个文件管设置页上改模型设置的表单：每项一个输入框、Apply 按钮、回到默认值的按钮。

除了两个密钥，每项模型设置都有一个输入框。
框里是现在的值，写成能打进环境变量的样子。
点 Apply，把文字改过的几项，连同之前改过的，一起交给 wiring 模块。
wiring 先读环境变量，再用设置自己的读法和检查把改动放进去（``session.rebuild``）。
成功了就重新建零件，所以下一次调模型，哪怕在一段话中间，也用新值。
被拒了，页面说是哪项设置、它的规矩是什么，什么都不变。
「Back to the environment and the defaults」丢掉在这里做的所有改动。

密钥不是输入框，页面只说有没有。
这个文件不读环境变量，也不写任何东西；改动只活到浏览器标签页关掉（``session``）。
没有特别的决定。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import streamlit as st

from ledger_hand.settings import ABOUT, KEY_VARIABLES, ModelSettings, Variable
from ledger_hand.ui import notes, sayings, session
from ledger_hand.ui.session import Note, Place, Tone
from ledger_hand.ui.setting_text import key_state, shown
from ledger_hand.wiring import AssemblyError

CHANGEABLE = tuple(variable for variable in Variable if variable not in KEY_VARIABLES)
APPLY_KEY = "settings_apply"
RESET_KEY = "settings_reset"
NOTE_KEY = "settings_note"

# 零件重新建好后说的话：哪些值变了、变成什么。
type _Saying = Callable[[Sequence[Variable], ModelSettings], str]


def input_key(variable: Variable) -> str:
    """这个函数给出 ``variable`` 那个输入框的 key，比如 ``setting_temperature``。"""
    return f"setting_{variable.name.lower()}"


def draw(settings: ModelSettings) -> None:
    """这个函数画除密钥外每项设置的输入框、Apply、回默认值的按钮和最后一句话。"""
    st.subheader("Change a setting")
    st.caption(
        "Type a new value and press Apply. A blank value takes the default, as a blank "
        "environment variable does."
    )
    for variable in CHANGEABLE:
        key = input_key(variable)
        session.offer(key, shown(settings, variable))
        st.text_input(variable.value, key=key, help=ABOUT[variable].sets)
    keys = ". ".join(
        f"{variable.value}: {key_state(getattr(settings, ABOUT[variable].field))}"
        for variable in Variable
        if variable in KEY_VARIABLES
    )
    st.text(f"{keys}. The keys are set in the environment only and cannot be changed here.")
    with st.container(horizontal=True):
        st.button("Apply", key=APPLY_KEY, type="primary", on_click=apply)
        st.button("Back to the environment and the defaults", key=RESET_KEY, on_click=reset)
    notes.draw(session.note(Place.SETTINGS), NOTE_KEY)


def apply() -> None:
    """这个函数带着到现在打的所有改动重新建零件；建不成就说为什么，什么都不改。"""
    before = session.parts().settings
    wanted = dict(session.changes())
    for variable in CHANGEABLE:
        typed = session.typed(input_key(variable))
        if typed is not None and typed.strip() != shown(before, variable):
            wanted[variable] = typed
    _rebuild(wanted, before, said=sayings.settings_applied)


def reset() -> None:
    """这个函数丢掉在页面上做的所有改动，回到环境变量和默认值。"""
    _rebuild({}, session.parts().settings, said=sayings.settings_reset)


def _rebuild(
    wanted: Mapping[Variable, str],
    before: ModelSettings,
    *,
    said: _Saying,
) -> None:
    try:
        built = session.rebuild(wanted)
    except AssemblyError as error:
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, sayings.assembly_failed(error)))
        return
    now = built.settings
    changed = [variable for variable in Variable if shown(now, variable) != shown(before, variable)]
    for variable in CHANGEABLE:
        session.put(input_key(variable), shown(now, variable))
    tone = Tone.DONE if changed else Tone.NOTHING
    session.keep_note(Place.SETTINGS, Note(tone, said(changed, now)))
