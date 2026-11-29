"""这个文件管显示一条提示：点 Export 或在设置页操作后，最后一句话按语气显示。

做成了显示成功框，没什么可做显示信息框，失败显示错误框。
提示里有路径、设置名、原样输入的值，而 Streamlit 会把这些框里的字当 Markdown 画。
所以每个 Markdown 认得的字符都先转义，让话原样出来。
提示的每一行单独一行；缩进的行是好几条原因里的一条，显示成一个小点。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.ui.session import Note, Tone

_SHOW = {Tone.DONE: st.success, Tone.NOTHING: st.info, Tone.FAILED: st.error}
# Markdown 和 Streamlit 自己加的写法，会在一行里起作用的字符。
_ACTIVE = frozenset("\\`*_[]<>#$~|:")


def draw(note: Note | None, key: str) -> None:
    """这个函数把 ``note`` 画在 ``key`` 名下的容器里，没有提示就什么都不画。"""
    if note is None:
        return
    with st.container(key=key):
        _SHOW[note.tone](as_markdown(note.text))


def as_markdown(text: str) -> str:
    """这个函数把 ``text`` 转成 Markdown，让每个字原样显示、一行一行排好。"""
    return "  \n".join(_line(line) for line in text.split("\n"))


def _line(line: str) -> str:
    escaped = "".join(f"\\{character}" if character in _ACTIVE else character for character in line)
    if line[:1].isspace():
        return f"• {escaped.lstrip()}"
    return escaped
