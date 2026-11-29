"""这个文件是助手页 Assistant：左边跟助手聊天，右边是助手发出去的提议。

人每发消息、传文件或点按钮，Streamlit 都从头跑一遍这个文件。
发的内容已先交给流程（``assistant_turns``），页面只画留下来的东西。
顶上常驻一行话说连的是哪本账本：演示账本是普通字，自己的账本页是彩色框。
它下面是选账本、启动助手链接的那块（``assistant_link_panel``）。
用云端插头时，旁边有云端提醒（``cloud_notice``）。
没有账本连着，输入框变灰，什么都不送。
选了账本页但没连上，输入框照开，页面自己答「没连上、怎么连」，不问模型。
聊天框下面是截图区（``screenshot_panel.draw_panel``），键和存截图的地方是助手页自己的。
「New chat」忘掉这段聊天，没答的追问一起丢；聊天只活到标签页关掉。
零件建不起来时，页面说为什么，别的都不画。
没有特别的决定。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ui import (
    assistant_cards,
    assistant_ledger,
    assistant_link_panel,
    assistant_session,
    assistant_turns,
    assistant_view,
    cloud_notice,
    sayings,
    screenshot_panel,
    session,
)
from ledger_hand.ui.assistant_failure_words import stop_words
from ledger_hand.ui.cloud_notice import ASSISTANT_NOTICE_KEY
from ledger_hand.ui.screenshot_panel import Panel
from ledger_hand.ui.session import ASSISTANT_SPOT
from ledger_hand.wiring import AssemblyError, Parts

LEDGER_LINE_KEY = "assistant_ledger_line"
NOTICE_KEY = "assistant_notice"
INPUT_KEY = "assistant_chat_input"
LOG_KEY = "assistant_chat_log"
NEW_CHAT_KEY = "assistant_new_chat"
# 标题下的一行说明，说这一页干什么（2026-11-29，产品负责人要求每页都有）。
PAGE_ABOUT = (
    "Chat with your ledger: record a trade, ask about your trades, change one or delete one. "
    "The assistant only proposes. You confirm."
)
_EXAMPLE = (
    "Ask about your trades, record one, or change one; for example: What do I hold? / "
    "Bought 2 MSFT at 410 dollars each today at 15:30 on IBKR, fee 1 dollar"
)

PANEL = Panel(
    spot=ASSISTANT_SPOT,
    read="assistant_screenshot_read",
    note="assistant_screenshot_note",
    go_on_key="assistant_screenshot_continue",
    drop_key="assistant_screenshot_drop",
    upload="assistant_screenshot_upload_{round}",
    note_example="For example: the fee, or the platform",
    take=assistant_turns.take_screenshot,
    keep=assistant_turns.keep_box,
    go_on=assistant_turns.continue_screenshot,
    drop=assistant_turns.drop_screenshot,
)


def _ledger_line(parts: Parts) -> str:
    if parts.ledger is None or parts.ledger_kind is None:
        return "Ledger: none connected"
    return f"Ledger: {parts.ledger_kind.value}"


def _draw_ledger_line(parts: Parts) -> None:
    with st.container(key=LEDGER_LINE_KEY):
        if parts.ledger_kind is LedgerKind.PAGE and parts.ledger is not None:
            st.info(_ledger_line(parts))
        else:
            st.caption(_ledger_line(parts))


def main() -> None:
    """这个函数画整个助手页。"""
    st.markdown(PAGE_ABOUT)
    try:
        kept = session.parts()
    except AssemblyError as error:
        st.error(sayings.assembly_failed(error))
        return
    # 画页面和交给流程的都用 parts_now 给的零件，它带着这个标签页选的账本。
    parts = assistant_ledger.parts_now(kept)
    _draw_ledger_line(parts)
    cloud_notice.draw(cloud_notice.assistant_words(parts.settings), ASSISTANT_NOTICE_KEY)
    assistant_link_panel.draw(kept)
    stop = assistant_turns.usable(parts)
    if stop is not None:
        with st.container(key=NOTICE_KEY):
            refused = (
                parts.steps_refused
                or parts.price_gap_refused
                or parts.rate_gap_refused
                or parts.names_refused
                or ""
            )
            st.warning(stop_words(stop, parts.assistant_steps, refused))
    state = assistant_session.chat()
    waiting = state.recording is not None or state.editing is not None
    talk, side = st.columns([2, 1], gap="large")
    with talk:
        with st.container(height=560, key=LOG_KEY, autoscroll=True):
            exchanges = assistant_session.exchanges()
            if not exchanges:
                st.caption(f"{_EXAMPLE}.")
            assistant_view.draw(parts, exchanges)
        st.chat_input(
            "Ask, record or change a trade, or answer the question",
            key=INPUT_KEY,
            on_submit=assistant_turns.take_typed,
            args=(INPUT_KEY,),
            disabled=stop is not None,
        )
        # 这几种时候不念截图：有追问等着、没账本、步数设置被拒、账本页没连上。
        busy = (
            waiting
            or parts.ledger is None
            or parts.steps_refused is not None
            or not assistant_ledger.page_connected(parts)
        )
        screenshot_panel.draw_panel(parts, PANEL, busy=busy)
    with side:
        st.button(
            "New chat",
            key=NEW_CHAT_KEY,
            on_click=assistant_turns.start_new_chat,
            help="Forgets this chat. A question still waiting for an answer is dropped.",
        )
        assistant_cards.draw(parts, assistant_session.cards())


main()
