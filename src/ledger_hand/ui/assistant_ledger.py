"""这个文件管助手页连的是哪本账本，以及所有标签页共用的那一条助手链接。

每个浏览器标签页自己选连哪本（``assistant_session.ledger_choice``）。
新标签页从零件的 ``first_ledger`` 开始，没特别设置就是演示账本。

- 演示账本：虚构的、放在内存里的小账，由零件拿着。
- 人自己的账本页：通过账本的助手链接连。
  它的接口是固定的，所以整个程序只有一条链接，由一个 ``LinkKeeper`` 管。

为什么 keeper 用 ``st.cache_resource``，不用全局变量：
改了代码 Streamlit 会重新加载，全局变量就丢了。
旧链接还占着接口，新的就起不来（出处 68B3 第二部分第 2 条）。
所有标签页看到同一个 keeper，一个标签页点 Stop，大家都停。
令牌从不存进会话，每次显示都向 keeper 要。
"""

from __future__ import annotations

from dataclasses import replace

import streamlit as st

from ledger_hand import wiring
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.link_keeper import LinkKeeper, LinkState
from ledger_hand.settings import AssistantLedger
from ledger_hand.ui import assistant_session, session
from ledger_hand.ui.assistant_link_words import SWITCHED
from ledger_hand.ui.session import ASSISTANT_SPOT
from ledger_hand.wiring import NoLink, Parts

# 测试把自己的 keeper 放在这里，代替整个进程共用的那个。
KEEPER_KEY = "ledger_hand.assistant.link_keeper"

_LEDGER_NAMES = {
    AssistantLedger.DEMO: "the demo ledger",
    AssistantLedger.PAGE: "your ledger page",
}


@st.cache_resource(show_spinner=False)
def _shared_keeper() -> LinkKeeper | NoLink:
    """这个函数给出程序里唯一那条链接的 keeper，整个进程只建一次。"""
    return wiring.link_keeper()


def keeper() -> LinkKeeper | NoLink:
    """这个函数给出所有标签页共用的 keeper，或者说为什么没有；测试放了自己的就用它的。"""
    given = assistant_session.value(KEEPER_KEY)
    if isinstance(given, (LinkKeeper, NoLink)):
        return given
    return _shared_keeper()


def choice(parts: Parts) -> AssistantLedger:
    """这个函数给出这个标签页连的是哪本账本。"""
    return assistant_session.ledger_choice(parts.first_ledger)


def parts_now(parts: Parts | None = None) -> Parts:
    """这个函数给出带着这个标签页所连账本的 ``parts``；传 ``None`` 就用留着的那份。"""
    kept = session.parts() if parts is None else parts
    if choice(kept) is not AssistantLedger.PAGE:
        return kept
    found = keeper()
    if isinstance(found, NoLink):
        return replace(kept, ledger=None, ledger_kind=LedgerKind.PAGE)
    return replace(kept, ledger=found.plug(kept.settings.model), ledger_kind=LedgerKind.PAGE)


def link_state() -> LinkState | None:
    """这个函数给出共用链接现在的状态；根本不可能有链接时是 ``None``。"""
    found = keeper()
    return None if isinstance(found, NoLink) else found.state()


def page_connected(parts: Parts) -> bool:
    """这个函数问 ``parts`` 连的是演示账本，还是已经连上的账本页。"""
    if parts.ledger_kind is not LedgerKind.PAGE:
        return True
    return link_state() is LinkState.CONNECTED


def switch(key: str) -> None:
    """这个函数采用 ``key`` 下选的账本：改连那本，并清掉这个标签页的聊天。"""
    chosen = assistant_session.value(key)
    parts = session.parts()
    if not isinstance(chosen, AssistantLedger) or chosen is choice(parts):
        return
    assistant_session.keep_ledger_choice(chosen)
    assistant_session.new_chat()
    session.keep_reading(None, ASSISTANT_SPOT)
    assistant_session.add_exchange(note=SWITCHED.format(ledger=_LEDGER_NAMES[chosen]))


def start() -> None:
    """这个函数启动共用链接，已经在跑就不动；启动失败时把原因留在这个标签页。"""
    found = keeper()
    if isinstance(found, NoLink):
        return
    assistant_session.hide_token()
    assistant_session.keep_start_failure(found.start())


def stop() -> None:
    """这个函数停掉共用链接，所有标签页都停。"""
    found = keeper()
    assistant_session.hide_token()
    assistant_session.keep_start_failure(None)
    if not isinstance(found, NoLink):
        found.stop()


def show_token() -> None:
    """这个函数在这个标签页显示令牌。"""
    assistant_session.show_token()


def hide_token() -> None:
    """这个函数在这个标签页不再显示令牌。"""
    assistant_session.hide_token()
