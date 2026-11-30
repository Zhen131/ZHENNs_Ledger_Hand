"""这个文件测 Assistant 页遇到现金问题时的样子：说固定的话、不画表，以及表下面那一行说明。

问「我还有多少USDT」这类现金问题，页面说固定的话，不画表，也不让模型自己说数字。
持仓和汇总的表下面会写一行：这里不含现金。
页面用假模型和演示账本。用到的话和回复都是编的。
"""

from __future__ import annotations

from ledger_hand.flows.cash_question import CASH_WORDS
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ToolCall, ToolReply
from ledger_hand.ui.assistant_tables import NO_CASH
from ledger_hand.ui.assistant_view import exchange_key, how_key
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.ui.assistant_harness import captions, open_assistant, replies, say_on_page, texts_of


def calls(name: str, **arguments: object) -> ToolReply:
    """这个函数造一条假模型的回复：只调用名为 `name` 的那个工具。"""
    return ToolReply(
        text="", calls=(ToolCall(name=name, arguments=dict(arguments)),), record=scripted_record()
    )


def test_a_question_about_cash_shows_the_fixed_words_and_no_table() -> None:
    """问「我还有多少USDT」，回答是固定的话（`CASH_WORDS`），没有表，说明里写这是程序自己答的。"""
    model = RoutedModel()

    page = say_on_page(open_assistant(model, ledger=FakeLedger()), "我还有多少USDT")

    assert replies(page, 1)[0] == CASH_WORDS
    assert len(page.container(key=exchange_key(1)).dataframe) == 0
    assert captions(page, exchange_key(1))[0] == "Words: the program's own words"
    lines = texts_of(page, how_key(1))
    assert lines[0].startswith("Way: answered by the program itself: a question about cash")
    assert "Caught as a question about cash: how much of a money is still had" in lines
    assert model.tools.steps_left == 0


def test_the_model_saying_a_figure_beside_a_money_unasked_shows_the_fixed_words() -> None:
    """问的不是现金，模型却自己说「你账上还有 50 USDT」，页面改成固定的话，那句带数字的话不出现。"""
    model = RoutedModel(tools=["你账上还有 50 USDT。"])

    page = say_on_page(open_assistant(model, ledger=FakeLedger()), "帮我看看账户")

    assert replies(page, 1)[0] == CASH_WORDS
    assert not any("50 USDT" in line for line in texts_of(page, exchange_key(1)))


def test_holdings_and_sums_each_say_under_them_that_they_hold_no_cash() -> None:
    """问持仓和问花了多少，两轮回答下面各写一行 `NO_CASH`，说这里不含现金。"""
    model = RoutedModel(
        tools=[calls("get_positions"), "这是你的持仓。", calls("get_period_summary"), "这是汇总。"]
    )

    page = say_on_page(open_assistant(model, ledger=FakeLedger()), "我现在持有哪些币")
    page = say_on_page(page, "一共花了多少")

    assert NO_CASH in captions(page, exchange_key(1))
    assert NO_CASH in captions(page, exchange_key(2))


def test_a_list_of_trades_has_no_such_line() -> None:
    """问 10 月 6 号买了什么，列出买卖，回答下面没有 `NO_CASH` 那一行。"""
    model = RoutedModel(tools=[calls("list_trades", period="10月6号"), "10月6号有这些交易。"])

    page = say_on_page(open_assistant(model, ledger=FakeLedger()), "10月6号我买了什么")

    assert NO_CASH not in captions(page, exchange_key(1))
