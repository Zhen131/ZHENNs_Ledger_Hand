"""这个文件测助手记账时，模型从账本的资产清单里挑资产这一步。
用户说「微软的股票」，资产表认不出，就让模型挑出 MSFT。
它存在是为了防三种出错。
一是挑错了照样记账，二是挑不中却当成没事，三是不该交给模型的名字也交了出去。
用的是假模型和演示账本，说的话都是编的。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.marks import named_asset
from ledger_hand.extraction.asset_picking import MOST_LISTED, PickMiss
from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.flows import conversation, recording
from ledger_hand.flows.conversation import (
    AssistantChat,
    Said,
    ScreenshotText,
    say,
    say_from_reading,
)
from ledger_hand.flows.progress import Step
from ledger_hand.flows.questions import ADD_IN_LEDGER_FIRST
from ledger_hand.flows.record_words import PICKED_WORDS
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.ledger.demo_book import DEMO_ASSETS, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ModelError, ModelErrorKind, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step as ScriptStep
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)


@pytest.fixture(autouse=True)
def _picking_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个固定装置打开助手的挑选资产这一步，并关掉公司名表。
    默认两样都是关的，这些测试要先打开挑选才能试它。
    """
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    # 程序自带的公司名表会抢在模型之前认出这些名字。
    # 这里把它关掉，这些测试要测的挑选这一步才会走到。
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)


def said_as(coin: str) -> str:
    """这个函数造一句买入的话：在 IBKR 买 2 股，每股 100 美元，手续费 1 美元。"""
    return f"2026年11月20号14:30在IBKR买了2股{coin}，100美元一股，手续费1美元"


def row_of(coin: str) -> dict[str, str]:
    """这个函数造抽取结果里对应的一行，资产格写成 `coin`。"""
    return row(
        side="buy",
        coin=coin,
        quantity="2股",
        price="100美元",
        fee="1美元",
        time="2026年11月20号14:30",
        platform="IBKR",
    )


def pick(said: str, code: str) -> str:
    """这个函数造模型挑选时回的那段 JSON：原话里的词 `said` 和代码 `code`。"""
    return json.dumps({"said": said, "code": code}, ensure_ascii=False)


def model_for(
    words: str,
    rows: Sequence[dict[str, str]],
    picks: Sequence[ScriptStep] = (),
    answers: Sequence[ScriptStep] = (),
) -> RoutedModel:
    """这个函数造一个按步骤分流的假模型，挑选和提问的回答由调用方给。"""
    return RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(*rows)],
        picks=picks,
        answers=answers,
    )


def talk(model: RoutedModel, *words: str, ledger: FakeLedger | None = None) -> list[Said]:
    """这个函数让用户依次说几句话，返回每一句得到的回应。"""
    ledger = ledger if ledger is not None else demo_ledger()
    state = AssistantChat()
    seen = []
    for one in words:
        said = say(
            state,
            one,
            model=model,
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
            max_steps=6,
        )
        seen.append(said)
        state = said.state
    return seen


def picked_line(said: str, code: str, name: str) -> str:
    """这个函数造回复里该有的那一行，说明哪个词被换成了哪个资产。"""
    return PICKED_WORDS.format(said=said, named=named_asset(code, name))


# --- 挑中了名字 --- -------------------------------------------------------------------------


def test_a_chinese_name_picked_is_sent_as_the_ledgers_asset_and_said() -> None:
    """用户说「2股微软的股票」，模型挑出 MSFT。
    应该按 MSFT、2 股、成交价 100 美元、成交金额 200、手续费 1 美元发出，
    回复里只说一次这个词被换成了 MSFT。挑选只调用一次，记下了这次挑选。
    """
    words = said_as("微软的股票")
    model = model_for(words, [row_of("微软的股票")], picks=[pick("微软", "MSFT")])
    ledger = demo_ledger()

    (said,) = talk(model, words, ledger=ledger)

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    (trade,) = said.recorded.trades
    assert (trade.asset, trade.quantity, trade.price, trade.total) == (
        "MSFT",
        Decimal("2"),
        Decimal("100"),
        Decimal("200"),
    )
    assert (trade.quote, trade.fee, trade.fee_asset) == ("USD", Decimal("1"), "USD")
    line = picked_line("微软", "MSFT", "Microsoft")
    assert line in said.reply.splitlines()
    assert said.reply.count(line) == 1
    progress = said.recorded.progress
    assert [call.step for call in progress.calls].count(Step.ASSET_PICK) == 1
    assert (Step.ASSET_PICK, "asset-pick-1") in progress.prompts
    (found,) = progress.picks
    assert (found.word, found.said, found.code, found.miss) == ("微软的股票", "微软", "MSFT", None)


def test_the_model_is_called_to_pick_at_temperature_zero_with_a_short_reply() -> None:
    """挑选时只叫一次模型，温度是 0，回答最多 100 个 token。
    发给模型的最后一条消息以「Words: 微软」和清单开头。
    """
    words = said_as("微软")
    model = model_for(words, [row_of("微软")], picks=[pick("微软", "MSFT")])

    talk(model, words)

    (call,) = model.picks.calls
    assert call.parameters is not None
    assert call.parameters.temperature == 0
    assert call.parameters.max_reply_tokens == 100
    assert call.messages[-1].content.startswith("Words: 微软\nList:\n")


def test_an_english_name_in_two_words_is_picked() -> None:
    """用户说「2股Coca Cola」，模型挑出 KO。
    应该发给账本，资产是 KO，回复里说这个词被换成了 KO。
    """
    words = said_as("Coca Cola")
    model = model_for(words, [row_of("Coca Cola")], picks=[pick("Coca Cola", "KO")])

    (said,) = talk(model, words)

    assert said.sent is not None
    assert said.recorded is not None and said.recorded.trades[0].asset == "KO"
    assert picked_line("Coca Cola", "KO", "Coca-Cola") in said.reply


def test_a_name_picked_is_said_when_recording_begins_and_when_it_ends_not_between() -> None:
    """用户先说「微软」没说手续费，被追问；再答「1美元」。
    挑中的那一行在追问那条回复和最后记账那条回复里各有，
    但挑选只调用了一次。
    """
    words = "2026年11月20号14:30在IBKR买了2股微软，100美元一股"
    no_fee = row(
        side="buy",
        coin="微软",
        quantity="2股",
        price="100美元",
        time="2026年11月20号14:30",
        platform="IBKR",
    )
    model = model_for(words, [no_fee], picks=[pick("微软", "MSFT")], answers=[copied("1美元")])

    first, last = talk(model, words, "1美元")

    line = picked_line("微软", "MSFT", "Microsoft")
    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert line in first.reply
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert line in last.reply
    assert len(model.picks.calls) == 1


def test_one_name_said_in_two_trades_is_handed_over_once() -> None:
    """同一句话里两笔买卖都写「微软」（2 股和 3 股）。
    模型只被问一次，两笔都记成 MSFT，回复里只说一次这个词被换成了 MSFT。
    """
    words = said_as("微软") + "；又买了3股微软，101美元一股，手续费1美元"
    second = row_of("微软") | {"quantity": "3股", "price": "101美元"}
    model = model_for(words, [row_of("微软"), second], picks=[pick("微软", "MSFT")])

    (said,) = talk(model, words)

    assert len(model.picks.calls) == 1
    assert said.recorded is not None
    assert [trade.asset for trade in said.recorded.trades] == ["MSFT", "MSFT"]
    assert said.reply.count(picked_line("微软", "MSFT", "Microsoft")) == 1


# --- 没挑中名字 --- -------------------------------------------------------------------------


def assert_asked_about_the_asset(said: Said) -> None:
    """这个函数检查回应是在追问第 1 笔的资产，什么也没发出。
    回复里有先去账本添加资产的提示，不提「coin」「币」，也没有「Took」。
    """
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert said.recorded.progress.trades[0].status.name == "OPEN"
    assert said.reply.startswith("[Trade 1 of 1: asset]")
    assert ADD_IN_LEDGER_FIRST in said.reply
    assert "coin" not in said.reply.casefold()
    assert "币" not in said.reply
    assert said.sent is None
    assert "Took " not in said.reply


def test_a_name_the_list_lacks_sends_nothing_and_asks_which_asset() -> None:
    """用户说「2股特斯拉」，模型回答清单里没有。
    应该什么也不发，追问是哪个资产，原因记为清单里没有。
    """
    words = said_as("特斯拉")
    model = model_for(words, [row_of("特斯拉")], picks=[pick("特斯拉", "")])

    (said,) = talk(model, words)

    assert_asked_about_the_asset(said)
    assert said.recorded is not None
    (found,) = said.recorded.progress.picks
    assert found.miss is PickMiss.NONE_ON_LIST


@pytest.mark.parametrize(
    ("coin", "step", "miss"),
    [
        ("微软", pick("微软", "TSLA"), PickMiss.CODE_NOT_ON_LIST),
        ("微软", pick("微软", "USD"), PickMiss.CODE_NOT_ON_LIST),
        ("微软", pick("苹果", "AAPL"), PickMiss.SAID_NOT_IN_WORDS),
        ("以太坊经典", pick("以太坊", "ETH"), PickMiss.WORDS_LEFT_OVER),
        ("微软", '{"code": "MSFT"}', PickMiss.REPLY_UNREADABLE),
        ("微软", ModelError(ModelErrorKind.TIMED_OUT, "slow"), PickMiss.MODEL_FAILED),
    ],
)
def test_a_pick_not_taken_asks_which_asset_and_ends_nothing(
    coin: str, step: ScriptStep, miss: PickMiss
) -> None:
    """六种挑不中的情况，都追问是哪个资产，不发给账本，原因各记各的。
    例如代码不在清单里（TSLA、USD）、名字后多出字（以太坊经典）、模型超时。
    """
    words = said_as(coin)
    model = model_for(words, [row_of(coin)], picks=[step])

    (said,) = talk(model, words)

    assert_asked_about_the_asset(said)
    assert said.recorded is not None
    (found,) = said.recorded.progress.picks
    assert found.miss is miss


def test_after_a_miss_the_code_answered_is_recorded() -> None:
    """模型挑不中，用户被追问后直接答「MSFT」。
    应该记成 MSFT 并发给账本，回复里没有「Took」。
    """
    words = said_as("微软")
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words.split("，")[0]))],
        extraction=[table(row_of("微软"))],
        picks=[pick("微软", "")],
        answers=[copied("MSFT")],
    )

    first, last = talk(model, words, "MSFT")

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert last.recorded.trades[0].asset == "MSFT"
    assert "Took " not in last.reply


# --- 不交给模型的名字 --- ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("coin", "ending"),
    [
        ("TSLA", RecordEnding.NOTHING_TO_SEND),
        ("狗狗币", RecordEnding.NOTHING_TO_SEND),
        ("USDT", RecordEnding.NOTHING_TO_SEND),
        ("Microsoft", RecordEnding.SENT),
    ],
)
def test_a_code_a_shielded_coin_money_or_the_ledgers_own_name_is_not_handed_over(
    coin: str, ending: RecordEnding
) -> None:
    """TSLA、狗狗币、USDT 这三种名字不交给模型，一次也不问，也无单可发。
    账本里的英文名 Microsoft 同样不问模型，照常记成 MSFT。
    """
    words = said_as(coin)
    model = model_for(words, [row_of(coin)])

    (said,) = talk(model, words)

    assert model.picks.calls == []
    assert said.recorded is not None and said.recorded.ending is ending
    assert said.recorded.progress.picks == ()
    if coin in ("TSLA", "狗狗币"):
        (left,) = said.recorded.left_out
        assert left.why is LeftOut.NOT_IN_LEDGER
    if coin == "Microsoft":
        assert said.recorded.trades[0].asset == "MSFT"


def test_a_ledger_of_more_than_five_hundred_assets_traded_is_not_handed_over() -> None:
    """账本里除 USD 外有 501 个股票资产，比清单上限多一个。
    应该不叫模型，追问是哪个资产，原因记为清单太长。
    """
    assets = [
        Asset(
            id="usd", code="USD", name="US dollar", kind=AssetKind.CASH, pricing=Pricing.CAN_PRICE
        )
    ]
    assets += [
        Asset(
            id=f"a{number}",
            code=f"A{number}",
            name=f"Company {number}",
            kind=AssetKind.STOCK,
            pricing=Pricing.CANNOT_PRICE,
        )
        for number in range(MOST_LISTED + 1)
    ]
    words = said_as("微软")
    model = model_for(words, [row_of("微软")])

    (said,) = talk(model, words, ledger=FakeLedger(assets=assets, trades=()))

    assert model.picks.calls == []
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    (found,) = said.recorded.progress.picks
    assert found.miss is PickMiss.LIST_TOO_LONG


# --- 截图，和记账页 --- -----------------------------------------------------------------------


def test_a_screenshots_text_is_picked_from_as_well() -> None:
    """截图读出的文字「2股微软」，也走同样的挑选。
    应该记成 MSFT 并发给账本，回复里说这个词被换成了 MSFT。
    """
    text = said_as("微软")
    model = RoutedModel(
        screen=[screened(("spot_trade", text.split("，")[0]))],
        extraction=[table(row_of("微软"))],
        picks=[pick("微软", "MSFT")],
    )
    shot = ScreenshotText(reading=PictureRead(text=text, version="read-1", calls=()), text=text)

    said = say_from_reading(
        AssistantChat(),
        shot,
        model=model,
        ledger=demo_ledger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
    )

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    assert said.recorded.trades[0].asset == "MSFT"
    assert picked_line("微软", "MSFT", "Microsoft") in said.reply


def test_the_record_pages_way_never_hands_a_name_over() -> None:
    """记账页那条路用内置币表，不交名字给模型。
    应该一次也没叫模型挑选，没有挑选记录，步骤里也没有挑选这一步。
    """
    words = said_as("微软")
    model = model_for(words, [row_of("微软")], picks=[pick("微软", "MSFT")])

    progress = recording.start(
        words, model, now=INVENTED_NOW, zone=INVENTED_ZONE, assets=BUILT_IN_ASSETS
    )

    assert model.picks.calls == []
    assert progress.picks == ()
    assert all(call.step is not Step.ASSET_PICK for call in progress.calls)


def test_with_picking_left_off_the_ledgers_table_never_hands_a_name_over() -> None:
    """用账本做的资产表，但没打开挑选开关。
    应该一次也没叫模型挑选，也没有挑选记录。
    """
    words = said_as("微软")
    model = model_for(words, [row_of("微软")], picks=[pick("微软", "MSFT")])
    table_made = table_of(DEMO_ASSETS)
    assert table_made is not None

    progress = recording.start(
        words, model, now=INVENTED_NOW, zone=INVENTED_ZONE, assets=table_made
    )

    assert model.picks.calls == []
    assert progress.picks == ()
