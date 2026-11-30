"""这个文件测助手记买卖时，手动试助手的脚本 `scripts/try_assistant.py` 打印什么。
每说一句，脚本打印这句走了哪条路，和一行说明有什么到了账本；送出的买卖照提议里的样子打印。
下一句话回答正在等的追问。`--save` 和 `--reject` 处理还在等的提议，并打印账本前后的样子。
假模型和假账本代替真的，句子都是编的。
"""

from __future__ import annotations

import io

import pytest

from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ToolCall, ToolReply
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.fakes.usdt_only import usdt_only_ledger
from tests.flows.scripted_flow import copied, row, screened, table

NO_FEE = "今天上午9:40在币安买了0.02 BTC，价格94900"
RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)


def recording_model(*tools: object, answers: tuple[str, ...] = ()) -> RoutedModel:
    """这个函数造一个假模型，把那句话读成买 0.02 BTC、成交价 94900，没说手续费。"""
    return RoutedModel(
        tools=[RECORD, *tools],  # type: ignore[list-item]
        screen=[screened(("spot_trade", "买了0.02 BTC"))],
        extraction=[
            table(
                row(
                    side="buy",
                    coin="BTC",
                    quantity="0.02 BTC",
                    price="94900",
                    time="今天上午9:40",
                    platform="币安",
                )
            )
        ],
        answers=list(answers),
    )


def run(arguments: list[str], model: RoutedModel, ledger: FakeLedger) -> tuple[int, str]:
    """这个函数用 `arguments`、假模型和 `ledger` 跑一遍脚本，返回状态码和打印的全部文字。"""
    out = io.StringIO()
    status = try_assistant.main(arguments, out=out, model=model, ledger=ledger, max_steps=6)
    return status, out.getvalue()


def test_a_question_then_its_answer_sends_one_trade_and_save_adds_it() -> None:
    """带 `--save`，先说没有手续费的买卖，助手追问手续费，再回答「手续费 0.1 USDT」。
    第一句没有送东西进账本，第二句送出 1 笔提议，存下后账本从 11 笔变成 12 笔。
    """
    ledger = usdt_only_ledger()

    status, printed = run(
        ["--save", NO_FEE, "手续费 0.1 USDT"],
        recording_model(answers=(copied("0.1 USDT"),)),
        ledger,
    )

    assert status == 0
    lines = printed.splitlines()
    assert "route: the model chose the tools" in lines
    assert "route: taken as the answer to the question waiting" in lines
    assert "assistant: [Trade 1 of 1: fee] What was the fee for this trade?" in lines
    sent = [line for line in lines if line.startswith("sent to the ledger:")]
    assert sent == ["sent to the ledger: nothing", "sent to the ledger: proposal-1, 1 trade(s)"]
    assert (
        "  trade 1: 2026-11-24T09:40:00+01:00 buy 0.02 BTC at 94900 USDT, total 1898 USDT, "
        "fee 0.1 USDT, platform 币安, note -"
    ) in lines
    assert "proposal-1: pending -> saved" in lines
    assert "trades in the fake ledger: 11 before, 12 after" in lines
    assert any(line.startswith("  added t-12: 2026-11-24T09:40:00+01:00 buy") for line in lines)
    assert len(ledger.list_trades(TradeFilter()).trades) == 12


def test_reject_leaves_the_book_as_it_was() -> None:
    """带 `--reject`，同样的两句话：提议从等待变成已拒绝，账本仍是 11 笔，没有新增。"""
    ledger = usdt_only_ledger()

    status, printed = run(
        ["--reject", NO_FEE, "手续费 0.1 USDT"],
        recording_model(answers=(copied("0.1 USDT"),)),
        ledger,
    )

    assert status == 0
    assert "proposal-1: pending -> rejected" in printed
    assert "trades in the fake ledger: 11 before, 11 after" in printed
    assert "  added: none" in printed


def test_a_question_left_waiting_ends_well_and_sends_nothing() -> None:
    """只说一句没有手续费的买卖，追问还在等：状态码 0，收场是「asking」，没有送东西进账本。
    脚本还打印：除了选工具那几步，这段话到现在叫了 2 次模型。
    """
    status, printed = run([NO_FEE], recording_model(), FakeLedger())

    assert status == 0
    assert printed.rstrip().endswith("ending: asking")
    assert "sent to the ledger: nothing" in printed
    assert (
        "recording: 2 call(s) to the model for this passage so far, apart from the steps" in printed
    )


def test_a_takeover_that_finds_no_trade_gives_status_1() -> None:
    """模型两次用了不对的工具，程序接手，一看话里没有买卖：状态码 1，收场写着没有买卖。"""
    wrong = ToolReply(
        text="", calls=(ToolCall(name="place_order", arguments={}),), record=scripted_record()
    )
    model = RoutedModel(tools=[wrong, wrong], screen=[screened()])

    status, printed = run(["你好呀"], model, FakeLedger())

    assert status == 1
    assert "route: the program took over after two wrong steps" in printed
    assert printed.rstrip().endswith("ending: two_missteps, taken over: no_trade")


@pytest.mark.parametrize(
    "options", [["--save", "--reject"], ["--clock", "--clock"], ["--save", "--save"]]
)
def test_an_option_twice_or_both_actions_stop_the_script(options: list[str]) -> None:
    """`--save` 和 `--reject` 一起给，或 `--clock`、`--save` 各给两次。
    脚本都说每个选项只给一次，状态码 2。
    """
    out = io.StringIO()

    assert try_assistant.main([*options, "你好"], out=out) == 2
    assert "give each option once" in out.getvalue()


def test_a_small_figure_is_written_out_in_full() -> None:
    """打印买卖那一行时，很小的手续费 0.0000004 BTC 照原样写全，成交价 61258.60 末尾的 0 也留着。"""
    from datetime import UTC, datetime
    from decimal import Decimal

    from ledger_hand.core.ledger_records import TradeFacts
    from ledger_hand.core.trade import Side

    trade = TradeFacts(
        occurred=datetime(2026, 11, 24, 8, 5, tzinfo=UTC),
        side=Side.BUY,
        asset="BTC",
        quantity=Decimal("0.00040811"),
        price=Decimal("61258.60"),
        total=Decimal("25"),
        quote="USDT",
        fee=Decimal("0.0000004"),
        fee_asset="BTC",
        platform="OKX",
        note="",
        raw_text="今早8点05分OKX买入0.00040811BTC",
        zone=None,
        date_only=False,
        cost_rate=None,
    )

    line = try_assistant.trade_line(trade)

    assert "fee 0.0000004 BTC" in line
    assert "at 61258.60 USDT" in line


def test_a_takeover_that_finds_an_open_order_says_why_and_gives_status_0() -> None:
    """模型两次用了不对的工具，程序接手，一看话里是挂单（限价单）。
    状态码 0，没有送东西进账本，收场写着程序接手后是停下。
    """
    wrong = ToolReply(
        text="", calls=(ToolCall(name="place_order", arguments={}),), record=scripted_record()
    )
    model = RoutedModel(tools=[wrong, wrong], screen=[screened(("open_order", "挂了个BTC限价单"))])

    status, printed = run(["在OKX挂了个BTC限价单，59,500买100U"], model, FakeLedger())

    assert status == 0
    assert "route: the program took over after two wrong steps" in printed
    assert "sent to the ledger: nothing" in printed
    assert printed.rstrip().endswith("ending: two_missteps, taken over: stopped")
