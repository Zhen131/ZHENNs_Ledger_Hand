"""这个文件管记账页的截图区：上传框，和念完截图后出现的两个文本框。

人可以在聊天框下面传一张订单截图，代替打字，一次一个文件。
念截图的模型念完后（``turns.take_screenshot``），出现两个能改的框。
一个是从截图上念出来的字，原样放着；一个是空的备注，写屏幕上没有的东西。
点 Continue，两个框合成一段话，接着像打出来的一样往下走；点 Drop the screenshot 就丢掉。

没有买卖在记录、也没有念好的截图在等时，上传框才能用，否则变灰。
上传框不限文件种类，也不给 Streamlit 设自己的大小上限，让程序自己的检查来说话。
本机插头但没有念截图的模型（只有测试会这样交零件）时，不画截图区。
助手页也用这个文件（``draw_panel``），两页各用自己的键。
两页也各自存截图的地方（``session.Spot``），从不共用一张截图。
没有特别的决定。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import streamlit as st

from ledger_hand.settings import ModelSettings, Plug, Variable
from ledger_hand.ui import session, turns
from ledger_hand.ui.session import RECORD_SPOT, Box, Spot
from ledger_hand.wiring import Parts

READ_KEY = "screenshot_read"
NOTE_KEY = "screenshot_note"
CONTINUE_KEY = "screenshot_continue"
DROP_KEY = "screenshot_drop"
_UPLOAD_KEY = "screenshot_upload_{round}"
_NOTE_EXAMPLE = "For example: fee 0.2 USDT, bought on OKX"


@dataclass(frozen=True, kw_only=True)
class Panel:
    """某一页的截图区：它把截图存在哪、用哪些键、点按钮时做什么。

    ``upload`` 是上传框的键，里面带 ``{round}``。
    ``take`` 收上传框的键和两个文本框的键；``keep`` 收一个框和它的键。
    ``go_on`` 和 ``drop`` 收两个文本框的键。
    """

    spot: Spot
    read: str
    note: str
    go_on_key: str
    drop_key: str
    upload: str
    note_example: str
    take: Callable[[str, str, str], None]
    keep: Callable[[Box, str], None]
    go_on: Callable[[str, str], None]
    drop: Callable[[str, str], None]


_RECORD_PANEL = Panel(
    spot=RECORD_SPOT,
    read=READ_KEY,
    note=NOTE_KEY,
    go_on_key=CONTINUE_KEY,
    drop_key=DROP_KEY,
    upload=_UPLOAD_KEY,
    note_example=_NOTE_EXAMPLE,
    take=turns.take_screenshot,
    keep=turns.keep_box,
    go_on=turns.continue_screenshot,
    drop=turns.drop_screenshot,
)


def upload_key(round_number: int) -> str:
    """这个函数给出第 ``round_number`` 轮（从 0 数）上传框的键。"""
    return _UPLOAD_KEY.format(round=round_number)


def draw(parts: Parts) -> None:
    """这个函数画记账页的上传框；有念好的截图在等时，再画两个文本框和两个按钮。"""
    draw_panel(parts, _RECORD_PANEL, busy=session.progress() is not None)


def draw_panel(parts: Parts, panel: Panel, *, busy: bool) -> None:
    """这个函数画 ``panel`` 的上传框（``busy`` 时变灰），和念好等着的截图。"""
    if parts.vision_model is None and parts.settings.plug is Plug.LOCAL:
        return
    key = panel.upload.format(round=session.upload_round(panel.spot))
    waiting = session.reading(panel.spot) is not None
    st.file_uploader(
        "Or record from a screenshot of an order (PNG or JPEG)",
        key=key,
        on_change=panel.take,
        args=(key, panel.read, panel.note),
        disabled=busy or waiting,
        help=_upload_help(parts.settings),
    )
    if not waiting:
        return
    # 文本框的内容以 session 里存的为准，框自己的键只是显示它。
    # 这样切去设置页再回来，框里的字还在。
    session.offer(panel.read, session.box_text(Box.READ, panel.spot))
    session.offer(panel.note, session.box_text(Box.NOTE, panel.spot))
    st.text_area(
        "Text read off the screenshot",
        key=panel.read,
        on_change=panel.keep,
        args=(Box.READ, panel.read),
        help="As the vision model read it. Put right what is wrong before you press Continue.",
    )
    st.text_area(
        "Note",
        key=panel.note,
        on_change=panel.keep,
        args=(Box.NOTE, panel.note),
        placeholder=panel.note_example,
        help="What the screen leaves out, such as a fee or the platform; recorded after the text.",
    )
    with st.container(horizontal=True):
        st.button(
            "Continue",
            key=panel.go_on_key,
            type="primary",
            on_click=panel.go_on,
            args=(panel.read, panel.note),
            help="Records the text read and the note as one passage, as if typed.",
        )
        st.button(
            "Drop the screenshot",
            key=panel.drop_key,
            on_click=panel.drop,
            args=(panel.read, panel.note),
            help="Drops what was read; nothing is recorded.",
        )


def _upload_help(settings: ModelSettings) -> str:
    return (
        f"The vision model, {settings.vision_model}, reads the order on it out as text, which "
        "you check and change before anything is recorded; reading can take a minute. One "
        f"file at a time, a PNG or a JPEG of at most {settings.screenshot_max_mb} MB "
        f"({Variable.SCREENSHOT_MAX_MB.value}). Read through the local plug only."
    )
