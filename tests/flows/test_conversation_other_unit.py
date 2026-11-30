"""这个文件测助手记账时的两件事。
一是数量用了别的单位的买卖会被扣下，二是其余提醒会逐条说出来。
例如「25U 的 ETH」，单位 U 不是 ETH，这笔不发，也不追问，回复里说明原因。
它存在是为了防止把 25 当成 25 个 ETH 记进账本。
记账页保持原样：数量照记、不扣下，只多一条提醒。
用的是假模型和假账本，句子、回复和买卖都是编的。
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.extraction.issues import IssueKind
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.progress import Stage, TradeStatus
from ledger_hand.flows.record_words import ENDING_WORDS, SPOKEN_REMINDERS
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.flows.recording import start
from ledger_hand.flows.reminder_words import reminder_text
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)

U25 = "今天下午3点OKX顺手25U买了点ETH，2,388一个，跟着BTC一起补仓"
U25_ROW = row(
    side="buy", coin="ETH", quantity="25U", price="2,388", time="今天下午3点", platform="OKX"
)
BTC = "今天上午9:40在币安买了0.02 BTC，价格94900 USDT，手续费2 USDT"
BTC_ROW = row(
    side="buy",
    coin="BTC",
    quantity="0.02 BTC",
    price="94900 USDT",
    fee="2 USDT",
    time="今天上午9:40",
    platform="币安",
)
ETH = "今天上午9:40在币安买了0.5 ETH，价格2388 USDT，手续费0 USDT"
ETH_ROW = row(
    side="buy",
    coin="ETH",
    quantity="0.5 ETH",
    price="2388 USDT",
    fee="0 USDT",
    time="今天上午9:40",
    platform="币安",
)


def talk(
    *said: str,
    rows: Sequence[dict[str, str]],
    answers: list[Step] = (),  # type: ignore[assignment]
    ledger: FakeLedger | None = None,
) -> tuple[list[Said], RoutedModel, FakeLedger]:
    """这个函数让用户依次说几句话，返回每一句的回应、假模型和假账本。"""
    ledger = FakeLedger() if ledger is None else ledger
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[0][:6]))],
        extraction=[table(*rows)],
        answers=answers,
    )
    state = AssistantChat()
    seen = []
    for words in said:
        result = say(
            state,
            words,
            model=model,
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
            max_steps=6,
        )
        seen.append(result)
        state = result.state
    return seen, model, ledger


# --- 数量用了别的单位 -------------------------------------------------------------------


def test_25u_of_eth_is_not_sent_nothing_is_asked_and_the_reply_says_why() -> None:
    """用户说「25U 买了点 ETH，2,388 一个」。
    应该不发、不追问：记下第 1 笔因数量用了别的单位（25，U）被扣下，账本只被问了清单。
    回复第二行说明原因，不再有进行中的记账。
    """
    (said,), model, ledger = talk(U25, rows=[U25_ROW])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = recorded.left_out
    assert (left.number, left.why, left.code) == (1, LeftOut.QUANTITY_IN_OTHER_UNIT, "ETH")
    assert (left.quantity, left.unit) == (Decimal("25"), "U")
    assert ledger.calls == ["list_assets"]
    assert model.questions.calls == [] and model.answers.calls == []
    lines = said.reply.splitlines()
    assert lines[0] == ENDING_WORDS[RecordEnding.NOTHING_TO_SEND]
    assert lines[1].startswith("Trade 1 was not sent: its quantity was said as 25 U")
    assert "U is not ETH" in lines[1]
    assert "in total" in lines[1]
    assert said.state.recording is None


def test_the_reminder_that_held_the_trade_back_is_not_said_twice() -> None:
    """25U 的买卖被扣下后，回复里不再重复说「单位不是这笔币」那条提醒。"""
    (said,), _, _ = talk(U25, rows=[U25_ROW])

    assert "a unit that is not the trade's coin" not in said.reply


def test_of_two_trades_the_one_in_another_unit_is_held_and_the_other_sent() -> None:
    """一句话两笔：25U 的 ETH 和 0.02 BTC。
    应该只发第 2 笔 BTC（0.02、USDT），第 1 笔被扣下，回复第二行说明。
    """
    (said,), _, ledger = talk(U25 + "；" + BTC, rows=[U25_ROW, BTC_ROW])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT
    assert recorded.numbers == (2,)
    (trade,) = recorded.trades
    assert (trade.asset, trade.quantity, trade.quote) == ("BTC", Decimal("0.02"), "USDT")
    (left,) = recorded.left_out
    assert (left.number, left.why) == (1, LeftOut.QUANTITY_IN_OTHER_UNIT)
    assert said.reply.splitlines()[1].startswith("Trade 1 was not sent:")
    assert ledger.calls == ["list_assets", "market_prices", "propose_add"]


def test_the_other_trade_is_still_asked_about_and_the_held_one_said_when_it_ends() -> None:
    """同样两笔，BTC 那笔没说手续费。
    应该先追问第 2 笔的手续费，这时不提被扣的第 1 笔。
    答「0」发出后，回复才说第 1 笔没发。
    """
    no_fee = dict(BTC_ROW, fee="")
    (first, second), _, _ = talk(
        U25 + "；" + BTC, "0", rows=[U25_ROW, no_fee], answers=[copied("0")]
    )

    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert first.reply.startswith("[Trade 2 of 2: fee]")
    assert "Trade 1 was not sent" not in first.reply
    assert second.recorded is not None and second.recorded.ending is RecordEnding.SENT
    assert second.reply.splitlines()[1].startswith("Trade 1 was not sent:")


def test_a_quantity_in_the_assets_own_unit_is_sent_with_nothing_more_said() -> None:
    """用户说买了 0.5 ETH，数量用的是 ETH 自己的单位。
    应该发出，回复只有结尾那一句，没有任何提醒。
    """
    (said,), _, _ = talk(ETH, rows=[ETH_ROW])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT
    (trade,) = recorded.trades
    assert (trade.asset, trade.quantity) == ("ETH", Decimal("0.5"))
    # 和没有提醒功能之前一样，回复只有结尾那一句。
    assert said.reply == ENDING_WORDS[RecordEnding.SENT]


def test_with_no_asset_said_a_unit_that_is_money_holds_the_trade_back() -> None:
    """用户说「25U」，没说买的是什么资产。
    单位 U 是钱，应该扣下这笔：不发、不追问，回复说 U 不是买卖的资产。
    """
    no_coin = dict(U25_ROW, coin="")
    (said,), model, _ = talk(U25, rows=[no_coin])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.NOTHING_TO_SEND
    (left,) = recorded.left_out
    assert (left.why, left.code, left.unit) == (LeftOut.QUANTITY_IN_OTHER_UNIT, None, "U")
    assert "U is not the asset traded" in said.reply
    assert model.questions.calls == []


def test_with_no_asset_said_a_unit_that_is_an_asset_is_asked_about_as_before() -> None:
    """用户说「0.1个BTC」，没说资产，单位 BTC 本身是资产。
    应该照旧追问是哪个资产，这笔还没结束。
    """
    passage = "今天上午9:40在币安买了0.1个BTC，价格94900 USDT，手续费0 USDT"
    no_coin = row(
        side="buy",
        quantity="0.1个BTC",
        price="94900 USDT",
        fee="0 USDT",
        time="今天上午9:40",
        platform="币安",
    )
    (said,), _, _ = talk(passage, rows=[no_coin])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.ASKING
    assert recorded.progress.trades[0].status is TradeStatus.OPEN
    assert said.reply.startswith("[Trade 1 of 1: asset]")


def test_a_trade_in_another_unit_that_is_also_money_traded_is_told_by_the_unit() -> None:
    """用户说用 25U 买了 USD，数量用别的单位，买的又是钱。
    应该按数量单位不对来扣下，不按把钱当资产买来算。
    """
    passage = "今天上午9:40在币安用25U买了USD，价格1 USDT，手续费0 USDT"
    money_row = row(
        side="buy",
        coin="USD",
        quantity="25U",
        price="1 USDT",
        fee="0 USDT",
        time="今天上午9:40",
        platform="币安",
    )
    (said,), _, _ = talk(passage, rows=[money_row])

    recorded = said.recorded
    assert recorded is not None
    (left,) = recorded.left_out
    assert left.why is LeftOut.QUANTITY_IN_OTHER_UNIT


# --- 其余的提醒 -------------------------------------------------------------------------


def test_a_number_no_trade_used_is_said_as_a_reminder_and_the_trade_still_sent() -> None:
    """用户说 0.02 BTC 的买入，末尾多了「第3次补仓」。
    应该照常发出，并附一条提醒：话里有没被任何一笔用上的数字 3。
    """
    passage = BTC + "，第3次补仓"
    (said,), _, _ = talk(passage, rows=[BTC_ROW])

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT
    (issue,) = recorded.progress.reminders
    assert issue.kind is IssueKind.NUMBERS_LEFT_OVER
    assert said.reply.splitlines() == [
        ENDING_WORDS[RecordEnding.SENT],
        f"Reminder: {reminder_text(issue)}",
    ]
    assert said.reply.splitlines()[1] == (
        "Reminder: the passage: numbers in the passage that no trade used; "
        "a trade may be missing: 3"
    )


def test_a_question_waiting_says_no_reminder() -> None:
    """同样的话但没说手续费，正在追问。
    这时回复里不说提醒。
    """
    no_fee = dict(BTC_ROW, fee="")
    (said,), _, _ = talk(BTC + "，第3次补仓", rows=[no_fee])

    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING
    assert "Reminder:" not in said.reply


def test_every_reminder_kind_is_said_unless_taken_off_the_list() -> None:
    """要说出来的提醒种类，和程序里全部的提醒种类一样。"""
    from ledger_hand.flows.progress import REMINDER_KINDS

    assert SPOKEN_REMINDERS == REMINDER_KINDS


# --- 记账页保留数量 ---------------------------------------------------------------------


def test_the_record_page_keeps_25u_as_the_quantity_and_only_reminds() -> None:
    """记账页收到同样的 25U 的话。
    应该仍把数量记成 25，这笔进入追问，提醒里有「单位不是这笔币」这一条。
    """
    model = RoutedModel(
        screen=[screened(("spot_trade", "今天下午3点"))], extraction=[table(U25_ROW)]
    )

    progress = start(U25, model, now=INVENTED_NOW, zone=INVENTED_ZONE, assets=BUILT_IN_ASSETS)

    assert progress.stage is Stage.ASKING
    (trade,) = progress.trades
    assert trade.status is TradeStatus.OPEN
    assert trade.draft.quantity == Decimal("25")
    assert IssueKind.UNIT_NOT_THE_COIN in {issue.kind for issue in progress.reminders}
