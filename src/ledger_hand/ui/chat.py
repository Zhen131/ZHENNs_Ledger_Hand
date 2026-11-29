"""这个文件管聊天区：到现在为止所有的消息，加一个输入框。

输入框在没有买卖正在记录时收一段新话，有追问等着时收答案。
这句话算新话还是答案，由 ``turns`` 看流程的进度来定，这个文件不管。
人打的字原样显示，程序的话照 ``sayings`` 给的写，都按纯文本，不当 Markdown。
聊天记录只活到浏览器标签页关掉，不写到磁盘上。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.ui import session, turns

INPUT_KEY = "chat_input"
LOG_KEY = "chat_log"
_EXAMPLE = "Type a trade, for example: Bought 0.02 BTC at 94,900 yesterday"


def draw() -> None:
    """这个函数画出到现在的聊天记录和下面的输入框。"""
    with st.container(height=560, key=LOG_KEY, autoscroll=True):
        lines = session.chat()
        if not lines:
            st.caption(f"{_EXAMPLE}.")
        for line in lines:
            with st.chat_message(line.speaker.value):
                st.text(line.text)
    st.chat_input(
        "Type a trade, or answer the question",
        key=INPUT_KEY,
        on_submit=turns.take_typed,
        args=(INPUT_KEY,),
    )
