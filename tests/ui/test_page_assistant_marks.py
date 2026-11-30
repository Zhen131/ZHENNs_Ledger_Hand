"""这个文件测 Assistant 页给每笔发出的买卖画的卡片，以及管它的那项设置。

页面用演示账本（「现在」是演示账本的固定时刻）和假模型。
成交价离市场价太远的那句话，卡片上成交价用红字标「SUSPICIOUS:」并写原因。
成交金额写程序算出来的。
卡片上没有能改这笔买卖的东西；原因按原样显示，里面带什么符号都一样。
成交价差距的设置被拒时，只有 Assistant 页停下。
用到的话和数字都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from streamlit.testing.v1 import AppTest

from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.marks import Field, FieldMark, MarkKind, TradeMarks
from ledger_hand.core.price_check import PriceCheck, PriceVerdict
from ledger_hand.core.trade import Side
from ledger_hand.flows import recording
from ledger_hand.flows.progress import Progress
from ledger_hand.flows.recorded import MarkedTrade, Recorded, RecordEnding
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_TRADES, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from ledger_hand.settings import PRICE_GAP_TIMES_VARIABLE
from ledger_hand.ui.assistant_cards import save_key
from ledger_hand.ui.assistant_trade_cards import (
    NOT_CHECKED,
    TAGS,
    card_key,
    cell_key,
)
from ledger_hand.ui.assistant_view import exchange_key
from ledger_hand.ui.session import BUILDER_KEY
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.ui.app_harness import APP_FILE
from tests.ui.assistant_harness import open_assistant, say_on_page, texts_of, to_assistant
from tests.ui.test_page_assistant_settings import ScriptedBuilds

SUSPICIOUS_TAG = TAGS[MarkKind.SUSPICIOUS]
RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
FOURTH = "今天上午11点在币安0.01个BTC 花了950U，手续费0"
FOURTH_ROW = row(
    side="buy",
    coin="BTC",
    quantity="0.01个BTC",
    price="950U",
    fee="0",
    time="今天上午11点",
    platform="币安",
)


def said_on_page(words: str, cells: dict[str, str], ledger: FakeLedger) -> AppTest:
    """这个函数在 Assistant 页发 `words`，假模型把它读成 `cells` 那一行，交回发完后的页面。"""
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", cells["coin"]))],
        extraction=[table(cells)],
    )
    return say_on_page(open_assistant(model, ledger=ledger), words)


def markdown_of(page: AppTest, key: str) -> list[str]:
    """这个函数读出键为 `key` 的那块区域里每段 Markdown 的原文。"""
    return [str(one.value) for one in page.container(key=key).markdown]


def test_the_fourth_sentence_shows_the_price_suspicious_and_the_total_worked_out() -> None:
    """说花 950U 买 0.01 个 BTC、手续费 0，成交价那一格写「Price: 950 USDT」，带红色可疑标记。
    原因是离账本里 BTC 的市场价 64880 USDT 太远。
    成交金额写「Total: 9.5 USDT」，注明是数量乘成交价算出来的。
    """
    page = said_on_page(FOURTH, FOURTH_ROW, demo_ledger())

    price = cell_key(1, 1, "Price")
    assert texts_of(page, price)[0] == "Price: 950 USDT"
    assert markdown_of(page, price) == [SUSPICIOUS_TAG]
    assert ":red[" in SUSPICIOUS_TAG and "SUSPICIOUS:" in SUSPICIOUS_TAG
    reason = texts_of(page, price)[1]
    assert reason.startswith("far from the market price of BTC in the ledger, 64880 USDT")
    total = cell_key(1, 1, "Total")
    assert texts_of(page, total) == ["Total: 9.5 USDT", "worked out as quantity × price"]
    assert markdown_of(page, total) == [TAGS[MarkKind.COMPUTED]]
    assert markdown_of(page, cell_key(1, 1, "Quantity")) == []


def test_a_card_holds_no_input_and_no_button() -> None:
    """卡片里没有输入框、下拉框、按钮和勾选框；保存按钮在卡片外面，页面上仍找得到。"""
    page = said_on_page(FOURTH, FOURTH_ROW, demo_ledger())

    card = page.container(key=card_key(1, 1))
    for kind in ("text_input", "number_input", "selectbox", "text_area", "button", "checkbox"):
        assert len(getattr(card, kind)) == 0, kind
    assert page.button(key=save_key("proposal-1")) is not None


def test_the_reply_container_reads_as_before_with_the_card_beside_it() -> None:
    """回答区的话和以前一样，以「Sent to the ledger.」开头，提到离市场价太远。

    回答区的文字里不出现「SUSPICIOUS」。
    """
    page = said_on_page(FOURTH, FOURTH_ROW, demo_ledger())

    reply = texts_of(page, exchange_key(1))[0]
    assert reply.startswith("Sent to the ledger.")
    assert "far from the market price" in reply
    assert all("SUSPICIOUS" not in line for line in texts_of(page, exchange_key(1)))


def test_a_price_not_compared_says_so_under_the_card() -> None:
    """账本只有 ETH 对 USD 的市场价，你说的成交价是 2600 USDT，没法比。
    卡片最后一行说没有比较，提到 USD 和 USDT，成交价那一格没有标记。
    """
    ledger = FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices={("ETH", "USD"): Decimal("2700")}
    )
    cells = row(
        side="buy",
        coin="ETH",
        quantity="0.1个ETH",
        price="2600 USDT",
        fee="0",
        time="今天上午10点",
    )
    page = said_on_page("今天上午10点买了0.1个ETH，成交价2600 USDT，手续费0", cells, ledger)

    lines = texts_of(page, card_key(1, 1))
    assert lines[-1].startswith(NOT_CHECKED)
    assert "USD" in lines[-1] and "USDT" in lines[-1]
    assert markdown_of(page, cell_key(1, 1, "Price")) == []


def test_a_day_alone_shows_none_for_the_time_of_day_and_no_mark() -> None:
    """只说了「11月20号」没说几点，「Time of day」那一格写「none」且没有标记。

    「Day」那一格写「Day: 2026-11-20」。
    """
    cells = row(
        side="buy",
        coin="ETH",
        quantity="0.1个ETH",
        price="2600 USDT",
        fee="0",
        time="11月20号",
    )
    page = said_on_page("11月20号买了0.1个ETH，价格2600 USDT，手续费0", cells, demo_ledger())

    when = cell_key(1, 1, "Time of day")
    assert texts_of(page, when) == ["Time of day: none"]
    assert markdown_of(page, when) == []
    assert texts_of(page, cell_key(1, 1, "Day")) == ["Day: 2026-11-20"]


# --- 原因按原样显示 ----------------------------------------------------------

ODD_REASON = "far from *it* _so_ <b>bold</b> :red[x] `code`"


def _one_card(reason: str) -> None:
    """这个函数是单独跑的页面脚本：用这里造的一个提议画一张卡片。"""
    from ledger_hand.ui import assistant_trade_cards
    from tests.ui.test_page_assistant_marks import with_reason

    assistant_trade_cards.draw(with_reason(reason), 1)


def with_reason(reason: str) -> Recorded:
    """这个函数造一个发出一笔买卖的提议，成交价因为 `reason` 被标了可疑。"""
    marks = TradeMarks(marks=(FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, reason),))
    return Recorded(
        ending=RecordEnding.SENT,
        progress=a_progress(),
        trades=(a_trade(),),
        numbers=(1,),
        marked=(MarkedTrade(marks=marks, price=PriceCheck(verdict=PriceVerdict.WITHIN)),),
    )


def a_trade() -> TradeFacts:
    """这个函数造一笔编出来的买卖：2026-11-24 买 0.01 BTC，成交价 950 USDT，成交金额 9.5 USDT。"""
    return TradeFacts(
        occurred=datetime(2026, 11, 24, 10, 0, tzinfo=ZoneInfo("Europe/Budapest")),
        side=Side.BUY,
        asset="BTC",
        quantity=Decimal("0.01"),
        price=Decimal("950"),
        total=Decimal("9.5"),
        quote="USDT",
        fee=Decimal("0"),
        fee_asset="USDT",
        platform="",
        note="",
        raw_text="invented",
        zone="Europe/Budapest",
        date_only=False,
        cost_rate=None,
    )


def a_progress() -> Progress:
    """这个函数造一段还没开始记录的进度，时间用编出来的那本账本的固定时刻。"""
    return recording.unbegun("invented", now=INVENTED_NOW, zone=INVENTED_ZONE)


def test_a_reason_is_shown_as_plain_text_whatever_it_holds() -> None:
    """原因里带星号、下划线、HTML 标签、`:red[x]`、反引号时，卡片仍把它当普通文字原样显示。"""
    page = AppTest.from_function(_one_card, args=(ODD_REASON,), default_timeout=30).run()

    price = cell_key(1, 1, "Price")
    assert texts_of(page, price) == ["Price: 950 USDT", ODD_REASON]
    assert markdown_of(page, price) == [SUSPICIOUS_TAG]
    assert not page.exception


# --- 设置 --------------------------------------------------------------------------


def test_a_refused_price_gap_stops_the_assistant_page_alone(
    bare_machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """成交价差距的设置被拒（设成 1）时，Record 页照常能用，没有红字，聊天框还在。

    Assistant 页顶上警告说助手启动不了、指出这项设置，聊天框灰着，模型一次也没被调用。
    """
    monkeypatch.setenv(PRICE_GAP_TIMES_VARIABLE, "1")
    model = RoutedModel()
    page = AppTest.from_file(str(APP_FILE), default_timeout=30)
    page.session_state[BUILDER_KEY] = ScriptedBuilds(model)
    page = page.run().switch_page("record_page.py").run()

    assert list(page.error) == []
    assert [box.key for box in page.chat_input] == ["chat_input"]

    page = to_assistant(page)
    notice = str(page.container(key="assistant_notice").warning[0].value)
    assert notice.startswith("The assistant cannot start:")
    assert PRICE_GAP_TIMES_VARIABLE in notice
    assert page.chat_input(key="assistant_chat_input").proto.disabled
    assert model.tools.calls == []
