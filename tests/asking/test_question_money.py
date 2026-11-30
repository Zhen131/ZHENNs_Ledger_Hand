"""这个文件测追问成交价或成交金额时，句子里写的是不是这笔买卖记价用的那种钱。

按账本列出的资产表，一笔买卖可以用 USD 记价，不只是 USDT。
这时程序自己的句子要点出这种钱，也要告诉模型。模型写的句子若提了别的钱，就不能用。
没传记价的钱（`money`）时，程序的句子是内置的那一句，写 USDT。
没传货币词清单（`money_words`）时，模型句子里写了 USDT 也照用。
它存在是为了防追问把美元问成 USDT。这里的已知信息和模型回复都是编的。
"""

from __future__ import annotations

import json

from ledger_hand.asking.question_text import (
    Fallback,
    QuestionFacts,
    Writer,
    facts_text,
    write_question,
)
from ledger_hand.asking.templates import template_sentence
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.validation import Missing
from tests.fakes.scripted_model import ScriptedModel

PRICE = AskCell(Cell.PRICE, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL)
TOTAL = AskCell(Cell.TOTAL, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL)
MONEY_WORDS = frozenset({"USDT", "U", "USD", "DOLLAR", "DOLLARS"})


def facts(money: str | None) -> QuestionFacts:
    """这个函数造一份追问用的已知信息。

    第 1 笔、共 1 笔，问成交价，币是 MSFT，记价的钱是 `money`。
    """
    return QuestionFacts(trade=1, trades=1, asked=PRICE, known=(("coin", "MSFT"),), money=money)


def said(question: str) -> str:
    """这个函数把一句追问包成模型回复的文字：一个只含 `question` 的 JSON。"""
    return json.dumps({"question": question})


def test_the_program_names_the_money_the_trade_is_priced_in() -> None:
    """记价的钱是 USD 时，程序问成交价和问成交金额的两句话里，都点出「in USD」。"""
    assert template_sentence(PRICE, None, "USD") == "What was the price of one unit, in USD?"
    assert template_sentence(TOTAL, None, "USD") == (
        "What was the total paid or received, in USD, without the fee?"
    )


def test_with_the_money_not_known_no_money_is_named() -> None:
    """不知道记价的钱（传空字符串）时，程序问成交价的句子里不点任何钱。"""
    assert template_sentence(PRICE, None, "") == "What was the price of one unit?"


def test_without_a_money_the_built_in_sentence_stands() -> None:
    """完全没传钱时，程序的句子是内置那句，写「in USDT」。

    给模型的已知信息，也和不写 `money` 时的一样。
    """
    assert template_sentence(PRICE, None) == "What was the price of one coin, in USDT?"
    assert facts_text(facts(None)) == facts_text(
        QuestionFacts(trade=1, trades=1, asked=PRICE, known=(("coin", "MSFT"),))
    )


def test_the_model_is_told_the_money() -> None:
    """记价的钱是 USD 时，给模型的已知信息里有单独一行「Priced in: USD」。"""
    assert "Priced in: USD" in facts_text(facts("USD")).splitlines()


def test_a_model_sentence_naming_other_money_gives_way_to_the_program_s() -> None:
    """这笔用 USD 记价，模型的句子却写 USDT，就不用它，换程序的句子「in USD」。

    换句子的原因记为「带进了已知信息里没有的东西」。
    """
    model = ScriptedModel([said("What was the price of one MSFT share, in USDT?")])

    result = write_question(facts("USD"), model, BUILT_IN_TABLE, money_words=MONEY_WORDS)

    assert result.writer is Writer.PROGRAM
    assert result.fallback is Fallback.ADDS_FACTS
    assert result.sentence == "What was the price of one unit, in USD?"


def test_a_model_sentence_naming_the_trade_s_money_is_used() -> None:
    """这笔用 USD 记价，模型的句子写的也是 USD，就照用模型的句子。"""
    model = ScriptedModel([said("What was the price of one MSFT share, in USD?")])

    result = write_question(facts("USD"), model, BUILT_IN_TABLE, money_words=MONEY_WORDS)

    assert result.writer is Writer.MODEL
    assert result.sentence == "What was the price of one MSFT share, in USD?"


def test_without_money_words_a_sentence_naming_usdt_is_judged_as_before() -> None:
    """没传货币词清单（`money_words`）时，模型的句子写了 USDT 仍被采用，判法和以前一样。"""
    model = ScriptedModel([said("What was the price of one MSFT share, in USDT?")])

    result = write_question(facts(None), model, BUILT_IN_TABLE)

    assert result.writer is Writer.MODEL
