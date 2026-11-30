"""这个文件测助手的一轮：模型一步步叫工具，直到用文字回答。
每个调用先被判断，才去问账本；错的一步要让模型看到，连错两步就停。
中间有一步没错，错的次数重新数；最多问模型六次。模型或账本出错，这一轮也停。
交回的聊天里存着每个调用和结果，下一轮能接着用。用的是假模型和假账本，话都是编的。
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from ledger_hand.assistant.judging import MisstepKind
from ledger_hand.assistant.outcome import (
    STEP_LIMIT_REPLY,
    TWO_MISSTEPS_REPLY,
    Chat,
    Ending,
    NotRunCall,
    RefusedCall,
    TakenCall,
    TurnResult,
)
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.flows.assisting import take_turn
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import (
    LedgerError,
    LedgerErrorKind,
    LedgerPort,
    Message,
    ModelError,
    ModelErrorKind,
    Role,
    ToolCall,
    ToolCallTurn,
    ToolReply,
    ToolResult,
)
from tests.assistant.test_results import trades_text
from tests.fakes.scripted_model import ScriptedModel, Step, scripted_record

HOLDINGS = "我现在手里有哪些币"


def calls(*pairs: tuple[str, dict[str, object]], text: str = "") -> ToolReply:
    return ToolReply(
        text=text,
        calls=tuple(ToolCall(name=name, arguments=arguments) for name, arguments in pairs),
        record=scripted_record(),
    )


def turn(
    steps: list[Step],
    said: str = HOLDINGS,
    *,
    chat: Chat | None = None,
    ledger: LedgerPort | None = None,
    max_steps: int = 6,
) -> tuple[TurnResult, ScriptedModel]:
    model = ScriptedModel(steps)
    result = take_turn(
        chat or Chat(),
        said,
        model=model,
        ledger=ledger or FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=max_steps,
    )
    return result, model


def test_a_read_tool_is_run_and_its_result_handed_to_the_model_which_answers() -> None:
    """模型叫查持仓，程序去查账本并把结果交回，模型再用文字回答，一轮答完。
    结果里的资产按 ADA、BTC、ETH、MSFT 排。第二次发给模型的对话，开头是带当前时间的说明，
    末尾是查持仓的结果。第一次请求里一共给了模型 8 个工具。
    """
    ledger = FakeLedger()

    result, model = turn(
        [calls(("get_positions", {})), "You hold BTC, ETH, ADA and MSFT."], ledger=ledger
    )

    assert result.ending is Ending.ANSWERED
    assert result.reply == "You hold BTC, ETH, ADA and MSFT."
    assert ledger.calls == ["positions"]
    (first, second) = result.steps
    (taken,) = first.calls
    assert isinstance(taken, TakenCall)
    assert taken.tool is ToolName.GET_POSITIONS
    assert [entry["asset"] for entry in json.loads(taken.result)["positions"]] == [
        "ADA",
        "BTC",
        "ETH",
        "MSFT",
    ]
    sent = model.calls[1].items
    assert sent[0] == Message(Role.SYSTEM, sent[0].content)  # type: ignore[union-attr]
    assert "2026-11-24 (Tuesday) 23:55" in sent[0].content  # type: ignore[union-attr]
    assert sent[-1] == ToolResult(name="get_positions", content=taken.result)
    assert len(model.calls[0].tools) == 8


def test_an_unknown_tool_then_a_call_off_its_schema_stop_the_turn_after_two_steps() -> None:
    """模型先叫了没有的工具 `place_order`，又用不在选项里的值叫 `list_trades`（方向写 bought）。
    连错两步，这一轮停下，回复是固定的那句。模型只被问了两次，账本一次没问。
    两步的错分别是「没有这个工具」和「不是可选的值」。
    """
    ledger = FakeLedger()

    result, model = turn(
        [calls(("place_order", {})), calls(("list_trades", {"side": "bought"}))], ledger=ledger
    )

    assert result.ending is Ending.TWO_MISSTEPS
    assert result.reply == TWO_MISSTEPS_REPLY
    assert len(model.calls) == 2
    assert ledger.calls == []
    kinds = []
    for step in result.steps:
        (refused,) = step.calls
        assert isinstance(refused, RefusedCall)
        assert refused.misstep.detail
        assert json.loads(refused.result)["problem"] == refused.misstep.detail
        kinds.append(refused.misstep.kind)
    assert kinds == [MisstepKind.UNKNOWN_TOOL, MisstepKind.NOT_A_CHOICE]


@pytest.mark.parametrize(
    "wrong",
    [
        ("place_order", {}),
        ("list_trades", {"from_date": "2026-10-06"}),
        ("propose_trade_update", {"field": "fee"}),
        ("list_trades", {"period": "2023-10-06"}),
    ],
    ids=["unknown tool", "unknown argument", "required argument missing", "not copied"],
)
def test_each_kind_of_wrong_step_is_shown_to_the_model_and_asks_nothing_of_the_ledger(
    wrong: tuple[str, dict[str, object]],
) -> None:
    """四种错的一步各跑一次：叫没有的工具，用没有的参数，缺必填的参数，写没照抄的日期。
    每种都应该被拒绝，拒绝的结果交给模型看。账本一次没问，模型随后答完。
    """
    ledger = FakeLedger()

    result, model = turn([calls(wrong), "Sorry."], "10月6号那天我都做了什么交易", ledger=ledger)

    assert result.ending is Ending.ANSWERED
    assert ledger.calls == []
    (refused,) = result.steps[0].calls
    assert isinstance(refused, RefusedCall)
    assert model.calls[1].items[-1] == ToolResult(name=wrong[0], content=refused.result)


def test_a_date_the_model_wrote_itself_is_judged_not_copied() -> None:
    """用户说「10月6号」，模型自己写了日期 2023-10-06。这不是用户说的话。
    应该判成「没照抄」，说明里写着没有照用户说的话抄。
    """
    result, _ = turn(
        [calls(("list_trades", {"period": "2023-10-06"})), "Sorry."],
        "10月6号那天我都做了什么交易",
    )

    (refused,) = result.steps[0].calls
    assert isinstance(refused, RefusedCall)
    assert refused.misstep.kind is MisstepKind.NOT_COPIED
    assert "not copied from what the user said" in refused.misstep.detail


def test_figures_handed_to_the_recording_tool_are_dropped_not_a_wrong_step() -> None:
    """用户用英文说买了 0.02 BTC、成交价 94900。模型叫记账工具时自己带了数量和成交价。
    这两样被去掉，不算错的一步，结果里没有 0.02 和 94900。
    账本一次没问，这一轮转去记账，模型只问了一次。
    """
    ledger = FakeLedger()
    said = "Bought 0.02 BTC at 94900 on Binance at 9:40 this morning, fee 2 USDT."

    result, model = turn(
        [calls(("propose_trade_add", {"quantity": "0.02", "price": "94900"}))],
        said,
        ledger=ledger,
    )

    (taken,) = result.steps[0].calls
    assert isinstance(taken, TakenCall)
    assert not result.steps[0].wrong
    assert taken.tool is ToolName.PROPOSE_TRADE_ADD
    assert taken.dropped == ("quantity", "price")
    assert "0.02" not in taken.result and "94900" not in taken.result
    assert ledger.calls == []
    assert result.ending is Ending.RECORDING
    assert len(model.calls) == 1


def test_a_field_a_tool_with_arguments_does_not_know_is_still_a_wrong_step() -> None:
    """模型给 `list_trades` 写了它没有的参数 `from_date`。
    应该判成「没有这个参数」，这一步算错。
    """
    result, _ = turn(
        [calls(("list_trades", {"from_date": "2026-10-06"})), "Sorry."],
        "10月6号那天我都做了什么交易",
    )

    (refused,) = result.steps[0].calls
    assert isinstance(refused, RefusedCall)
    assert refused.misstep.kind is MisstepKind.UNKNOWN_ARGUMENT
    assert result.steps[0].wrong


def test_a_right_step_between_two_wrong_ones_starts_the_count_again() -> None:
    """模型的步骤是错、对、错、答。中间有一步对，错的次数重新数，没有连错两步。
    这一轮应该答完，模型被问了四次。
    """
    result, model = turn(
        [
            calls(("place_order", {})),
            calls(("list_assets", {})),
            calls(("place_order", {})),
            "Done.",
        ]
    )

    assert result.ending is Ending.ANSWERED
    assert len(model.calls) == 4
    assert [step.wrong for step in result.steps] == [True, False, True, False]


def test_six_right_steps_and_no_answer_stop_at_the_step_limit() -> None:
    """模型一直查资产清单，从不回答（剧本里备了 7 步）。
    问到第 6 次就停，回复是「到了步数上限」那句，还剩 1 步没用。
    """
    result, model = turn([calls(("list_assets", {}))] * 7)

    assert result.ending is Ending.STEP_LIMIT
    assert result.reply == STEP_LIMIT_REPLY
    assert len(model.calls) == 6
    assert model.steps_left == 1


def test_several_calls_in_one_step_are_run_in_order_and_count_as_one_ask() -> None:
    """模型一步里叫了三个：资产清单，没有的工具 `place_order`，持仓。
    前后两个照常执行，中间那个被拒绝，这一步算错。三个按顺序处理，只算问模型一次。
    账本被问了资产清单和持仓两下，模型总共问了两次。
    """
    ledger = FakeLedger()

    result, model = turn(
        [calls(("list_assets", {}), ("place_order", {}), ("get_positions", {})), "Done."],
        ledger=ledger,
    )

    assert ledger.calls == ["list_assets", "positions"]
    assert [type(call).__name__ for call in result.steps[0].calls] == [
        "TakenCall",
        "RefusedCall",
        "TakenCall",
    ]
    assert result.steps[0].wrong
    assert len(model.calls) == 2
    assert [item.name for item in model.calls[1].items if isinstance(item, ToolResult)] == [
        "list_assets",
        "place_order",
        "get_positions",
    ]


def test_a_step_with_two_changes_goes_on_with_the_first_and_does_not_run_the_other() -> None:
    """模型一步里要删又要改（删这一笔，又改它的手续费）。
    只接着办第一个（删），第二个没执行，状态是 `not_run`。
    账本一次没问，这一轮转去改删流程，模型只问了一次。
    """
    ledger = FakeLedger()

    result, model = turn(
        [
            calls(
                ("propose_trade_delete", {"period": "10月6号"}),
                ("propose_trade_update", {"field": "fee", "new_value": "0.000009"}),
            ),
            "Not yet.",
        ],
        "把10月6号那笔的手续费改成0.000009，或者删掉",
        ledger=ledger,
    )

    assert ledger.calls == []
    assert result.ending is Ending.EDITING
    assert len(model.calls) == 1
    first, second = result.steps[0].calls
    assert isinstance(first, TakenCall)
    assert first.call.name == "propose_trade_delete"
    assert isinstance(second, NotRunCall)
    assert json.loads(second.result)["status"] == "not_run"


def test_the_status_of_a_proposal_when_the_chat_has_none_and_when_it_has_one() -> None:
    """问提议的状态。聊天里还没有提议时，回答状态是 `no_proposal`。
    聊天里有一个刚提出的删除提议时，回答带着这个提议的编号，状态是 `pending`。
    """
    ledger = FakeLedger()
    none_yet, _ = turn([calls(("get_proposal_status", {})), "None."], ledger=ledger)
    (proposal,) = ledger.propose_delete("t-03", "delete it").proposal_ids

    with_one, _ = turn(
        [calls(("get_proposal_status", {})), "Pending."],
        chat=Chat(proposals=((proposal,),)),
        ledger=ledger,
    )

    (no_proposal,) = none_yet.steps[0].calls
    (status,) = with_one.steps[0].calls
    assert json.loads(no_proposal.result)["status"] == "no_proposal"
    assert json.loads(status.result) == {"proposal": proposal, "status": "pending"}


def test_a_model_failure_stops_the_turn() -> None:
    """模型连不上。这一轮以「模型出错」结束，带着那个错误，回复是空的。"""
    failure = ModelError(ModelErrorKind.UNREACHABLE, "not running")

    result, _ = turn([failure])

    assert result.ending is Ending.MODEL_FAILED
    assert result.failure is failure
    assert result.reply == ""


def test_a_ledger_that_cannot_be_reached_stops_the_turn() -> None:
    """账本连不上（错误码 offline）。这一轮以「账本出错」结束，带着那个错误，模型只被问了一次。"""
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "offline", "The ledger is not open.")

    result, model = turn([calls(("get_positions", {}))], ledger=FakeLedger(failure=failure))

    assert result.ending is Ending.LEDGER_FAILED
    assert result.failure is failure
    assert len(model.calls) == 1


def test_a_ledger_that_does_not_know_a_proposal_is_told_to_the_model() -> None:
    """聊天里记着提议 proposal-9，账本却不认识它。
    把「找不到这个提议」（`proposal_not_found`）告诉模型，模型答完，这一轮正常结束。
    """
    result, _ = turn(
        [calls(("get_proposal_status", {})), "No such proposal."],
        chat=Chat(proposals=(("proposal-9",),)),
    )

    (taken,) = result.steps[0].calls
    assert json.loads(taken.result)["code"] == "proposal_not_found"
    assert result.ending is Ending.ANSWERED


def test_the_next_turn_is_handed_the_calls_and_the_trades_listed_before() -> None:
    """上一轮列出了 10 月 6 号的 t-05、t-06 两笔。用户接着说「第二笔的手续费改成0.000002」。
    发给模型的对话开头应该带着上一轮的调用和结果，其中有 t-06。这一轮转去改删流程。
    """
    day = date(2026, 10, 6)
    two = FakeLedger().list_trades(TradeFilter(first_day=day, last_day=day)).trades
    listed = trades_text(two)
    assert [trade.id for trade in two] == ["t-05", "t-06"]
    first = Chat(
        items=(
            Message(Role.USER, "10月6号那天我都做了什么交易"),
            ToolCallTurn(text="", calls=(ToolCall(name="list_trades", arguments={}),)),
            ToolResult(name="list_trades", content=listed),
            Message(Role.ASSISTANT, "Two trades: t-05 and t-06."),
        )
    )

    result, model = turn(
        [
            calls(
                (
                    "propose_trade_update",
                    {"trade": "第二笔", "field": "fee", "new_value": "0.000002"},
                )
            ),
            "Not yet.",
        ],
        "第二笔的手续费改成0.000002",
        chat=first,
    )

    sent = model.calls[0].items
    assert sent[1:5] == first.items
    assert ToolResult(name="list_trades", content=listed) in sent
    assert "t-06" in next(item.content for item in sent if isinstance(item, ToolResult))
    assert isinstance(result.steps[0].calls[0], TakenCall)
    assert result.chat.items[: len(first.items)] == first.items
    assert result.ending is Ending.EDITING


def test_the_chat_handed_back_holds_the_turns_calls_and_results() -> None:
    """模型查了一次资产清单再回答。交回的聊天依次是：用户的话，调用，结果，回答。
    聊天里记着用户说过的话。
    """
    result, _ = turn([calls(("list_assets", {})), "Six assets."])

    kinds = [type(item).__name__ for item in result.chat.items]
    assert kinds == ["Message", "ToolCallTurn", "ToolResult", "Message"]
    assert result.chat.user_said == (HOLDINGS,)


def test_figures_given_to_a_tool_that_takes_none_never_reach_the_model_again() -> None:
    """用户说「查一下 0.02 BTC 的持仓」，模型给查持仓的调用带了数量和成交价 94900，这个工具不收数。
    这一步照常执行，原来写的参数留在步骤记录里。
    之后发给模型的对话里，那个调用没有任何参数，聊天里也找不到 94900。
    """
    said = "查一下 0.02 BTC 的持仓"

    result, model = turn(
        [calls(("get_positions", {"quantity": "0.02", "price": "94900"})), "Done."], said
    )

    (taken,) = result.steps[0].calls
    assert dict(taken.call.arguments) == {"quantity": "0.02", "price": "94900"}
    later = model.calls[1].items
    kept = [item for item in later if isinstance(item, ToolCallTurn)]
    assert kept == [ToolCallTurn(text="", calls=(ToolCall(name="get_positions", arguments={}),))]
    assert "94900" not in repr(later)
    assert "94900" not in repr(result.chat.items)
