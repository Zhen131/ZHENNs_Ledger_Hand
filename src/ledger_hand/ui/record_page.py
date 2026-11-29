"""这个文件是记账页 Record：左边聊天和截图区，右边是表、Save 和 Export。

人每发消息、传文件、点按钮，Streamlit 都通过入口 ``app.py`` 从头跑这个文件。
发的、传的、点的，在这之前已经交给流程处理了（``turns``）。
所以这个页面只画留下来的东西（``session``）。
截图区在聊天框下面（``screenshot_panel``）。

用云端插头时，顶上有一行常驻提醒：每一段打的话都会送到那家服务（``cloud_notice``）。
程序的零件建不起来时，页面只说为什么，别的都不画；设置页仍然能打开。
建不起来有两种：某项设置被拒，或机器时区没有程序认得的名字。

这个文件不管表怎么画，那是 ``preview`` 的事。
没有特别的决定。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.ui import (
    chat,
    cloud_notice,
    export_panel,
    preview,
    sayings,
    screenshot_panel,
    session,
)
from ledger_hand.ui.cloud_notice import RECORD_NOTICE_KEY
from ledger_hand.wiring import AssemblyError

# 标题下的一行说明，说这一页干什么（2026-11-29，产品负责人要求每页都有）。
PAGE_ABOUT = (
    "Type a few words or upload a screenshot. The program asks for what is missing. "
    "You save the trades, then export them as a file."
)


def main() -> None:
    """这个函数画整个记账页。"""
    st.markdown(PAGE_ABOUT)
    try:
        parts = session.parts()
    except AssemblyError as error:
        st.error(sayings.assembly_failed(error))
        return
    cloud_notice.draw(cloud_notice.record_words(parts.settings), RECORD_NOTICE_KEY)
    talk, table = st.columns([1, 2], gap="large")
    with talk:
        chat.draw()
        screenshot_panel.draw(parts)
    with table:
        st.subheader("What will be recorded")
        preview.draw(session.progress())
        export_panel.draw(parts)


main()
