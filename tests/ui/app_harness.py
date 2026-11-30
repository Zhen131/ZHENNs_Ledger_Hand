"""这个文件是界面测试共用的帮手。它造出一个假装打开的页面，再给几个在页面上操作的小函数。

它用 Streamlit 自带的测试运行器，在程序里「假装打开」`src/ledger_hand/ui/app.py`。
打开前先把测试交进来的假模型和小账、固定的时钟和时区放进页面要找的地方。
小账是手自己存在本机的那份买卖记录（代码里叫 `book`）。
这样页面不用真的模型。控件只靠键（key）找，不靠在页面上的位置找。
这个文件自己不含测试。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Button

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.progress import DEFAULT_TUNING
from ledger_hand.ports import ModelPort, StoragePort
from ledger_hand.wiring import Parts

APP_FILE = Path(__file__).resolve().parents[2] / "src" / "ledger_hand" / "ui" / "app.py"
ZONE = "Europe/Budapest"
# 编的一个晚上（2026-10-07 21:00，布达佩斯时间），这样「yesterday」和「昨天」都落在过去。
NOW = datetime(2026, 10, 7, 21, 0, tzinfo=ZoneInfo(ZONE))

PARTS_KEY = "ledger_hand.parts"
INPUT_KEY = "chat_input"
TABLE_KEY = "preview_table"
SAVE_KEY = "save_button"
DISCARD_KEY = "discard_all_button"


def dont_save_key(number: int) -> str:
    """这个函数造出表里第 `number` 笔买卖下面「Don't save #N」按钮的键。"""
    return f"dont_save_trade_{number}"


def open_page(model: ModelPort, book: StoragePort) -> AppTest:
    """这个函数造出一个打开过的页面：用测试交进来的假模型和小账，停在 Record 页。"""
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = Parts(
        model=model,
        tuning=DEFAULT_TUNING,
        book=book,
        assets=BUILT_IN_ASSETS,
        clock=lambda: NOW,
        zone=ZONE,
    )
    return page.run().switch_page("record_page.py").run()


def send(page: AppTest, text: str) -> AppTest:
    """这个函数在 Record 页的聊天框里输入 `text` 并发送，交回重跑后的页面。"""
    return page.chat_input(key=INPUT_KEY).set_value(text).run()


def button(page: AppTest, key: str) -> Button:
    """这个函数按键找出页面上的一个按钮，不点它。"""
    return page.button(key=key)


def press(page: AppTest, key: str) -> AppTest:
    """这个函数点一下键为 `key` 的按钮，交回重跑后的页面。"""
    return page.button(key=key).click().run()


def table(page: AppTest) -> list[dict[str, str]]:
    """这个函数读出 Record 页「What will be recorded」表的每一行，每个格子都转成文字。"""
    frame = page.container(key=TABLE_KEY).dataframe[0].value
    return [
        {str(name): str(value) for name, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def column_names(page: AppTest) -> list[str]:
    """这个函数读出 Record 页那张表的列名，按从左到右的顺序。"""
    return [str(name) for name in page.container(key=TABLE_KEY).dataframe[0].value.columns]


def said(page: AppTest) -> list[tuple[str, str]]:
    """这个函数读出聊天里的每条消息，按顺序，每条是（说话的人，话）。"""
    return [
        (message.name, "\n".join(text.value for text in message.text))
        for message in page.chat_message
    ]


def program_said(page: AppTest) -> list[str]:
    """这个函数读出聊天里程序说的话，按顺序。"""
    return [text for name, text in said(page) if name == "assistant"]
