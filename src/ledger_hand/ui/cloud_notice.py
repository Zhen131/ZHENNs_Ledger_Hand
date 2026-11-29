"""这个文件管助手页和记账页顶上那一行云端提醒，只在用云端插头时出现。

用 cloud 或 deepseek 插头时，打的字会离开这台机器。
助手页上，助手在账本里查到的东西也会一起送出去。
这是选云端模型的代价，所以页面上常驻一行话说清。
这一行写明哪家服务、话送到哪个地址、用哪个模型。
地址取实际生效的那个，也就是设置建好之后的。
用本机插头就没有这一行，页面和以前一样。

记账页不读账本，所以它那一行只说打的字会送出去。
没有特别的决定。
"""

from __future__ import annotations

import streamlit as st

from ledger_hand.settings import SERVICES, ModelSettings, Plug

ASSISTANT_NOTICE_KEY = "assistant_cloud_notice"
RECORD_NOTICE_KEY = "record_cloud_notice"


def _model(settings: ModelSettings) -> str:
    service = SERVICES.get(settings.plug)
    name = "a cloud service" if service is None else service.name
    return f"Model: {name} ({settings.base_url}), {settings.model}."


def assistant_words(settings: ModelSettings) -> str | None:
    """这个函数给出助手页那一行提醒；用本机插头时返回 ``None``。"""
    if settings.plug is Plug.LOCAL:
        return None
    return (
        f"{_model(settings)} Everything you say here, and what the assistant looks up in your "
        f"ledger (holdings, trades, cash balances), is sent to {settings.base_url}."
    )


def record_words(settings: ModelSettings) -> str | None:
    """这个函数给出记账页那一行提醒；用本机插头时返回 ``None``。"""
    if settings.plug is Plug.LOCAL:
        return None
    return f"{_model(settings)} Every passage you type here is sent to {settings.base_url}."


def draw(words: str | None, key: str) -> None:
    """这个函数把 ``words`` 画成顶上常驻的警告框，没有话就什么都不画。"""
    if words is None:
        return
    with st.container(key=key):
        st.warning(words)
