"""这个文件测用户通过助手改或删一笔买卖的整条流程。
模型只说出是哪一笔（时间、资产、买卖方向）、改哪一项、新值是什么。
程序自己去找那一笔，几笔符合就追问选哪一笔（超过 10 笔就请用户说具体些），再读新值。
数量、成交价、成交金额对不上时，问跟着改哪一个，最后发出提案。
它存在是为了防找错买卖、新值读错，或没有用户确认就动了账本。
用的是假模型和假账本，句子都是编的。
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.assistant import edit_words
from ledger_hand.assistant.outcome import Ending, NotRunCall, RefusedCall, TakenCall
from ledger_hand.core.ledger_records import TradeFacts, TradeFilter
from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.flows.conversation import AssistantChat, Route, Said, say
from ledger_hand.flows.editing import Choosing, EditEnding, EditKind, Picking
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_TRADES, INVENTED_ZONE
from ledger_hand.ports import Message, Role, ToolCall, ToolReply
from tests.fakes.scripted_model import ScriptedModel, Step, scripted_record

BOOK = dict(INVENTED_TRADES)


def calls(*pairs: tuple[str, dict[str, object]]) -> ToolReply:
    """这个函数造一次模型回复，里面带着依次要执行的几个工具调用。"""
    return ToolReply(
        text="",
        calls=tuple(ToolCall(name=name, arguments=arguments) for name, arguments in pairs),
        record=scripted_record(),
    )


def delete(**arguments: object) -> ToolReply:
    """这个函数造一次模型回复：要删除一笔买卖，条件由参数给。"""
    return calls(("propose_trade_delete", arguments))


def update(**arguments: object) -> ToolReply:
    """这个函数造一次模型回复：要修改一笔买卖，条件和新值由参数给。"""
    return calls(("propose_trade_update", arguments))


def talk(
    *said: str, steps: list[Step], ledger: FakeLedger | None = None
) -> tuple[list[Said], ScriptedModel, FakeLedger]:
    """这个函数让用户依次说几句话，返回每句的回应、假模型和假账本。"""
    model = ScriptedModel(steps)
    ledger = ledger or FakeLedger()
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


def proposed(ledger: FakeLedger) -> list[str]:
    """这个函数列出账本被调用过的提案类方法。"""
    return [call for call in ledger.calls if call.startswith("propose_")]


def book(ledger: FakeLedger) -> list[tuple[str, TradeFacts]]:
    """这个函数列出账本现在的全部买卖：编号和内容。"""
    return [(trade.id, trade.facts) for trade in ledger.list_trades(TradeFilter()).trades]


# --- 一下子就找到 -----------------------------------------------------------------------


def test_the_only_trade_of_a_day_is_proposed_for_deletion_and_the_book_is_unchanged() -> None:
    """用户说「把9月25号那笔ADA删掉」，那天只有一笔。
    应该对这笔（t-03）发出删除提案，账本里的买卖还没变，提案在等确认。
    回复里没有这笔的数量 640，模型只被叫了一次。
    """
    (said,), model, ledger = talk(
        "把9月25号那笔ADA删掉",
        steps=[delete(period="9月25号", asset="ADA")],
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.SENT
    sent = said.edit_sent
    assert sent is not None
    assert (sent.kind, sent.trade) == (EditKind.DELETE, "t-03")
    assert ledger.proposal_status(sent.proposal).status is ProposalStatus.PENDING
    assert said.state.chat.proposals == ((sent.proposal,),)
    assert said.sent is None
    assert said.well_ended
    assert len(model.calls) == 1
    assert book(ledger) == list(INVENTED_TRADES)
    assert sent.proposal in said.reply
    assert "640" not in said.reply
    assert said.edited.before is not None and said.edited.before.facts.quantity == Decimal("640")


def test_a_change_called_without_listing_first_still_finds_the_one_trade() -> None:
    """模型没先查列表，直接要把 9月25号那笔 ADA 的平台改成 Binance。
    程序自己查账本找到这一笔（t-03）。新的平台是 Binance。
    改前改后的对比在页面的表里，回复里没有。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )

    assert ledger.calls[:1] == ["list_assets"]
    assert "list_trades" in ledger.calls
    assert said.edit_sent is not None
    assert said.edit_sent.trade == "t-03"
    assert said.edited is not None
    after = said.edited.after
    assert after is not None
    assert after == dataclasses.replace(BOOK["t-03"], platform="Binance")
    assert "<- changed" not in said.reply
    assert "  platform | OKX | Binance  <- changed" in edit_words.change_lines(
        said.edited.before, said.edited.after
    )


def test_the_ledger_holds_the_proposal_and_nothing_else_moves_until_it_is_saved() -> None:
    """删除提案发出后，账本里还有 11 笔买卖。
    账本保存这个提案后，t-03 才从账本里消失。
    """
    (said,), _, ledger = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])
    assert said.edit_sent is not None
    assert len(book(ledger)) == 11

    ledger.save(said.edit_sent.proposal)

    assert "t-03" not in dict(book(ledger))


def test_the_turn_ends_with_the_program_words_and_a_result_after_every_call() -> None:
    """模型一次回了三个调用：查列表、删除、改备注。
    只有删除被执行并发出，另两个没有执行。
    三个调用各有一条结果，回复说明改备注这一项没做。
    """
    (said,), _, _ = talk(
        "把9月25号那笔ADA删掉",
        steps=[
            calls(
                ("list_trades", {"period": "9月25号"}),
                ("propose_trade_delete", {"period": "9月25号", "asset": "ADA"}),
                (
                    "propose_trade_update",
                    {"period": "9月25号", "field": "note", "new_value": "删掉"},
                ),
            )
        ],
    )

    assert said.turn is not None
    assert said.turn.ending is Ending.EDITING
    read, taken, other = said.turn.steps[0].calls
    assert isinstance(read, NotRunCall)
    assert isinstance(other, NotRunCall)
    assert isinstance(taken, TakenCall)
    assert json.loads(taken.result)["status"] == "sent"
    results = [item for item in said.state.chat.items if not isinstance(item, Message)]
    assert len(results) == 4
    assert said.state.chat.items[-1] == Message(Role.ASSISTANT, said.reply)
    assert "this was not done: changing the note to '删掉'" in said.reply


# --- 不止一笔 ---------------------------------------------------------------------------


def test_two_trades_of_a_day_are_listed_and_the_second_answer_picks_the_second() -> None:
    """10月6号有两笔：t-05 的 BTC 和 t-06 的 ETH。
    用户要改手续费，应该先列出两笔问选哪一笔，答「第二笔」后对 t-06 发出提案。
    新手续费是 0.000009，其余各项和原话不变。
    """
    (first, second), model, ledger = talk(
        "把10月6号那笔的手续费改成0.000009",
        "第二笔",
        steps=[update(period="10月6号", field="fee", new_value="0.000009")],
    )

    assert first.edited is not None
    assert first.edited.ending is EditEnding.PICKING
    assert first.edit_sent is None
    assert proposed(ledger) == ["propose_update"]
    assert isinstance(first.state.editing, Picking)
    assert first.state.editing.trades == ("t-05", "t-06")
    assert "1. 2026-10-06 11:48" in first.reply
    assert "2. 2026-10-06 16:25" in first.reply
    assert second.route is Route.ANSWER
    assert len(model.calls) == 1
    assert second.edit_sent is not None
    assert second.edit_sent.trade == "t-06"
    assert second.edited is not None
    after = second.edited.after
    assert after is not None
    assert str(after.fee) == "0.000009"
    assert after == dataclasses.replace(BOOK["t-06"], fee=Decimal("0.000009"))
    assert after.raw_text.encode() == BOOK["t-06"].raw_text.encode()
    assert second.state.editing is None
    assert second.state.chat.proposals == ((second.edit_sent.proposal,),)
    assert second.state.chat.items[-2:] == (
        Message(Role.USER, "第二笔"),
        Message(Role.ASSISTANT, second.reply),
    )


def test_a_number_out_of_the_list_asks_the_same_question_again() -> None:
    """清单里只有两笔，用户却答「第三笔」。
    应该说清单里没有第 3 笔，再问一次。
    用户改答「the first one」后，对 t-05 发出一次删除提案。
    """
    (_, again, picked), _, ledger = talk(
        "把10月6号那笔删掉",
        "第三笔",
        "the first one",
        steps=[delete(period="10月6号")],
    )

    assert again.edited is not None
    assert again.edited.ending is EditEnding.PICKING
    assert "There is no trade 3 in the list" in again.reply
    assert isinstance(again.state.editing, Picking)
    assert picked.edit_sent is not None
    assert picked.edit_sent.trade == "t-05"
    assert proposed(ledger) == ["propose_delete"]


def test_cancel_drops_what_waits() -> None:
    """用户被问选哪一笔时说「取消」。
    应该回固定的取消的话，没有在等的追问，也没有提案。
    """
    (_, cancelled), _, ledger = talk("把10月6号那笔删掉", "取消", steps=[delete(period="10月6号")])

    assert cancelled.edited is not None
    assert cancelled.edited.ending is EditEnding.CANCELLED
    assert cancelled.reply == edit_words.CANCELLED
    assert cancelled.state.editing is None
    assert proposed(ledger) == []


def test_a_trade_given_by_the_model_is_dropped_and_no_wrong_step() -> None:
    """模型在删除调用里多给了一个买卖编号 t-06。
    程序不采用它，仍按日期去找，停在追问选哪一笔，没有提案发出。
    """
    (said,), _, ledger = talk("把10月6号那笔删掉", steps=[delete(period="10月6号", trade="t-06")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.PICKING
    assert proposed(ledger) == []


def test_the_trade_picked_is_looked_up_again_and_taken_as_it_stands_now() -> None:
    """追问选哪一笔之后，账本里第 2 笔的备注被改成了「checked」。
    用户答「2」后，应该按账本现在的样子取这一笔：删除前的备注是「checked」。
    """
    ledger = FakeLedger()
    (first,), _, _ = talk("把10月6号那笔删掉", steps=[delete(period="10月6号")], ledger=ledger)
    saved = ledger.propose_update(
        "t-06", dataclasses.replace(BOOK["t-06"], note="checked"), "note checked"
    )
    ledger.save(saved.proposal_ids[0])

    model = ScriptedModel([])
    said = say(
        first.state,
        "2",
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert said.edit_sent is not None
    assert said.edited is not None
    assert said.edited.before is not None
    assert said.edited.before.facts.note == "checked"


def test_a_trade_gone_before_the_answer_is_said_to_be_gone() -> None:
    """追问选哪一笔之后，第 2 笔已被删掉并保存。
    用户答「第二笔」，应该回「那笔已不在账本里」的固定话，不发提案。
    """
    ledger = FakeLedger()
    (first,), _, _ = talk(
        "把10月6号那笔的备注改成ok",
        steps=[update(period="10月6号", field="note", new_value="ok")],
        ledger=ledger,
    )
    gone = ledger.propose_delete("t-06", "delete t-06")
    ledger.save(gone.proposal_ids[0])

    said = say(
        first.state,
        "第二笔",
        model=ScriptedModel([]),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert said.reply == edit_words.GONE
    assert said.edit_sent is None


def test_more_than_the_list_holds_asks_to_say_more_and_waits_for_nothing() -> None:
    """8月有 12 笔 ADA，比清单能列的多。
    应该只列 10 笔，请用户说得更具体，不再等回答，也没有提案。
    """
    start = datetime(2026, 8, 1, 9, 0, tzinfo=ZoneInfo(INVENTED_ZONE))
    many = [
        (
            f"t-{number:02d}",
            dataclasses.replace(BOOK["t-03"], occurred=start.replace(day=number)),
        )
        for number in range(1, 13)
    ]
    (said,), _, ledger = talk(
        "把8月那笔ADA删掉",
        steps=[delete(period="8月", asset="ADA")],
        ledger=FakeLedger(trades=many),
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOO_MANY
    assert len(said.edited.listed) == 10
    assert said.state.editing is None
    assert proposed(ledger) == []


# --- 没有条件，或没找到 -----------------------------------------------------------------


def test_no_condition_at_all_looks_up_nothing_and_asks_which_trade() -> None:
    """用户说「把那笔删掉」，模型只给了资产 BTC 和卖出，没有日期。
    应该不去账本查，回固定的话请用户说清是哪一笔。
    """
    (said,), _, ledger = talk("把那笔删掉", steps=[delete(asset="BTC", side="sell")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.NO_CONDITIONS
    assert said.reply == edit_words.NO_CONDITIONS
    assert "list_trades" not in ledger.calls


def test_nothing_found_says_what_was_looked_for_and_does_not_look_again() -> None:
    """用户要删 10月7号的 BTC，账本里没有。
    应该只查一次，回复写明找的是时间 2026-10-07、资产 BTC，没有提案。
    """
    (said,), _, ledger = talk("把10月7号那笔BTC删掉", steps=[delete(period="10月7号", asset="BTC")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.NOT_FOUND
    assert ledger.calls.count("list_trades") == 1
    assert "Time: 2026-10-07" in said.reply
    assert "Asset: BTC" in said.reply
    assert proposed(ledger) == []


def test_a_period_the_program_cannot_read_is_said_and_nothing_looked_up() -> None:
    """用户说「把11月初那笔删掉」，「11月初」程序读不懂。
    应该在回复里说出这个词，不去账本查。
    """
    (said,), _, ledger = talk("把11月初那笔删掉", steps=[delete(period="11月初")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOLD
    assert "11月初" in said.reply
    assert "list_trades" not in ledger.calls


# --- 时间不是用户的原话 -----------------------------------------------------------------


def test_a_year_the_model_wrote_is_a_wrong_step_and_nothing_is_looked_up() -> None:
    """模型把日期写成「2023-09-25」，用户说的是「9月25号」。
    这一步应该被拒绝，拒绝结果里带用户的原话，账本没被调用，模型被叫了两次。
    """
    (said,), model, ledger = talk(
        "把9月25号那笔ADA删掉",
        steps=[delete(period="2023-09-25", asset="ADA"), "Sorry."],
    )

    assert said.turn is not None
    (refused,) = said.turn.steps[0].calls
    assert isinstance(refused, RefusedCall)
    assert json.loads(refused.result)["user_said"] == "把9月25号那笔ADA删掉"
    assert ledger.calls == []
    assert len(model.calls) == 2


def test_the_year_written_twice_says_the_fixed_words_and_proposes_nothing() -> None:
    """模型两次都写「2023-09-25」。
    应该由程序回话：说明日期不能用，写出模型写的「2023-09-25」，账本没被调用。
    2026-11-27 起，日期没照抄时回复里这样说。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA删掉",
        steps=[
            delete(period="2023-09-25", asset="ADA"),
            delete(period="2023-09-25", asset="ADA"),
        ],
    )

    assert said.route is Route.TAKEOVER
    # 2026-11-27 起，日期没照抄时，回复里要说出模型写的和用户说的。
    assert said.reply.startswith('I could not use the date: the assistant wrote "2023-09-25"')
    assert "Dates are taken only as you said them" in said.reply
    assert ledger.calls == []
    assert said.state.chat.items[-1] == Message(Role.ASSISTANT, said.reply)


def test_a_wrong_year_then_the_users_words_goes_on() -> None:
    """模型第一次写了「2023-09-25」，第二次改回用户的「9月25号」。
    应该接着办，对 t-03 发出提案。
    """
    (said,), _, _ = talk(
        "把9月25号那笔ADA删掉",
        steps=[delete(period="2023-09-25", asset="ADA"), delete(period="9月25号", asset="ADA")],
    )

    assert said.edit_sent is not None
    assert said.edit_sent.trade == "t-03"


def test_a_new_value_not_copied_twice_asks_for_the_value_again() -> None:
    """用户说数量改成「六百四十一」，模型两次都写成 614，不是用户的话。
    应该回固定的话请用户再说一次新值，账本没被调用。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的数量改成六百四十一",
        steps=[
            update(period="9月25号", asset="ADA", field="quantity", new_value="614"),
            update(period="9月25号", asset="ADA", field="quantity", new_value="614"),
        ],
    )

    assert said.reply == edit_words.VALUE_AGAIN
    assert ledger.calls == []


def test_two_wrong_steps_with_nothing_to_go_on_keep_the_turns_words() -> None:
    """模型两次都用了不认识的参数名，没给出任何条件。
    应该由程序接管回话，没有改或删的结果，账本没被调用，这一轮不算正常结束。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA删掉",
        steps=[delete(when="9月25号"), delete(when="9月25号")],
    )

    assert said.route is Route.TAKEOVER
    assert said.edited is None
    assert said.recorded is None
    assert ledger.calls == []
    assert not said.well_ended


# --- 新值 -------------------------------------------------------------------------------


def test_a_new_quantity_out_of_step_offers_two_ways_worked_out_to_the_digit() -> None:
    """10月6号 BTC 的数量从 0.0082 改成 0.0081，数量乘成交价对不上成交金额。
    应该给出两种办法：成交金额变 501.714 USDT，或成交价变 62704.69135802 USDT。
    用户答「总额」后，数量 0.0081、成交价 61940、成交金额 501.714。
    """
    (first, second), _, ledger = talk(
        "把10月6号那笔BTC的数量改成0.0081",
        "总额",
        steps=[update(period="10月6号", asset="BTC", field="quantity", new_value="0.0081")],
    )

    assert first.edited is not None
    assert first.edited.ending is EditEnding.CHOOSING
    assert first.edit_sent is None
    assert proposed(ledger) == ["propose_update"]
    assert isinstance(first.state.editing, Choosing)
    assert "the total becomes 501.714 USDT" in first.reply
    assert "the price becomes 62704.69135802 USDT" in first.reply
    assert second.edited is not None
    after = second.edited.after
    assert after is not None
    assert (str(after.quantity), str(after.price), str(after.total)) == (
        "0.0081",
        "61940",
        "501.714",
    )
    assert after == dataclasses.replace(
        BOOK["t-05"], quantity=Decimal("0.0081"), total=Decimal("501.714")
    )
    assert after.quantity * after.price == after.total


def test_choosing_the_price_works_it_out_by_the_ledgers_rules() -> None:
    """同样的修改，用户答「2」选成交价跟着变。
    成交价应该是 62704.69135802，数量乘成交价和成交金额相差不超过 0.01。
    """
    (_, second), _, _ = talk(
        "把10月6号那笔BTC的数量改成0.0081",
        "2",
        steps=[update(period="10月6号", asset="BTC", field="quantity", new_value="0.0081")],
    )

    assert second.edited is not None
    after = second.edited.after
    assert after is not None
    assert str(after.price) == "62704.69135802"
    assert abs(after.quantity * after.price - after.total) <= Decimal("0.01")
    assert after == dataclasses.replace(
        BOOK["t-05"], quantity=Decimal("0.0081"), price=Decimal("62704.69135802")
    )


def test_an_unreadable_choice_asks_again_and_waits() -> None:
    """用户被问跟着改哪一个，却答「随便」。
    应该再问一次，仍在等回答，没有提案。
    """
    (_, again), _, ledger = talk(
        "把10月6号那笔BTC的数量改成0.0081",
        "随便",
        steps=[update(period="10月6号", asset="BTC", field="quantity", new_value="0.0081")],
    )

    assert again.edited is not None
    assert again.edited.ending is EditEnding.CHOOSING
    assert isinstance(again.state.editing, Choosing)
    assert proposed(ledger) == []


def test_a_pick_followed_by_a_choice_waits_for_one_thing_at_a_time() -> None:
    """10月6号有两笔，用户要改数量。
    应该先等选哪一笔，答「1」后等选哪一项跟着改，答「price」后发出提案。
    前两步里没有记新买卖的追问在等。
    """
    (first, second, third), _, _ = talk(
        "把10月6号那笔的数量改成0.0081",
        "1",
        "price",
        steps=[update(period="10月6号", field="quantity", new_value="0.0081")],
    )

    assert isinstance(first.state.editing, Picking)
    assert first.state.recording is None
    assert isinstance(second.state.editing, Choosing)
    assert second.state.recording is None
    assert third.state.editing is None
    assert third.edit_sent is not None


def test_a_change_that_keeps_the_amounts_in_step_is_sent_without_a_question() -> None:
    """10月21号 BTC 的成交金额改成 396.7249，数量和成交价仍对得上。
    应该不追问，直接对 t-08 发出提案。
    """
    (said,), _, _ = talk(
        "把10月21号那笔BTC的总额改成396.7249",
        steps=[update(period="10月21号", asset="BTC", field="total", new_value="396.7249")],
    )

    assert said.edit_sent is not None
    assert said.edit_sent.trade == "t-08"


def test_a_time_with_only_the_day_changes_nothing() -> None:
    """用户把时间改成「9月24号」，只有日期没有钟点。
    应该回话说要写时间（time of day），没有提案。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的时间改成9月24号",
        steps=[update(period="9月25号", asset="ADA", field="time", new_value="9月24号")],
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOLD
    assert "time of day" in said.reply
    assert proposed(ledger) == []


def test_a_time_with_the_day_and_the_clock_is_proposed() -> None:
    """用户把时间改成「9月24号20:37」。
    新的时间应该是 2026-09-24 20:37（编的账本的时区）。
    """
    (said,), _, _ = talk(
        "把9月25号那笔ADA的时间改成9月24号20:37",
        steps=[update(period="9月25号", asset="ADA", field="time", new_value="9月24号20:37")],
    )

    assert said.edited is not None
    after = said.edited.after
    assert after is not None
    assert after.occurred == datetime(2026, 9, 24, 20, 37, tzinfo=ZoneInfo(INVENTED_ZONE))


def test_a_unit_that_is_not_what_the_field_is_in_changes_nothing() -> None:
    """用户把手续费改成「0.3U」，单位 U 不是手续费这一格用的。
    应该回话说一次只改一项（one at a time），没有提案。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的手续费改成0.3U",
        steps=[update(period="9月25号", asset="ADA", field="fee", new_value="0.3U")],
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOLD
    assert "one at a time" in said.reply
    assert proposed(ledger) == []


def test_the_same_value_as_now_is_not_sent() -> None:
    """用户把平台改成「OKX」，而它本来就是 OKX。
    应该回「已经是这个值，没有要改的」，没有提案。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的平台改成OKX",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="OKX")],
    )

    assert said.reply == edit_words.NOTHING_TO_CHANGE
    assert proposed(ledger) == []


def test_a_number_that_may_hold_a_thousands_mark_is_not_taken() -> None:
    """用户把数量改成「1.500」，这个数可能带千位分隔的点。
    应该不采用，只回一段话（不追问），没有提案。
    """
    (said,), _, ledger = talk(
        "把9月25号那笔ADA的数量改成1.500",
        steps=[update(period="9月25号", asset="ADA", field="quantity", new_value="1.500")],
    )

    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOLD
    assert proposed(ledger) == []


def test_the_side_changed_by_its_word() -> None:
    """用户说「把11月19号那笔ETH改成卖出」。
    新的买卖方向应该是卖出。
    """
    (said,), _, _ = talk(
        "把11月19号那笔ETH改成卖出",
        steps=[update(period="11月19号", asset="ETH", field="side", new_value="卖出")],
    )

    assert said.edited is not None
    after = said.edited.after
    assert after is not None
    assert after.side is Side.SELL


# --- 账本的检查 -------------------------------------------------------------------------


def test_deleting_a_buy_a_later_sell_rests_on_is_turned_down_and_nothing_waits() -> None:
    """9月18号那笔 ETH 买入，后面有一笔卖出靠它。
    用户要删它，账本拒绝：卖出会超过持仓。
    应该回话说明，没有提案在等，账本里的买卖不变。
    """
    (said,), _, ledger = talk("把9月18号那笔ETH删掉", steps=[delete(period="9月18号", asset="ETH")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.LEDGER_REFUSED
    assert "sell would take out more than was held" in said.reply
    assert said.edit_sent is None
    assert said.state.chat.proposals == ()
    assert book(ledger) == list(INVENTED_TRADES)


# --- 前面说过的话 -----------------------------------------------------------------------


def test_the_asset_said_the_time_before_is_used_and_the_table_says_so() -> None:
    """用户先说「9月25号我买的ADA」，再说「把9月25号那笔删掉」，第二句没说资产。
    模型沿用第一句的 ADA，应该对 t-03 发出删除提案，回复里的查找条件写明 Asset: ADA。
    """
    model_steps: list[Step] = [
        calls(("list_trades", {"period": "9月25号", "asset": "ADA"})),
        "One ADA buy.",
        delete(period="9月25号", asset="ADA"),
    ]
    (_, said), _, _ = talk("9月25号我买的ADA", "把9月25号那笔删掉", steps=model_steps)

    assert said.edit_sent is not None
    assert said.edit_sent.trade == "t-03"
    assert "Asset: ADA" in said.reply


# --- 从更长的时间里截出来的一段 ---------------------------------------------------------

CUT_SENTENCE = "把9月13号那笔BTC的时间改成9月13号上午10点15分"


def test_a_month_cut_out_of_the_day_proposes_nothing_and_says_the_fixed_words() -> None:
    """用户说的是 9月13号，模型两次都只写「9月」，把日子丢了。
    应该回固定的话请用户带上日期再说，账本没被调用，没有提案。
    """
    cut = update(period="9月", asset="BTC", field="time", new_value="9月13号上午10点15分")
    (said,), _, ledger = talk(CUT_SENTENCE, steps=[cut, cut])

    assert said.reply == edit_words.PERIOD_AGAIN
    assert ledger.calls == []
    assert said.edit_sent is None


def test_a_month_cut_out_of_the_day_says_the_fixed_words_at_once() -> None:
    """同样模型只写了一次「9月」。
    应该马上回固定的话，不再等模型第二次，模型只被叫一次，账本没被调用。
    """
    cut = update(period="9月", asset="BTC", field="time", new_value="9月13号上午10点15分")
    (said,), model, ledger = talk(CUT_SENTENCE, steps=[cut])

    assert said.route is Route.MODEL
    assert said.reply == edit_words.PERIOD_AGAIN
    assert said.edited is not None
    assert said.edited.ending is EditEnding.TOLD
    assert len(model.calls) == 1
    assert ledger.calls == []
    assert proposed(ledger) == []


@pytest.mark.parametrize(
    ("sentence", "month"),
    [("把9月30号那笔BTC删掉", "9月"), ("把11月4号那笔ADA删掉", "11月")],
)
def test_other_days_cut_to_their_month_propose_nothing(sentence: str, month: str) -> None:
    """9月30号的 BTC 和 11月4号的 ADA，模型两次都只写月份。
    两种情况都应该回固定的话请用户带上日期，账本没被调用。
    """
    asset = "BTC" if "BTC" in sentence else "ADA"
    cut = delete(period=month, asset=asset)
    (said,), _, ledger = talk(sentence, steps=[cut, cut])

    assert said.reply == edit_words.PERIOD_AGAIN
    assert ledger.calls == []


def test_a_month_said_as_a_month_still_finds_its_trades() -> None:
    """用户说的就是「10月份那笔BTC」，模型写「10月」。
    应该照常去找，10月有不止一笔 BTC，所以追问选哪一笔。
    """
    (said,), _, _ = talk("把10月份那笔BTC删掉", steps=[delete(period="10月", asset="BTC")])

    assert said.edited is not None
    assert said.edited.ending is EditEnding.PICKING


@pytest.mark.parametrize(
    ("before", "sentence", "month", "asset"),
    [
        ("9月我都买了什么", "把9月13号那笔BTC删掉", "9月", "BTC"),
        ("11月我买了什么", "把11月4号那笔ADA删掉", "11月", "ADA"),
    ],
)
def test_a_month_said_before_does_not_make_a_cut_day_a_fair_copy(
    before: str, sentence: str, month: str, asset: str
) -> None:
    """用户先问过「9月我都买了什么」（另一种是 11月），再要删 9月13号那笔 BTC（11月4号那笔 ADA）。
    模型写的仍是月份，不能算对用户这句话的照抄。
    应该回固定的话请用户带上日期，没有提案。
    """
    steps: list[Step] = [
        calls(("list_trades", {"period": month})),
        "Here they are.",
        delete(period=month, asset=asset),
    ]
    (_, said), _, ledger = talk(before, sentence, steps=steps)

    assert said.reply == edit_words.PERIOD_AGAIN
    assert said.edit_sent is None
    assert proposed(ledger) == []


def test_a_month_said_before_still_finds_the_trade_when_this_sentence_names_no_time() -> None:
    """用户先说「9月我买的ADA」，再说「把那笔ADA删掉」，第二句没提时间。
    模型沿用 9月，应该找到 t-03 并发出删除提案。
    """
    steps: list[Step] = [
        calls(("list_trades", {"period": "9月", "asset": "ADA"})),
        "One ADA buy.",
        delete(period="9月", asset="ADA"),
    ]
    (_, said), _, _ = talk("9月我买的ADA", "把那笔ADA删掉", steps=steps)

    assert said.edit_sent is not None
    assert said.edit_sent.trade == "t-03"
