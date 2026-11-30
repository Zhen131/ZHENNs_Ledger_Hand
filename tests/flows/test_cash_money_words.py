"""这个文件测问现金的话怎么认出钱的词。认的词和记账读的是同一张表。
USDT 和美元的各种叫法都算在内，含糊的叫法（比如 bucks）也算。
2026-11-28 起问现金的话改用这张表，也认得 buck 和 bucks。
带这两个词的问法原来就认得出，新拦下的是模型在它们旁边编的数。
演示账本没有查现金的工具，所以问现金一律用程序自己的固定话回答。用的是假模型，话都是编的。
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
    """问现金的话共 9 句，例如「我还有多少USDT」「how many bucks do I have left」。
    都应该走问现金这条路，回复是程序固定的那段话，模型一次没被叫去查。
    「What is my cash balance?」算直接问现金，其余 8 句算问还剩多少。
    """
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
    """用户只问「how much do I have」，没说过任何数。
    回复里在钱的词旁边带了 50（50 bucks、50 dollars 等），应该被拦住不显示。
    """
    assert withheld_cash(reply, demo_ledger(), ["how much do I have"]) is not None


def test_a_reply_that_names_no_money_is_shown() -> None:
    """用户问「how much MSFT」，回复是「You hold 2 MSFT.」，里面没有钱的词。应该照常显示。"""
    assert withheld_cash("You hold 2 MSFT.", demo_ledger(), ["how much MSFT"]) is None
