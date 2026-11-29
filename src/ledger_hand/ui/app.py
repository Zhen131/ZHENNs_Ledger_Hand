"""这个文件是 Streamlit 运行的入口：画标题，挂三个页面 Record、Settings、Assistant。

运行方式：``streamlit run src/ledger_hand/ui/app.py``，要在仓库顶层运行。
这样 Streamlit 才找得到 ``.streamlit/config.toml``。
那里写了：不发使用统计、只对本机开放、终端不提问、没有开发者菜单。
然后打开 http://127.0.0.1:8501。

人每发一条消息或点一次按钮，Streamlit 都从头跑一遍这个文件。
这个文件只给三个页面起名、显示选中的那个。
默认是 Record，Settings 在 ``/settings``，Assistant 在 ``/assistant``。
具体怎么画，交给 ``record_page.py``、``settings_page.py`` 和 ``assistant_page.py``。
没有特别的决定。
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

TITLE = "Ledger Hand"
RECORD_PAGE = Path(__file__).resolve().with_name("record_page.py")
SETTINGS_PAGE = Path(__file__).resolve().with_name("settings_page.py")
ASSISTANT_PAGE = Path(__file__).resolve().with_name("assistant_page.py")


def main() -> None:
    """这个函数给页面起名，画标题和选中的那个页面。"""
    st.set_page_config(page_title=TITLE, layout="wide")
    chosen = st.navigation(
        [
            st.Page(RECORD_PAGE, title="Record", default=True),
            st.Page(SETTINGS_PAGE, title="Settings", url_path="settings"),
            st.Page(ASSISTANT_PAGE, title="Assistant", url_path="assistant"),
        ],
        position="top",
    )
    st.title(TITLE)
    chosen.run()


main()
