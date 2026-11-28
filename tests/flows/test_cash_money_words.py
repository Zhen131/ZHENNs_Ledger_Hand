"""Tests of the words for money a question about cash is caught by, taken from one table.

The question about cash takes its words for money from the table recording
reads (``ledger_table``): every word that names USDT or the US dollar,
the vague ones among them. "buck" and "bucks" joined on 2026-11-28; a
question asked with them was already caught by the reading of a money
asked about, so only a figure the model made up beside them is new to hold
back. The demo ledger has no tool for its cash, so a question about cash is
answered with the program's fixed words. A scripted model stands in for
every call; every sentence is invented.
"""

from __future__ import annotations

import pytest

from ledger_hand.core.cash_words import CashAsk
from ledger_hand.flows.cash_question import CASH_WORDS, withheld_cash
from ledger_hand.flows.conversation import AssistantChat, Route, say
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from tests.fakes.routed_model import RoutedModel


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("我还有多少USDT", CashAsk.LEFT),
        ("我还有多少美元", CashAsk.LEFT),
        ("我还有多少美金", CashAsk.LEFT),
        ("我还有多少欧元", CashAsk.LEFT),
        ("账上还剩多少刀", CashAsk.LEFT),
        ("how much USD do I have left", CashAsk.LEFT),
        ("What is my cash balance?", CashAsk.CASH),
        ("how many bucks do I have left", CashAsk.LEFT),
        ("我还有多少bucks", CashAsk.LEFT),
    ],
)
def test_a_question_about_cash_goes_the_program_s_way_with_its_fixed_words(
    said: str, kind: CashAsk
) -> None:
    model = RoutedModel()

    result = say(
        AssistantChat(),
        said,
        model=model,
        ledger=demo_ledger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert result.route is Route.CASH
    assert result.cash is kind
    assert result.reply == CASH_WORDS
    assert model.tools.steps_left == 0


@pytest.mark.parametrize(
    "reply", ["You have 50 bucks left.", "你还有50 bucks", "You have 50 dollars left."]
)
def test_a_figure_the_user_never_said_beside_a_word_for_money_is_held_back(reply: str) -> None:
    assert withheld_cash(reply, demo_ledger(), ["how much do I have"]) is not None


def test_a_reply_that_names_no_money_is_shown() -> None:
    assert withheld_cash("You hold 2 MSFT.", demo_ledger(), ["how much MSFT"]) is None
