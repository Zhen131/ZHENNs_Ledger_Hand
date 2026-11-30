"""这个文件是截图那块界面测试共用的帮手：带识图模型的页面，和往上传框里放文件。

`open_with_vision` 像 `app_harness` 和 `page_harness` 一样假装打开页面。
零件由测试造：模型、小账、固定的时钟和时区、指定的设置，还有识图模型。
小账是手自己存在本机的那份买卖记录（代码里叫 `book`）。
识图模型旁边是 `Check`，它假装去问服务器有没有这个模型。
`upload` 往页面上唯一的上传框里放一个文件，文件的名字、内容和类型由测试给。
内容都在内存里造，不读真文件。上传框每清空一次键就换一个，所以要按 `upload_key` 找。
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import FileUploader

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.uploading import VisionModelPresence
from ledger_hand.ports import ModelError, ModelPort, StoragePort
from ledger_hand.settings import DataPlaces, ModelSettings
from ledger_hand.ui.screenshot_panel import NOTE_KEY, READ_KEY, upload_key
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.wiring import Parts
from tests.ui.app_harness import APP_FILE, NOW, ZONE

# 图片只靠开头几个字节认，程序检查时也只看这几个；后面的内容是编的。
PNG = b"\x89PNG\r\n\x1a\n" + b"invented picture bytes " * 4
JPEG = b"\xff\xd8\xff\xe0" + b"invented picture bytes " * 4
# 上传框的轮数，比任何一条测试用到的都多。
_ROUNDS = 64


class Check:
    """这个类假装去问服务器有没有识图模型，并数一共问了几次。"""

    def __init__(self, answer: VisionModelPresence | ModelError = VisionModelPresence.PRESENT):
        self.answer = answer
        self.asked = 0

    def __call__(self) -> VisionModelPresence:
        self.asked += 1
        if isinstance(self.answer, ModelError):
            raise self.answer
        return self.answer


def open_with_vision(
    model: ModelPort,
    book: StoragePort,
    *,
    vision_model: ModelPort | None,
    check: Check | None,
    settings: ModelSettings | None = None,
    data: Path | None = None,
) -> AppTest:
    """这个函数造出一个打开过的页面：用测试造的零件，包括识图模型和它的检查，停在 Record 页。"""
    chosen = ModelSettings() if settings is None else settings
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = Parts(
        model=model,
        tuning=tuning_from(chosen),
        book=book,
        assets=BUILT_IN_ASSETS,
        clock=lambda: NOW,
        zone=ZONE,
        settings=chosen,
        places=None if data is None else DataPlaces(data),
        vision_model=vision_model,
        vision_check=check,
    )
    return page.run().switch_page("record_page.py").run()


def upload_box(page: AppTest) -> FileUploader:
    """这个函数按键找出页面上唯一的上传框。"""
    keys = {upload_key(number) for number in range(_ROUNDS)}
    (box,) = [box for box in page.file_uploader if box.key in keys]
    return box


def upload(page: AppTest, data: bytes, name: str = "order.png", kind: str = "image/png") -> AppTest:
    """这个函数往上传框里放一个文件：名字 `name`、内容 `data`，类型是浏览器会给的那种。"""
    return upload_box(page).set_value((name, data, kind)).run()


def boxes(page: AppTest) -> tuple[str | None, str | None]:
    """这个函数读出两个框里现在的文字：「Text read off the screenshot」框和「Note」框。"""
    return page.text_area(key=READ_KEY).value, page.text_area(key=NOTE_KEY).value


def fill(page: AppTest, read: str | None = None, note: str | None = None) -> AppTest:
    """这个函数往「Text read off the screenshot」框和「Note」框里输入文字，还没重跑。

    给 `None` 的那个框保持原样。
    """
    if read is not None:
        page.text_area(key=READ_KEY).input(read)
    if note is not None:
        page.text_area(key=NOTE_KEY).input(note)
    return page
