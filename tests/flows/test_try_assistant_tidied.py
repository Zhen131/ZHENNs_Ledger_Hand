"""这个文件测手动试助手的脚本 `scripts/try_assistant.py` 多打印的两行：话被读成了什么，在问什么。
「read as」那一行排在走哪条路之前，只在话被整理改过时才有。
没被改的话，打印的和加这一行之前一模一样（从「you said」那一行起，取自旧代码）。
「asked about」那一行排在收场之前，只在有追问等着时才有。
假模型和假账本代替真的，句子都是编的。
"""

from __future__ import annotations

from ledger_hand.core.followup import AskCell, AskWhichCell, Cell, ConfirmCoin
from ledger_hand.core.validation import Missing, Violation
from ledger_hand.ledger.fake_ledger import FakeLedger
from scripts.try_assistant import asked_about
from tests.fakes.routed_model import RoutedModel
from tests.fakes.usdt_only import usdt_only_ledger
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_try_assistant_recording import RECORD, recording_model, run

ONE_BUY = "今天上午9:40在币安买了0.02 BTC，价格94900，手续费2 USDT"
SAID = "今天上午九点四十分在币安买了0.02 BTC，价格九万四千九百，手续费2 USDT"
TIDIED = "今天上午9点40分在币安买了0.02 BTC，价格94900，手续费2 USDT"

# 加这一行之前，旧代码对 ONE_BUY 带 `--save` 打印的内容，从「you said」那一行起。
PRINTED_BEFORE = """\
you said: 今天上午9:40在币安买了0.02 BTC，价格94900，手续费2 USDT
route: the model chose the tools
step 1: the model asked for 1 tool(s)
  propose_trade_add {}
    handed back: {"status":"sent","message":"The program took this over and has told the user \
where it stands."}
recording: 2 call(s) to the model for this passage so far, apart from the steps
  trade 1: 2026-11-24T09:40:00+01:00 buy 0.02 BTC at 94900 USDT, total 1898 USDT, fee 2 USDT, \
platform 币安, note -
    money: price only money, fee said
    marks: totalValue: computed (worked out as quantity × price)
    price check: within reach of the market price: 64880 USDT on 2026-11-24, about 1.5 times higher
sent to the ledger: proposal-1, 1 trade(s)
words by: the program
assistant: Sent to the ledger. It waits there for you to confirm it on the ledger's own page.
ending: sent

then: --save
proposal-1: pending -> saved
trades in the fake ledger: 11 before, 12 after
  added t-12: 2026-11-24T09:40:00+01:00 buy 0.02 BTC at 94900 USDT, total 1898 USDT, fee 2 USDT, \
platform 币安, note -
"""


def _model(time: str) -> RoutedModel:
    """这个函数造一个假模型，把那句话读成买 0.02 BTC、成交价 94900、手续费 2 USDT。
    时间一格写 `time`。
    """
    return RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", "买了0.02 BTC"))],
        extraction=[
            table(
                row(
                    side="buy",
                    coin="BTC",
                    quantity="0.02 BTC",
                    price="94900",
                    fee="2 USDT",
                    time=time,
                    platform="币安",
                )
            )
        ],
    )


def test_words_tidied_print_what_they_were_read_as_before_the_route() -> None:
    """用户把数字写成汉字，整理后改成阿拉伯数字。
    「you said」下一行是「read as」，再下一行才是走哪条路；这笔买卖照常送出 1 笔提议。
    """
    status, printed = run([SAID], _model("今天上午9点40分"), usdt_only_ledger())

    assert status == 0
    lines = printed.splitlines()
    at = lines.index(f"you said: {SAID}")
    assert lines[at + 1] == f"read as: {TIDIED}"
    assert lines[at + 2] == "route: the model chose the tools"
    assert "sent to the ledger: proposal-1, 1 trade(s)" in lines


def test_words_not_changed_print_what_they_printed_before() -> None:
    """话本来就是规整的，整理没改它：没有「read as」那一行。
    带 `--save` 从「you said」起打印的内容，和旧代码打印的那一份逐字一样。
    """
    status, printed = run(["--save", ONE_BUY], _model("今天上午9:40"), usdt_only_ledger())

    assert status == 0
    assert "read as:" not in printed
    assert printed[printed.index("you said:") :] == PRINTED_BEFORE


def test_a_question_waiting_prints_the_cell_it_asks_about_before_the_ending() -> None:
    """话里没说用哪种钱计价，追问在等。
    最后两行是「asked about: pricing currency」和收场「asking」。
    """
    status, printed = run(
        ["今天上午9:40在币安买了0.02 BTC，价格94900"], recording_model(), FakeLedger()
    )

    assert status == 0
    lines = printed.splitlines()
    assert lines[-2:] == ["asked about: pricing currency", "ending: asking"]


def test_each_kind_of_question_is_named_in_one_word() -> None:
    """这里试的四种追问各有一个词：问时间叫「time」，问手续费叫「fee」，问新币叫「new-coin」，问哪一格叫「which-cell」。"""
    assert asked_about(AskCell(Cell.OCCURRED, Missing.OCCURRED)) == "time"
    assert asked_about(AskCell(Cell.FEE, Missing.FEE)) == "fee"
    assert asked_about(ConfirmCoin(Cell.COIN, Missing.COIN_CONFIRMATION)) == "new-coin"
    assert (
        asked_about(AskWhichCell((Cell.QUANTITY, Cell.PRICE), Violation.AMOUNTS_DISAGREE))
        == "which-cell"
    )
