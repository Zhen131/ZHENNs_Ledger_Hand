"""这个文件测 Assistant 页上传订单截图的用法：识图、改字、点 Continue，两页各管各的截图，云端插头。

假的识图模型把截图念成字，放进「Text read off the screenshot」框，人可以改。
点 Continue 后按打出来的话去记，选工具的模型不被问，小账也没被调用。
小账是手自己存在本机的那份买卖记录。
Record 页和 Assistant 页各存各的截图。还测用云端插头时的顶部提醒和红字。
还测服务器没说清有没有识图模型时的红字，和截图等检查时又打字的提示。
它存在是为了防截图这条路走歪，或两页的截图串在一起。图片和回复都是编的。
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ModelError, ModelErrorKind, ToolCall, ToolReply
from ledger_hand.settings import ModelSettings, Plug, Secret
from ledger_hand.ui.assistant_view import exchange_key, table_key
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.ui.assistant_harness import (
    INPUT_KEY,
    CountingBook,
    captions,
    errors,
    open_assistant,
    rows_of,
    say_on_page,
    to_assistant,
)
from tests.ui.page_harness import to_record
from tests.ui.screenshot_harness import PNG, Check

READ = "assistant_screenshot_read"
NOTE = "assistant_screenshot_note"
CONTINUE = "assistant_screenshot_continue"
RECORD_READ = "screenshot_read"
SHARES = "今天15:30在IBKR买了2股MSFT，410美元一股，手续费1美元"
SHARES_ROW = row(
    side="buy",
    coin="MSFT",
    quantity="2股",
    price="410美元",
    fee="1美元",
    time="今天15:30",
    platform="IBKR",
)
NO_FEE = "今天15:30在IBKR买了2股MSFT，410美元一股"
NO_FEE_ROW = row(
    side="buy", coin="MSFT", quantity="2股", price="410美元", time="今天15:30", platform="IBKR"
)


def upload_keys(page: AppTest) -> dict[str, bool]:
    """这个函数列出页面上每个上传框的键，和它是不是灰的。"""
    return {str(box.key): bool(box.proto.disabled) for box in page.file_uploader}


def upload_on(page: AppTest, key: str) -> AppTest:
    """这个函数往键为 `key` 的上传框里放一张编出来的 PNG 图片。"""
    return page.file_uploader(key=key).set_value(("order.png", PNG, "image/png")).run()


def opened(model: RoutedModel, vision: RoutedModel, book: CountingBook | None = None) -> AppTest:
    """这个函数打开 Assistant 页：带假账本和识图模型 `vision`，并假装服务器有这个模型。"""
    return open_assistant(model, ledger=FakeLedger(), book=book, vision_model=vision, check=Check())


def test_a_screenshot_read_changed_and_continued_is_recorded_without_tools_or_book() -> None:
    """上传截图、改框里的字再点 Continue，MSFT 买入的提议出现，选工具的模型和小账都没被调用。"""
    book = CountingBook()
    model = RoutedModel(
        screen=[screened(("spot_trade", "今天15:30在IBKR买了2股MSFT"))],
        extraction=[table(SHARES_ROW)],
    )
    page = opened(model, RoutedModel(pictures=["MSFT 2 410 USD"]), book)

    page = upload_on(page, "assistant_screenshot_upload_0")
    assert page.text_area(key=READ).value == "MSFT 2 410 USD"
    assert upload_keys(page) == {"assistant_screenshot_upload_1": True}

    page.text_area(key=READ).input(SHARES)
    page = page.button(key=CONTINUE).click().run()

    (trade,) = rows_of(page, table_key(2, "proposed"))
    assert (trade["Asset"], trade["Price"]) == ("MSFT", "410 USD")
    assert model.tools.calls == []
    assert book.calls == []
    assert [str(m.text[0].value) for m in page.chat_message if m.name == "user"] == [SHARES]
    assert [b.key for b in page.text_area] == []


def test_a_screenshot_with_the_fee_missing_asks_and_the_upload_box_is_grey_meanwhile() -> None:
    """截图里没有手续费，点 Continue 后，第 2 轮的小字里有「Sent to the ledger: nothing」。

    上传框全是灰的，选工具的模型没被问过。
    """
    model = RoutedModel(
        screen=[screened(("spot_trade", "今天15:30在IBKR买了2股MSFT"))],
        extraction=[table(NO_FEE_ROW)],
    )
    page = opened(model, RoutedModel(pictures=[NO_FEE]))

    page = upload_on(page, "assistant_screenshot_upload_0")
    page = page.button(key=CONTINUE).click().run()

    assert "Sent to the ledger: nothing" in captions(page, exchange_key(2))
    assert all(upload_keys(page).values())
    assert model.tools.calls == []


def test_a_screenshot_read_on_the_record_page_is_not_seen_on_the_assistant_page() -> None:
    """在 Record 页念好一张截图后切到 Assistant 页，那边没有文本框，上传框还能用。"""
    page = opened(RoutedModel(), RoutedModel(pictures=["read on the record page"]))
    page = to_record(page)

    page = upload_on(page, "screenshot_upload_0")
    assert page.text_area(key=RECORD_READ).value == "read on the record page"

    page = to_assistant(page)
    assert [b.key for b in page.text_area] == []
    assert upload_keys(page) == {"assistant_screenshot_upload_0": False}


def test_a_screenshot_read_on_the_assistant_page_is_not_seen_on_the_record_page() -> None:
    """在 Assistant 页念好一张截图后切到 Record 页，那边没有文本框，上传框还能用。

    Assistant 页念好的那份还存着，没被清掉。
    """
    page = opened(RoutedModel(), RoutedModel(pictures=["read on the assistant page"]))

    page = upload_on(page, "assistant_screenshot_upload_0")
    assert page.text_area(key=READ).value == "read on the assistant page"

    page = to_record(page)
    assert [b.key for b in page.text_area] == []
    assert upload_keys(page) == {"screenshot_upload_0": False}
    assert page.session_state["ledger_hand.assistant.screenshot.reading"] is not None


def test_with_the_cloud_plug_a_line_says_what_is_sent_and_the_input_stays_open() -> None:
    """用云端插头时，顶上的提醒以「Model: a cloud service (…)」开头，聊天框没灰，页面没有报错。"""
    settings = ModelSettings(
        plug=Plug.CLOUD,
        base_url="https://api.example.com/v1",
        model="invented-cloud-model",
        api_key=Secret("sk-invented-assistant-cloud-0123456789"),
    )
    model = RoutedModel()

    page = open_assistant(model, ledger=FakeLedger(), settings=settings)

    notice = str(page.container(key="assistant_cloud_notice").warning[0].value)
    assert notice.startswith("Model: a cloud service (https://api.example.com/v1)")
    assert not page.chat_input(key=INPUT_KEY).proto.disabled
    assert list(page.error) == []
    assert list(page.exception) == []
    assert model.tools.calls == []


def test_with_the_cloud_plug_a_screenshot_is_turned_down_as_on_the_record_page() -> None:
    """用云端插头时往上传框放截图，第 1 轮出一条红字。

    红字以「A screenshot is read through the local plug only」开头。
    """
    settings = ModelSettings(
        plug=Plug.CLOUD,
        base_url="https://api.example.com/v1",
        model="invented-cloud-model",
        api_key=Secret("sk-invented-assistant-cloud-0123456789"),
    )
    page = open_assistant(RoutedModel(), ledger=FakeLedger(), settings=settings)

    page = upload_on(page, "assistant_screenshot_upload_0")

    (said,) = errors(page, exchange_key(1))
    assert said.startswith("A screenshot is read through the local plug only")
    assert list(page.exception) == []


def test_the_vision_list_not_clear_says_the_servers_side_not_the_passage() -> None:
    """服务器没说清有没有识图模型时，第 1 轮出一条红字。

    红字含「did not answer clearly whether it has the vision model」，不含「another way」。
    """
    unclear = ModelError(ModelErrorKind.MALFORMED_REPLY, "invented: the list could not be read")
    page = open_assistant(
        RoutedModel(),
        ledger=FakeLedger(),
        vision_model=RoutedModel(),
        check=Check(unclear),
    )

    page = upload_on(page, "assistant_screenshot_upload_0")

    (said,) = errors(page, exchange_key(1))
    assert "did not answer clearly whether it has the vision model" in said
    assert "another way" not in said


def test_typing_while_a_screenshot_waits_says_to_continue_or_drop_first() -> None:
    """截图念好还在等检查时又打一句话，第 2 轮的第一段字出现。

    这段字以「A screenshot waits to be checked」开头。
    """
    page = opened(RoutedModel(), RoutedModel(pictures=["MSFT 2 410 USD"]))
    page = upload_on(page, "assistant_screenshot_upload_0")

    page = say_on_page(page, "我现在持有什么")

    texts = [str(t.value) for t in page.container(key=exchange_key(2)).text]
    assert texts[0].startswith("A screenshot waits to be checked")


def test_a_tool_call_model_is_never_handed_a_picture() -> None:
    """上传截图后，选工具的模型既没被交图片，也没被问话。"""
    record = ToolReply(
        text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
    )
    model = RoutedModel(tools=[record])

    page = opened(model, RoutedModel(pictures=["MSFT 2 410 USD"]))
    page = upload_on(page, "assistant_screenshot_upload_0")

    assert model.pictures.calls == []
    assert model.tools.calls == []
