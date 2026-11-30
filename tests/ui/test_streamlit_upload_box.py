"""这个文件测上传框在 Streamlit 的测试运行器里的行为，Record 页的截图区靠这几点。

用一个只有上传框的小页面。放进去的文件，到了框选中文件后要叫的函数里，字节不变。
换一个新的键再画，框就是空的，页面就是这样在每个文件后清空上传框的。
灰着的框不能再放文件。
它存在是为了防 Streamlit 升级后这些行为变了，截图区悄悄出错。字节是编的。
"""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.errors import AppTestError

BYTES = b"\x89PNG\r\n\x1a\n" + b"invented" * 5


def page() -> None:
    """这个函数是一个只有上传框的小页面，由测试运行器当程序来跑。

    文件放进来后，框要叫的函数 `took` 把字节记进 `read`，并换一个新键重画框。
    `off` 为真时框是灰的。
    """
    import streamlit as st

    def took() -> None:
        key = f"box_{st.session_state.get('round', 0)}"
        st.session_state["read"] = st.session_state[key].getvalue()
        st.session_state["round"] = st.session_state.get("round", 0) + 1

    key = f"box_{st.session_state.get('round', 0)}"
    st.file_uploader("A file", key=key, on_change=took, disabled=st.session_state.get("off", False))


def test_the_callback_reads_the_bytes_and_a_new_key_gives_an_empty_box() -> None:
    """放一个 PNG 进上传框后，`took` 读到的字节和放进去的一样，页面上换成了新键的空框。"""
    at = AppTest.from_function(page, default_timeout=30).run()

    at = at.file_uploader(key="box_0").set_value(("a.png", BYTES, "image/png")).run()

    assert not at.exception
    assert at.session_state["read"] == BYTES
    assert [box.key for box in at.file_uploader] == ["box_1"]
    assert at.file_uploader(key="box_1").value is None


def test_a_box_greyed_out_cannot_be_handed_a_file() -> None:
    """上传框是灰的时，往里放文件，测试运行器报 `AppTestError`。"""
    at = AppTest.from_function(page, default_timeout=30)
    at.session_state["off"] = True
    at = at.run()

    box = at.file_uploader(key="box_0")
    assert box.disabled
    with pytest.raises(AppTestError):
        box.set_value(("a.png", BYTES, "image/png"))
