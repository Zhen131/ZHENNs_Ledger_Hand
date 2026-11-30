"""这个文件测钱的变动旁边又带一笔买卖时，助手别把买卖整句吞掉。
钱的变动指入金、分红、换汇这类。
只说钱的变动的话，例如「我今天入金了500 USDT」，由程序整句回答，请用户自己去账本记。
旁边带买卖的话不整句回答，要交给模型时回话提醒那部分自己记、买卖也没记。
句子文件里的买卖，程序第一遍读时也不许整句吞掉。
说现金又点了币或股票的买卖被当成问现金时，回话末尾请用户把买卖再说一遍。
只问现金够不够买币、账本没有现金工具时，不加这句。
假模型代替真模型；句子和数字都是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.core.cash_words import held_names
from ledger_hand.core.ledger_table import names_of
from ledger_hand.core.money_asks import statement
from ledger_hand.core.spoken_text import tidy_spoken
from ledger_hand.flows.cash_answers import NOT_RECORDED_EITHER, TRADE_AS_CASH_WORDS
from ledger_hand.flows.cash_question import CASH_WORDS
from ledger_hand.flows.conversation import AssistantChat, Route, Said, say
from ledger_hand.ledger.demo_book import DEMO_ASSETS
from ledger_hand.ledger.demo_cash import demo_ledger_with_cash
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record

TRADES = [
    line
    for line in (Path(__file__).parent / "sentences" / "trades_beside_money_moved.txt")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.strip() and not line.startswith("#")
]
HELD = (*(name for name, _ in names_of(()).built_in), *held_names(DEMO_ASSETS))
THAT_PART = "Please record that part in the ledger yourself"

# 这些句子在 2026-11-26 返工前，会被程序整句吞掉。
SWALLOWED = [
    "股息再投资了0.1股KO，一股70美元",
    "Dividend reinvested into 0.1 KO at 70 USD today",
    "今天分红到账，又补了0.1股KO，一股70美元",
    "Topped up my ETH position with 0.2 ETH at 2500 USDT today",
    "Topped up 0.1 BTC at 98000 USDT today",
    "今天入金后入了0.01个BTC，价格98000 USDT",
    "今天充值500U，上车了0.01个BTC，价格98000 USDT",
    "今天入金500U，梭哈了0.005个BTC，价格98000 USDT",
    "Deposited 500 USDT and went long 0.01 BTC at 98000 today",
    "Deposited 500 USDT, got 0.01 BTC at 98000 today",
]


def said_once(text: str, ledger: FakeLedger, *words: str) -> Said:
    """这个函数对账本说一句 `text`，假模型依次回 `words` 里的话，返回这次的结果。"""
    replies = [ToolReply(text=one, calls=(), record=scripted_record()) for one in words]
    return say(
        AssistantChat(),
        text,
        model=RoutedModel(tools=replies),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )


@pytest.mark.parametrize("text", SWALLOWED)
def test_a_trade_beside_money_moved_goes_to_the_model_with_both_lines(text: str) -> None:
    """这 10 句都是钱的变动旁边带一笔买卖，例如「股息再投资了0.1股KO，一股70美元」。
    路线都不应该是程序整句回答；有要手动记的部分时，应该交给模型。
    这时回话里既提醒那部分要自己记，也提醒买卖没记。
    """
    said = said_once(text, demo_ledger_with_cash(), "好的。")

    assert said.route is not Route.MANUAL
    if said.manual is not None:
        assert said.route is Route.MODEL
        assert THAT_PART in said.reply
        assert NOT_RECORDED_EITHER in said.reply


@pytest.mark.parametrize(
    "text",
    ["我今天入金了500 USDT", "昨天分红到账2.1美元", "换了300欧元", "出金200 USDT"],
)
def test_a_pure_statement_is_still_answered_whole(text: str) -> None:
    """只说钱的变动的 4 句（入金、分红、换汇、出金）仍由程序整句回答。
    路线是手动记，回话以「请用户自己在账本里记」结尾。
    """
    said = said_once(text, demo_ledger_with_cash())

    assert said.route is Route.MANUAL
    assert said.reply.endswith("Please record it in the ledger yourself.")


def test_no_trade_of_the_check_is_swallowed_whole_by_the_first_reading() -> None:
    """句子文件里的每一句买卖（至少 75 句），都不应该被程序第一遍的读法整句吞掉。
    也就是读出了钱的变动，就必须同时读出带有买卖。
    """
    swallowed = []
    for text in TRADES:
        tidied = tidy_spoken(text, INVENTED_ZONE).text
        found = statement(tidied, HELD)
        if found is not None and not found.with_trade:
            swallowed.append(text)

    assert len(TRADES) >= 75
    assert swallowed == []


@pytest.mark.parametrize(
    "text",
    [
        "今天现金买了2股KO，一股70美元",
        "入金500U到现金账户，然后今天上午10点买了0.01个BTC，价格98000 USDT",
        "用U剩下的500买了3个SOL，价格160 USDT",
        "Bought 0.01 BTC with cash today at 98000 USDT",
    ],
)
def test_a_trade_taken_for_a_question_about_cash_says_to_say_it_again(text: str) -> None:
    """说现金、却点了币或股票的 4 句，被当成问现金，路线是现金问答。
    回话以请用户把买卖再说一遍结尾，聊天记录里最后一条也是这段回话。
    """
    said = said_once(text, demo_ledger_with_cash())

    assert said.route is Route.CASH
    assert said.reply.endswith(TRADE_AS_CASH_WORDS)
    assert said.state.chat.items[-1].content == said.reply


def test_a_question_about_cash_naming_a_coin_gets_no_such_line() -> None:
    """用户用英文问现金够不够再买 BTC，账本没有现金工具。
    回话应该正好是那段现金说明，不带请再说买卖的那句。
    """
    said = said_once("Do I still have cash to buy more BTC?", FakeLedger())

    assert said.reply == CASH_WORDS
