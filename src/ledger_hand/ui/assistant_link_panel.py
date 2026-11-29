"""这个文件管助手页顶上那一块：助手连的是哪本账本，和助手链接的状态。

人在演示账本和自己的账本页之间选。选了立刻生效、不用重启，并清掉这个标签页的聊天。
画控件之前先把留下的选择给它，因为切到别的页面时 Streamlit 会忘掉控件的值。

选了账本页，这一块说那条助手链接现在怎样，每次画页面都重读，Refresh 可以再读，还有 Start 和 Stop。
启动失败，用一句话说原因和怎么办。
链接在跑时，显示接口、连账本页的三步，和 "Show token"。
令牌点了 "Show token" 才画出来，是只读、能复制的文本；点 "Hide token" 后一点都不画。
不用密码框，因为密码框不管显示不显示都会把令牌送到浏览器。令牌也从不存进会话。

第一本账本的设置被拒时，这里也说：这个标签页改用演示账本开头。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.ledger.link_keeper import LinkKeeper, LinkState
from ledger_hand.settings import AssistantLedger
from ledger_hand.ui import assistant_ledger, assistant_session
from ledger_hand.ui.assistant_link_words import (
    STATE_WORDS,
    THREE_STEPS,
    no_link,
    start_failed,
)
from ledger_hand.wiring import NoLink, Parts

PANEL_KEY = "assistant_link_panel"
CHOICE_KEY = "assistant_ledger_choice"
START_KEY = "assistant_link_start"
STOP_KEY = "assistant_link_stop"
LINK_REFRESH_KEY = "assistant_link_refresh"
SHOW_TOKEN_KEY = "assistant_link_show_token"
HIDE_TOKEN_KEY = "assistant_link_hide_token"
STATE_KEY = "assistant_link_state"
TOKEN_KEY = "assistant_link_token"

_CHOICE_LABELS = {
    AssistantLedger.DEMO: "The demo ledger (invented, in memory)",
    AssistantLedger.PAGE: "Your ledger page (your real ledger)",
}


def draw(parts: Parts) -> None:
    """这个函数画这一块：账本的选择，选了账本页时再画链接。"""
    with st.container(key=PANEL_KEY):
        if parts.first_ledger_refused is not None:
            st.warning(
                f"{parts.first_ledger_refused}. The demo ledger is used first until it is "
                "corrected."
            )
        chosen = assistant_ledger.choice(parts)
        if assistant_session.value(CHOICE_KEY) is None:
            assistant_session.offer_value(CHOICE_KEY, chosen)
        st.radio(
            "Which ledger the assistant reaches",
            list(AssistantLedger),
            format_func=_CHOICE_LABELS.__getitem__,
            key=CHOICE_KEY,
            horizontal=True,
            on_change=assistant_ledger.switch,
            args=(CHOICE_KEY,),
        )
        if chosen is AssistantLedger.PAGE:
            _link(assistant_ledger.keeper())


def _link(found: LinkKeeper | NoLink) -> None:
    if isinstance(found, NoLink):
        st.warning(no_link(found))
        return
    state = found.state()
    running = state not in (LinkState.NOT_STARTED, LinkState.STOPPED)
    with st.container(key=STATE_KEY):
        st.text(f"Assistant link: {STATE_WORDS[state]}")
    failure = assistant_session.start_failure()
    if failure is not None and not running:
        st.warning(start_failed(failure))
    with st.container(horizontal=True):
        st.button("Start", key=START_KEY, on_click=assistant_ledger.start, disabled=running)
        st.button("Stop", key=STOP_KEY, on_click=assistant_ledger.stop, disabled=not running)
        st.button("Refresh", key=LINK_REFRESH_KEY, help="Reads again where the link stands.")
    port, page_port = found.port, found.page_port
    if port is None or page_port is None or state is LinkState.CONNECTED:
        return
    st.text(f"Port: {port}")
    st.text("\n".join(step.format(port=port, page_port=page_port) for step in THREE_STEPS))
    _token(found)


def _token(found: LinkKeeper) -> None:
    """这个函数只在点了显示时画令牌；每次向 keeper 要，从不存下来。"""
    if not assistant_session.token_shown():
        st.button("Show token", key=SHOW_TOKEN_KEY, on_click=assistant_ledger.show_token)
        return
    st.button("Hide token", key=HIDE_TOKEN_KEY, on_click=assistant_ledger.hide_token)
    token = found.token_to_show()
    if token is not None:
        with st.container(key=TOKEN_KEY):
            st.code(token, language=None)
