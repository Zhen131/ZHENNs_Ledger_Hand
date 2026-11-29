"""这个文件管设置页上的改动怎么生效：每个控件一动就生效，被拒就什么都不变。

每个控件改了值，就带着之前所有改动一起交给 wiring 模块重建零件（``session.rebuild``）。
成功了，下一次调模型就用新值；页头说一句 "Applied: ..."，用人话的名字。
被拒了，页头说是哪一项、规矩是什么；控件下一次画时回到在用的值。
换模型服务时，地址和模型回到那个服务的默认值，不然会拿着别家的模型名去问。
选了一个还用不了的服务（比如 DeepSeek 没有密钥），卡片停在它上面说缺什么。
这时在用的服务不变，所以页面从不把没在用的服务说成在用。
「Reset all」丢掉在这里做的所有改动，回到启动时读到的环境变量和默认值。

密钥不能当作一项设置改，页面只说有没有。
DeepSeek 的密钥另有一个密码框：贴进来点 Use this key，就换成 DeepSeek、用这把密钥。
它装在 ``TypedKey`` 里，单独交给 ``session.rebuild``，不进文字改动，也从不显示出来。
Forget this key 丢掉它；环境里也没有时换回本机，卡片停在 DeepSeek 上说缺密钥。
这个文件不读环境变量，也不写任何东西；改动只活到浏览器标签页关掉（``session``）。
为什么能在页面上贴密钥：产品负责人 2026-11-29 定（W28 50A 第三节）。
为什么不再要 Apply：产品负责人要点一下就生效（2026-11-29 定，W28 50A 第二节）。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

import streamlit as st

from ledger_hand.settings import (
    KEY_VARIABLES,
    ModelSettings,
    Plug,
    Secret,
    SettingsError,
    Variable,
    typed_deepseek_key,
)
from ledger_hand.ui import sayings, session
from ledger_hand.ui.session import Note, Place, Tone
from ledger_hand.ui.setting_text import shown
from ledger_hand.wiring import AssemblyError, Parts

# 页面上能改的设置：除两把密钥外的每一项，每项一个控件。
CHANGEABLE = tuple(variable for variable in Variable if variable not in KEY_VARIABLES)
RESET_KEY = "settings_reset"
NOTE_KEY = "settings_note"
SERVICE_KEY = "setting_plug"
# DeepSeek 密钥那个表单、密码框和两个按钮的 key；密码框故意不叫 setting_deepseek_key。
KEY_FORM_KEY = "settings_deepseek_key_form"
KEY_BOX_KEY = "settings_deepseek_key_box"
USE_KEY_KEY = "settings_use_key"
FORGET_KEY_KEY = "settings_forget_key"
_WANTED_KEY = "ledger_hand.settings.wanted_service"
_REFUSAL_KEY = "ledger_hand.settings.service_refusal"

# 零件重新建好后说的话：哪些值变了、变成什么。
type _Saying = Callable[[Sequence[Variable], ModelSettings], str]


def input_key(variable: Variable) -> str:
    """这个函数给出 ``variable`` 那个在用的控件的 key，比如 ``setting_temperature``。"""
    return f"setting_{variable.name.lower()}"


def draft_key(variable: Variable) -> str:
    """这个函数给出还没在用的服务卡片里那个输入框的 key，比如 ``draft_url``。"""
    return f"draft_{variable.name.lower()}"


def wanted() -> Plug | None:
    """这个函数给出选了但用不了的服务；没有就是 ``None``，卡片画在用的那个。"""
    kept = st.session_state.get(_WANTED_KEY)
    return kept if isinstance(kept, Plug) else None


def refusal() -> str | None:
    """这个函数给出选的服务为什么用不了，一句话；没有就是 ``None``。"""
    kept = st.session_state.get(_REFUSAL_KEY)
    return kept if isinstance(kept, str) else None


def change(variable: Variable, text: str) -> None:
    """这个函数把 ``variable`` 改成 ``text``，连同之前的改动一起重建零件。

    举例：temperature 从 0 改成 "0.3" → 零件重建，页头说 "Applied: Temperature is now 0.3."。

    什么时候出错：被拒时不抛，页头说为什么，零件和改动都不变。
    """
    wanted_now = dict(session.changes())
    wanted_now[variable] = text
    _rebuild(wanted_now, session.parts().settings, said=sayings.settings_applied)


def changed_control(variable: Variable, written: Callable[[object], str]) -> None:
    """这个函数是控件的 on_change：读控件的新值，用 ``written`` 写成文字后交给 ``change``。

    控件被清空（新值是 ``None``）就什么都不做，下一次画时它回到在用的值。
    """
    value = st.session_state.get(input_key(variable))
    if value is None:
        return
    change(variable, written(value))


def pick_service() -> None:
    """这个函数是服务按钮的 on_change：换到选中的服务，地址和模型回到它的默认值。

    举例：在用本机，点 DeepSeek，有密钥 → 换成 DeepSeek 和 deepseek-v4-pro。
    没有密钥 → 被拒，卡片停在 DeepSeek 上说缺密钥，在用的仍是本机。
    再点一下选中的那个按钮会把它取消，这里当作什么都没点。
    """
    chosen = st.session_state.get(SERVICE_KEY)
    if not isinstance(chosen, Plug):
        return
    _forget_wanted()
    if chosen is session.parts().settings.plug:
        return
    _switch({Variable.PLUG: chosen.value, Variable.URL: "", Variable.NAME: ""}, chosen)


def try_draft(plug: Plug, url: str, model: str) -> None:
    """这个函数用还没在用的服务卡片里打的地址和模型，再试一次换过去。"""
    _switch({Variable.PLUG: plug.value, Variable.URL: url, Variable.NAME: model}, plug)


def reset() -> None:
    """这个函数丢掉在页面上做的所有改动，回到环境变量和默认值；页面上贴的密钥也丢掉。"""
    _forget_wanted()
    _rebuild({}, session.parts().settings, said=sayings.settings_reset, key=None)


def use_typed_key() -> None:
    """这个函数是 Use this key 的 on_click：用密码框里贴的密钥换成 DeepSeek。

    第一步就把框里的字取出来、把框清空，这样中途出了什么事，明文也不留在框里。
    举例：贴 "sk-..." → 换成 DeepSeek，页头说 "Key taken: ..."，框是空的。
    举例：什么都没贴 → 说 "No key typed"，什么都不变。

    什么时候出错：不合规矩、或 DeepSeek 因为别的设置用不了，都不抛。
    页头说为什么，零件、改动和原来的密钥都不变，贴的这把不留下。
    """
    box = st.session_state.get(KEY_BOX_KEY)
    st.session_state[KEY_BOX_KEY] = ""
    try:
        key = typed_deepseek_key(box if isinstance(box, str) else "")
    except SettingsError as error:
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, sayings.key_refused(error)))
        return
    finally:
        box = None
    if key is None:
        session.keep_note(Place.SETTINGS, Note(Tone.NOTHING, sayings.NO_KEY_TYPED))
        return
    _use(key)


def _use(key: Secret) -> None:
    wanted_now = dict(session.changes())
    if session.parts().settings.plug is not Plug.DEEPSEEK:
        wanted_now.update({Variable.PLUG: Plug.DEEPSEEK.value, Variable.URL: "", Variable.NAME: ""})
    try:
        built = session.rebuild(wanted_now, key)
    except AssemblyError as error:
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, sayings.key_not_used(error)))
        if wanted() is Plug.DEEPSEEK:
            st.session_state[_REFUSAL_KEY] = sayings.settings_refused(error)
        return
    _forget_wanted()
    session.keep_note(Place.SETTINGS, Note(Tone.DONE, sayings.key_taken(built.settings)))


def forget_typed_key() -> None:
    """这个函数是 Forget this key 的 on_click：丢掉页面上贴的密钥，回到环境里那把。

    环境里也没有、DeepSeek 又正在用：换回本机，卡片停在 DeepSeek 上说缺密钥。
    为什么换回本机：不留一个一问就失败的状态（2026-11-29 定，W28 52B 第三节）。
    """
    if session.typed_key() is None:
        return
    wanted_now = dict(session.changes())
    try:
        built = session.rebuild(wanted_now, None)
    except AssemblyError:
        built = _back_to_local(wanted_now)
        if built is None:
            return
        st.session_state[_WANTED_KEY] = Plug.DEEPSEEK
        st.session_state[_REFUSAL_KEY] = None
    else:
        _forget_wanted()
    session.keep_note(Place.SETTINGS, Note(Tone.DONE, sayings.key_forgotten(built.settings)))


def _back_to_local(wanted_now: Mapping[Variable, str]) -> Parts | None:
    """这个函数不带密钥换回本机，别的改动照留；本机也建不起来就说为什么，答 None。"""
    local = {**wanted_now, Variable.PLUG: Plug.LOCAL.value, Variable.URL: "", Variable.NAME: ""}
    try:
        return session.rebuild(local, None)
    except AssemblyError as error:
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, sayings.settings_refused(error)))
        return None


def _switch(service: Mapping[Variable, str], plug: Plug) -> None:
    wanted_now = {**session.changes(), **service}
    if _rebuild(wanted_now, session.parts().settings, said=sayings.settings_applied):
        _forget_wanted()
        return
    st.session_state[_WANTED_KEY] = plug
    in_use = session.parts().settings
    if plug is Plug.DEEPSEEK and in_use.deepseek_key is None:
        said = sayings.deepseek_key_missing(in_use)
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, said))
    kept = session.note(Place.SETTINGS)
    st.session_state[_REFUSAL_KEY] = None if kept is None else kept.text


def _forget_wanted() -> None:
    st.session_state[_WANTED_KEY] = None
    st.session_state[_REFUSAL_KEY] = None


def _rebuild(
    wanted_now: Mapping[Variable, str],
    before: ModelSettings,
    *,
    said: _Saying,
    key: Secret | None | session.Kept = session.KEPT,
) -> bool:
    """这个函数重建零件并留下页头那句话；成功答 True，被拒答 False。

    ``key`` 默认沿用页面上贴的密钥；只有 Reset all 给 ``None``，把它丢掉。
    """
    try:
        built = session.rebuild(wanted_now, key)
    except AssemblyError as error:
        session.keep_note(Place.SETTINGS, Note(Tone.FAILED, sayings.settings_refused(error)))
        return False
    now = built.settings
    changed = [variable for variable in Variable if shown(now, variable) != shown(before, variable)]
    tone = Tone.DONE if changed else Tone.NOTHING
    session.keep_note(Place.SETTINGS, Note(tone, said(changed, now)))
    return True
