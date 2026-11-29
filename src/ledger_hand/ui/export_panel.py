"""这个文件管 Export 按钮、按钮旁常驻的红字警告，和上一次导出的结果。

点 Export 会把还没导出的已保存买卖写进导出文件夹里的一个新文件，并标记为已导出。
页面接着说文件在哪、里面有几笔，或者说没有新东西，或者说为什么没写、没标。
按钮旁边永远用红字提醒：这个文件现在不能导入账本。
因为账本的导入会用文件里的内容替换整本账本。

这个文件不管导出文件怎么写，那是 ``turns.export_saved`` 往下的事。
没有特别的决定。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.ui import notes, session, turns
from ledger_hand.ui.session import Place
from ledger_hand.wiring import Parts

EXPORT_KEY = "export_button"
WARNING_KEY = "export_warning"
RESULT_KEY = "export_result"
WARNING = (
    "Do not import this file into the ledger yet: the ledger's import replaces the whole "
    "ledger with what the file holds, which would leave it with these trades only."
)


def draw(parts: Parts) -> None:
    """这个函数画 Export 按钮、旁边的警告和上一次导出的结果。"""
    st.subheader("Export")
    st.button(
        "Export",
        key=EXPORT_KEY,
        disabled=parts.places is None,
        on_click=turns.export_saved,
        help="Writes the saved trades not exported yet into a new file and marks them.",
    )
    with st.container(key=WARNING_KEY):
        st.markdown(f":red[{WARNING}]")
    notes.draw(session.note(Place.EXPORT), RESULT_KEY)
