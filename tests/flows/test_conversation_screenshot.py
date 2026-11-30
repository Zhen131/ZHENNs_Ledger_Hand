"""这个文件测助手处理截图读出的文字：它和同样的话打字输入，走的是同一套记账。
资产表、提示词版本、扣下买卖的规矩、提案和回复都一样，只是不再问选工具的模型。
它存在是为了防截图这条路和打字那条路悄悄走出两种结果。
用的是假模型和假账本，句子、回复和买卖都是编的。
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.extraction.prompts.read import READ_PROMPT
from ledger_hand.flows.conversation import (
    ASSISTANT_EXTRACT_PROMPT,
    ASSISTANT_SCREEN_PROMPT,
    AssistantChat,
    Route,
    Said,
    ScreenshotText,
    WordsBy,
    say,
    say_from_reading,
)
from ledger_hand.flows.progress import Step as FlowStep
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import Message, Role, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.fakes.usdt_only import usdt_only_ledger
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)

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
OTHER_UNIT = "今天下午3点在OKX用25U买了ETH，价格3000，手续费0.01 USDT"
OTHER_UNIT_ROW = row(
    side="buy",
    coin="ETH",
    quantity="25U",
    price="3000",
    fee="0.01 USDT",
    time="今天下午3点",
    platform="OKX",
)
NO_FEE = "今天上午9:40在币安买了0.02 BTC，价格94900"
NO_FEE_ROW = row(
    side="buy", coin="BTC", quantity="0.02 BTC", price="94900", time="今天上午9:40", platform="币安"
)


def reading_of(text: str) -> PictureRead:
    """这个函数造一份截图读出的结果，文字由调用方给。"""
    return PictureRead(text=text, calls=(scripted_record(),), version=READ_PROMPT.name)


def typed(
    words: str,
    rows: list[dict[str, str]],
    ledger: FakeLedger,
    answers: list[Step] = (),  # type: ignore[assignment]
) -> tuple[Said, RoutedModel]:
    """这个函数让用户打字说一句话，返回回应和用到的假模型。"""
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(*rows)],
        answers=answers,
    )
    said = say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )
    return said, model


def from_reading(
    words: str, rows: list[dict[str, str]], ledger: FakeLedger, note: str = ""
) -> tuple[Said, RoutedModel]:
    """这个函数让助手处理截图读出的文字（可带备注），返回回应和假模型。"""
    model = RoutedModel(
        screen=[screened(("spot_trade", words.split("，")[0]))], extraction=[table(*rows)]
    )
    said = say_from_reading(
        AssistantChat(),
        ScreenshotText(reading=reading_of(words), text=words, note=note),
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
    )
    return said, model


def what_came(said: Said) -> tuple[object, ...]:
    """这个函数取出一次回应里要拿来比较的几样。
    它们是回复、结局、发出的买卖、买卖序号、没发的买卖和发出的内容。
    """
    recorded = said.recorded
    assert recorded is not None
    return (
        said.reply,
        recorded.ending,
        recorded.trades,
        recorded.numbers,
        recorded.left_out,
        said.sent,
    )


@pytest.mark.parametrize(
    ("words", "rows"),
    [(SHARES, [SHARES_ROW]), (OTHER_UNIT, [OTHER_UNIT_ROW])],
    ids=["a share in dollars", "a quantity in another unit"],
)
def test_typed_and_from_a_screenshot_send_and_say_the_same(
    words: str, rows: list[dict[str, str]]
) -> None:
    """同一句话分别打字和走截图：一句是 2 股 MSFT、410 美元，一句是 25U 买 ETH。
    两条路的回复、结局、发出的买卖和没发的买卖应该完全一样。
    """
    by_typing, _ = typed(words, rows, FakeLedger())
    by_reading, _ = from_reading(words, rows, FakeLedger())

    assert what_came(by_reading) == what_came(by_typing)


def test_the_screenshot_way_uses_the_assistants_prompts_and_holds_another_unit_back() -> None:
    """截图读出「25U 买 ETH」。
    应该扣下这笔，什么也不发。
    步骤里用的是读图提示词和助手自己的筛选、抽取提示词，没问选工具的模型。
    """
    said, model = from_reading(OTHER_UNIT, [OTHER_UNIT_ROW], FakeLedger())

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    prompts = dict(said.recorded.progress.prompts)
    assert prompts[FlowStep.READING] == READ_PROMPT.name
    assert ASSISTANT_SCREEN_PROMPT.name in prompts.values()
    assert ASSISTANT_EXTRACT_PROMPT.name in prompts.values()
    assert model.tools.calls == []


def test_a_share_from_a_screenshot_is_sent_priced_in_dollars() -> None:
    """截图读出「2股MSFT，410美元一股」。
    应该发出，MSFT 按 USD 定价、手续费也是 USD，路线标为截图。
    聊天记录是用户那句话加助手回复，回复是程序写的。
    """
    ledger = FakeLedger()

    said, model = from_reading(SHARES, [SHARES_ROW], ledger)

    assert said.route is Route.SCREENSHOT
    assert said.sent is not None
    assert said.recorded is not None
    (trade,) = said.recorded.trades
    assert (trade.asset, trade.quote, trade.fee_asset) == ("MSFT", "USD", "USD")
    assert model.tools.calls == []
    assert said.state.chat.items == (
        Message(Role.USER, SHARES),
        Message(Role.ASSISTANT, said.reply),
    )
    assert said.state.chat.proposals == (said.sent.proposals,)
    assert said.words_by is WordsBy.PROGRAM


def test_the_note_is_joined_after_the_text_read() -> None:
    """截图读出的文字后面带一条备注「手续费 0.1 USDT」。
    应该接在文字后面，中间空一行，合成记账用的整段话。
    """
    said, _ = from_reading(NO_FEE, [NO_FEE_ROW], usdt_only_ledger(), note="手续费 0.1 USDT")

    assert said.recorded is not None
    assert said.recorded.progress.passage == f"{NO_FEE}\n\n手续费 0.1 USDT"


def test_a_question_from_a_screenshot_waits_and_the_answer_goes_on_as_typed() -> None:
    """截图读出的话没说手续费，应该先追问，回复标为问题。
    用户再打字答「手续费 0.1 USDT」，就按回答接着记账并发出，仍没问选工具的模型。
    """
    ledger = usdt_only_ledger()
    model = RoutedModel(
        screen=[screened(("spot_trade", "买了0.02 BTC"))],
        extraction=[table(NO_FEE_ROW)],
        answers=[copied("0.1 USDT")],
    )
    first = say_from_reading(
        AssistantChat(),
        ScreenshotText(reading=reading_of(NO_FEE), text=NO_FEE),
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
    )
    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert first.words_by is WordsBy.QUESTION
    assert first.state.recording is not None

    second = say(
        first.state,
        "手续费 0.1 USDT",
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert second.route is Route.ANSWER
    assert second.sent is not None
    assert model.tools.calls == []


def test_a_screenshot_is_refused_while_something_waits() -> None:
    """已经有一个追问在等回答时，再交一张截图。
    应该报错 `ValueError`，错误信息里有 `waits`。
    """
    ledger = usdt_only_ledger()
    first, _ = typed(NO_FEE, [NO_FEE_ROW], ledger)
    assert first.state.recording is not None

    with pytest.raises(ValueError, match="waits"):
        say_from_reading(
            first.state,
            ScreenshotText(reading=reading_of(NO_FEE), text=NO_FEE),
            model=RoutedModel(),
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
        )


def test_the_text_as_the_person_left_it_is_what_is_recorded() -> None:
    """读图结果里的文字是乱的，但用户留下的文字是「2股MSFT」那句。
    记账用的整段话应该是用户留下的那句。
    """
    model = RoutedModel(
        screen=[screened(("spot_trade", "买了2股MSFT"))], extraction=[table(SHARES_ROW)]
    )
    said = say_from_reading(
        AssistantChat(),
        ScreenshotText(reading=reading_of("garbled text read"), text=SHARES),
        model=model,
        ledger=FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
    )

    assert said.recorded is not None
    assert said.recorded.progress.passage == SHARES


def test_a_model_answer_is_by_the_model_and_a_withheld_one_by_the_program() -> None:
    """助手直接回「你好」时，这句话标为模型写的。
    把回合记录去掉后，同一份回应标为程序写的。
    """
    model = RoutedModel(tools=["你好"])
    said = say(
        AssistantChat(),
        "你好",
        model=model,
        ledger=FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )
    assert said.words_by is WordsBy.MODEL

    assert replace(said, turn=None).words_by is WordsBy.PROGRAM
