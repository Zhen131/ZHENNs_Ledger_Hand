"""这个文件是 Assistant 页测试共用的帮手：假装打开页面，账本用假账本。

`open_assistant` 用测试造的零件把入口 `src/ledger_hand/ui/app.py` 跑一遍，再切到 Assistant 页。
零件里的模型一般是 `RoutedModel`，账本是 `FakeLedger`。
小账（手自己存买卖的文件）是会数调用次数的 `CountingBook`。
时钟和时区用编出来的那本账本的固定时刻和时区。控件只靠键找。
同一个文件里还有几个从页面上读文字、表格行、说明和红字的小函数。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from streamlit.testing.v1 import AppTest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.book import EarlierSave, ExportMark, Listing, PassageSave
from ledger_hand.flows.recording import tuning_from
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.flows.uploading import VisionModelCheck
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ModelPort
from ledger_hand.settings import ModelSettings
from ledger_hand.ui.assistant_cards import card_key
from ledger_hand.ui.assistant_view import exchange_key
from ledger_hand.ui.session import PARTS_KEY
from ledger_hand.wiring import Parts
from tests.fakes.memory_store import MemoryStore
from tests.ui.app_harness import APP_FILE

# 这是页面自己的常量，不能从页面里导入，因为一导入页面就会画出来。
INPUT_KEY = "assistant_chat_input"


class CountingBook:
    """这个类是放在内存里的小账，每被调用一次就按方法名记一笔。"""

    def __init__(self) -> None:
        self.inner = MemoryStore()
        self.calls: list[str] = []

    def save(self, passage: PassageSave) -> Any:
        """这个方法记下一次调用，再交给内存里的小账存。"""
        self.calls.append("save")
        return self.inner.save(passage)

    def earlier_saves(self, fingerprint: str) -> tuple[EarlierSave, ...]:
        """这个方法记下一次调用，再问内存里的小账以前存过没有。"""
        self.calls.append("earlier_saves")
        return self.inner.earlier_saves(fingerprint)

    def trades(self, listing: Listing) -> Any:
        """这个方法记下一次调用，再向内存里的小账要买卖。"""
        self.calls.append("trades")
        return self.inner.trades(listing)

    def mark_exported(self, mark: ExportMark) -> None:
        """这个方法记下一次调用，再让内存里的小账标上已导出。"""
        self.calls.append("mark_exported")
        self.inner.mark_exported(mark)

    def confirmed_coins(self) -> Any:
        """这个方法记下一次调用，再问内存里的小账确认过哪些币。"""
        self.calls.append("confirmed_coins")
        return self.inner.confirmed_coins()


def open_assistant(
    model: ModelPort,
    *,
    ledger: FakeLedger | None = None,
    kind: LedgerKind | None = LedgerKind.DEMO,
    settings: ModelSettings | None = None,
    book: CountingBook | None = None,
    vision_model: ModelPort | None = None,
    check: VisionModelCheck | None = None,
    steps: int = 6,
) -> AppTest:
    """这个函数用测试造的零件把程序跑一遍，再切到 Assistant 页，交回这个页面。"""
    chosen = ModelSettings() if settings is None else settings
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[PARTS_KEY] = Parts(
        model=model,
        tuning=tuning_from(chosen),
        book=book if book is not None else CountingBook(),  # type: ignore[arg-type]
        assets=BUILT_IN_ASSETS,
        clock=lambda: INVENTED_NOW,
        zone=INVENTED_ZONE,
        settings=chosen,
        vision_model=vision_model,
        vision_check=check,
        ledger=ledger,
        ledger_kind=kind if ledger is not None else None,
        assistant_steps=steps,
    )
    page.run()
    return to_assistant(page)


def to_assistant(page: AppTest) -> AppTest:
    """这个函数把已经打开的页面切到 Assistant 页。"""
    return page.switch_page("assistant_page.py").run()


def say_on_page(page: AppTest, text: str) -> AppTest:
    """这个函数在 Assistant 页的聊天框里输入 `text` 并发送。"""
    return page.chat_input(key=INPUT_KEY).set_value(text).run()


def texts_of(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那块区域里画出的每段普通文字，按画的顺序。"""
    return [str(text.value) for text in page.container(key=key).text]


def captions(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那块区域里的每条小字说明，按画的顺序。"""
    return [str(caption.value) for caption in page.container(key=key).caption]


def errors(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那块区域里的每条红色报错，按画的顺序。"""
    return [str(error.value) for error in page.container(key=key).error]


def replies(page: AppTest, number: int) -> list[str]:
    """这个函数读出第 `number` 轮问答里回话的每段普通文字，回话本身排第一。"""
    return texts_of(page, exchange_key(number))


def rows_of(page: AppTest, key: str) -> list[dict[str, str]]:
    """这个函数读出键为 `key` 的那块区域里那张表的每一行，格子都转成文字。"""
    frame = page.container(key=key).dataframe[0].value
    return [
        {str(name): str(value) for name, value in row.items()}
        for row in frame.to_dict(orient="records")
    ]


def card_text(page: AppTest, proposal: str) -> Sequence[str]:
    """这个函数读出提议 `proposal` 的那张卡片里的每段普通文字。"""
    return texts_of(page, card_key(proposal))
