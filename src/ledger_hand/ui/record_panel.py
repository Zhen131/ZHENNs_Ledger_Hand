"""这个文件管设置页上讲助手记录的那一块：文件在哪、里面是什么、怎么清掉。

这一块画在设置页其余部分下面，零件建好了才画。
它说记录是哪个文件，是纯文本，存着人对助手说的原话和数字。
它还说记录只留在这台电脑上，现在有几条。
文件读不了时，说读不了和原因（``assistant_record_words``）。读文件不会改任何东西。

清除要按两次：先点 "Clear the assistant's record" 会问一句，再点 "Yes, delete the record" 才删文件。
点 "Keep it" 就不再问。程序读不了的文件也能清，这时问的话会说：删了就没了。
这一块不用错误框：这里的事都不会让程序停下来。

这个文件不管记录怎么读写，那是 ``assistant_record`` 的事。
没有特别的决定。
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from ledger_hand.flows.assistant_record import (
    Cleared,
    RecordRead,
    Unreadable,
    clear_record,
    read_record,
)
from ledger_hand.settings import DataPlaces
from ledger_hand.ui.assistant_record_words import PLAIN_TEXT, count_words

RECORD_KEY = "settings_assistant_record"
CLEAR_KEY = "settings_record_clear"
CONFIRM_KEY = "settings_record_confirm"
KEEP_KEY = "settings_record_keep"
_ASKING_KEY = "ledger_hand.settings.record_clear_asked"
_DONE_KEY = "ledger_hand.settings.record_clear_done"


def draw(places: DataPlaces | None) -> None:
    """这个函数画 ``places`` 指的那个助手记录的一块；没有数据文件夹就说没有记录。"""
    with st.container(key=RECORD_KEY):
        st.subheader("The assistant's record")
        if places is None:
            st.text(
                "None: these parts were handed in without a data folder, so the assistant "
                "keeps no record."
            )
            return
        place = places.assistant_record
        st.text(f"File: {place}")
        st.caption(PLAIN_TEXT)
        read = read_record(place)
        st.text(count_words(read))
        done = st.session_state.pop(_DONE_KEY, None)
        if done is not None:
            st.text(str(done))
        _clearing(place, read)


def _clearing(place: Path, read: RecordRead | Unreadable) -> None:
    there = isinstance(read, Unreadable) or bool(read.entries) or read.cut_line
    if not st.session_state.get(_ASKING_KEY, False):
        st.button(
            "Clear the assistant's record",
            key=CLEAR_KEY,
            on_click=_ask,
            disabled=not there,
            help="Asks first; nothing is deleted by this press.",
        )
        return
    question = f"Delete {place}? It cannot be undone."
    if isinstance(read, Unreadable):
        question += " This version of the program cannot read this file; once deleted it is gone."
    st.text(question)
    with st.container(horizontal=True):
        st.button("Yes, delete the record", key=CONFIRM_KEY, on_click=_clear, args=(place,))
        st.button("Keep it", key=KEEP_KEY, on_click=_keep)


def _ask() -> None:
    st.session_state[_ASKING_KEY] = True


def _keep() -> None:
    st.session_state[_ASKING_KEY] = False


def _clear(place: Path) -> None:
    st.session_state[_ASKING_KEY] = False
    try:
        cleared = clear_record(place)
    except OSError as error:
        st.session_state[_DONE_KEY] = (
            f"Not cleared: the record file could not be deleted ({error})."
        )
        return
    if cleared is Cleared.DELETED:
        st.session_state[_DONE_KEY] = "Cleared: the record file was deleted."
    else:
        st.session_state[_DONE_KEY] = "Nothing to clear: there was no record file."
