"""这个文件测从截图记账：先读图，再记，模型全是假的。
从图里读出的文字和用户写的备注接成一段话，之后和打字输入的话走同一条路。
进度里，读图那一次调用和提示词排在最前面。
它存在是为了防读图的结果丢了备注，或读图这一步没记进进度。话、回复和图的字节都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.extraction.picture_reading import PictureNotRead, PictureRead
from ledger_hand.flows.progress import (
    Call,
    Stage,
    Step,
    TradeStatus,
)
from ledger_hand.flows.recording import start
from ledger_hand.flows.screenshot import (
    NOTE_SEPARATOR,
    joined_passage,
    read_screenshot,
    start_from_reading,
)
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelReply,
    Picture,
    PictureKind,
    ReplyRecord,
)
from tests.fakes.memory_store import MemoryStore
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, row, screened, table

PICTURE = Picture(b"\x89PNG\r\n\x1a\n invented", PictureKind.PNG)
READ = "方向: 买入\n币对: ETH/USDT\n成交数量: 0.5 ETH\n成交均价: 3,420 USDT\n时间: 昨天\n"
NOTE = "  手续费 0.2 USDT，在 OKX 买的 \n"
JOINED = READ.strip() + NOTE_SEPARATOR + NOTE.strip()
ROWS = table(
    row(
        side="buy",
        coin="ETH",
        quantity="0.5 ETH",
        price="3,420 USDT",
        fee="0.2 USDT",
        time="昨天",
        platform="OKX",
    )
)
SPOT = screened(("spot_trade", "买入"))
READING_RECORD = ReplyRecord(
    model="invented-vl",
    elapsed_seconds=6.5,
    prompt_tokens=1200,
    reply_tokens=60,
    finish=FinishReason.STOPPED,
)
READ_REPLY = ModelReply(text=READ, record=READING_RECORD)


def vision(*steps: object) -> RoutedModel:
    """这个函数造一个假的读图模型，按 `steps` 的顺序给出回复或错误。"""
    return RoutedModel(pictures=steps)  # type: ignore[arg-type]


def extraction() -> RoutedModel:
    """这个函数造一个假模型，把读出的话判断成现货买卖，读出买 0.5 ETH 这一笔。"""
    return RoutedModel(screen=[SPOT], extraction=[ROWS])


def reading() -> PictureRead:
    """这个函数用假读图模型读那张假图，返回读出的结果。"""
    result = read_screenshot(PICTURE, vision(READ_REPLY))
    assert isinstance(result, PictureRead)
    return result


# --- 把读出的文字和备注接起来 ----------------------------------------------


def test_the_text_read_comes_first_then_the_note_each_as_it_was() -> None:
    """接起来的话是读出的文字在前、备注在后，各自去掉前后空白，中间隔一个空行。"""
    joined = joined_passage(READ, NOTE)

    assert joined == JOINED
    assert joined.startswith(READ.strip())
    assert joined.endswith(NOTE.strip())
    assert READ.strip() in joined and NOTE.strip() in joined
    assert NOTE_SEPARATOR == "\n\n"


@pytest.mark.parametrize("note", ["", "  ", "\n\t"])
def test_a_blank_note_leaves_the_text_read_alone(note: str) -> None:
    """备注是空的、只有空格、或只有换行和制表符时，接出来的话就是读出的文字。"""
    assert joined_passage(READ, note) == READ.strip()


def test_a_blank_text_leaves_the_note_alone() -> None:
    """读出的文字只有空白时，接出来的话就是备注。"""
    assert joined_passage("  \n", NOTE) == NOTE.strip()


@pytest.mark.parametrize(("text", "note"), [(None, ""), ("read", None), (b"read", "")])
def test_both_parts_are_text(text: object, note: object) -> None:
    """读出的文字或备注，只要有一个不是文字（空值或字节），接起来就报类型错误。
    三组各有一处不是文字：文字为空值、备注为空值、文字是字节。
    """
    with pytest.raises(TypeError):
        joined_passage(text, note)  # type: ignore[arg-type]


# --- 读截图 ----------------------------------------------------------------


def test_reading_is_the_extraction_step_with_read_1() -> None:
    """读截图返回读出的文字、这次调用的记录和提示词版本「read-1」。
    送给模型的图就是那张假图。
    """
    model = vision(READ_REPLY)

    result = read_screenshot(PICTURE, model)

    assert result == PictureRead(READ, (READING_RECORD,), "read-1")
    assert model.pictures.calls[0].pictures == (PICTURE,)


def test_the_step_of_reading_is_said_as_the_others_are() -> None:
    """读截图这一步和别的步骤一样有名字「reading the screenshot」，在所有步骤里排第一。"""
    assert Step.READING.value == "reading the screenshot"
    assert list(Step)[0] is Step.READING


# --- 从读出的文字开始记 ----------------------------------------------------


def test_the_model_that_extracts_is_given_the_joined_passage() -> None:
    """判断和读买卖两步的模型，收到的最后一条消息都是接好的那段话。"""
    model = extraction()

    progress = start_from_reading(reading(), model, now=NOW, zone=ZONE, note=NOTE)

    assert progress.passage == JOINED
    assert model.extraction.calls[0].messages[-1].content == JOINED
    assert model.screen.calls[0].messages[-1].content == JOINED


def test_each_draft_holds_the_joined_passage_and_the_note_fills_what_the_screen_left_out() -> None:
    """记下的那一笔原话是接好的那段话。
    备注补上了截图里没有的手续费 0.2 USDT 和平台 OKX，这一笔记下，进入复核。
    """
    progress = start_from_reading(reading(), extraction(), now=NOW, zone=ZONE, note=NOTE)

    (trade,) = progress.trades
    assert trade.draft.raw_text == JOINED
    assert trade.draft.fee == Decimal("0.2")
    assert trade.draft.fee_coin == "USDT"
    assert trade.draft.platform == "OKX"
    assert trade.status is TradeStatus.RECORDED
    assert progress.stage is Stage.REVIEWING


def test_the_reading_comes_first_among_the_calls_and_the_prompts() -> None:
    """进度里的调用和提示词，都是读图排第一，后面依次是判断、读买卖。"""
    progress = start_from_reading(reading(), extraction(), now=NOW, zone=ZONE, note=NOTE)

    assert progress.calls[0] == Call(Step.READING, READING_RECORD)
    assert [call.step for call in progress.calls] == [
        Step.READING,
        Step.SCREENING,
        Step.EXTRACTION,
    ]
    assert progress.prompts[0] == (Step.READING, "read-1")
    assert [step for step, _ in progress.prompts] == [
        Step.READING,
        Step.SCREENING,
        Step.EXTRACTION,
    ]


def test_starting_from_a_reading_is_starting_the_joined_passage_with_the_reading_first() -> None:
    """从读图结果开始记，和直接打字输入那段接好的话相比，只多了排在最前的读图。
    除了读图，后面的调用、提示词、记下的买卖和原话都一样。
    """
    from_reading = start_from_reading(reading(), extraction(), now=NOW, zone=ZONE, note=NOTE)
    typed = start(JOINED, extraction(), now=NOW, zone=ZONE)

    assert from_reading.calls[1:] == typed.calls
    assert from_reading.prompts[1:] == typed.prompts
    assert from_reading.trades == typed.trades
    assert from_reading.passage == typed.passage


def test_a_text_the_person_changed_is_used_and_the_reading_still_comes_first() -> None:
    """用户把读出的文字里的 0.5 ETH 改成 0.6 ETH 时，用改过的文字接上备注。
    进度里读图仍排在最前面。
    """
    changed = READ.replace("0.5 ETH", "0.6 ETH")
    model = RoutedModel(
        screen=[SPOT], extraction=[table(row(side="buy", coin="ETH", quantity="0.6 ETH"))]
    )

    progress = start_from_reading(reading(), model, now=NOW, zone=ZONE, text=changed, note=NOTE)

    assert progress.passage == changed.strip() + NOTE_SEPARATOR + NOTE.strip()
    assert progress.calls[0] == Call(Step.READING, READING_RECORD)
    assert progress.prompts[0] == (Step.READING, "read-1")


def test_the_book_is_read_as_for_a_typed_passage() -> None:
    """给了小账时从读图结果开始记，小账也被查那两样：以前存过没有、确认过哪些币。
    小账是手自己存在本机的那份买卖记录。
    """
    book = MemoryStore()

    start_from_reading(reading(), extraction(), now=NOW, zone=ZONE, note=NOTE, book=book)

    assert book.calls == ["earlier_saves", "confirmed_coins"]


def test_a_reading_that_was_not_made_is_refused() -> None:
    """读图没成功（超时）的结果拿来开始记账，会报错，说没读成；传一段普通文字则报类型错误。
    两次都没叫判断那一步的模型。
    """
    not_read = PictureNotRead(ModelError(ModelErrorKind.TIMED_OUT, "slow"), (), (), "read-1")
    model = extraction()

    with pytest.raises(ValueError, match="was not read"):
        start_from_reading(not_read, model, now=NOW, zone=ZONE)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        start_from_reading(READ, model, now=NOW, zone=ZONE)  # type: ignore[arg-type]

    assert model.screen.calls == []
