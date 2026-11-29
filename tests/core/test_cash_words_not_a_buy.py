"""这个文件测「买入了 30 美金的 ETH」这类买入，不会被当成问入金。
它存在是为了防止「入了……金」这个句式，把一笔买入挡在记录之外。
真问入金的话仍要认出来。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.cash_words import CashAsk, cash_question
from ledger_hand.flows.cash_question import caught
from ledger_hand.ledger.demo_book import demo_ledger


@pytest.mark.parametrize(
    "said",
    [
        "我在2026年10月9号下午16点21分买入了30美金的ETH",
        "今天买入了三十美金的ETH",
        "买入了100美金的BTC",
        "我在2026年10月9号下午16点21分买入了30美金的ETH，成交均价是在2580 USDT",
    ],
)
def test_a_buy_said_with_meijin_is_not_a_question_about_cash(said: str) -> None:
    """「买入了100美金的BTC」这类买入的话，不当成问现金。
    它要走到记录买卖那一步。
    """
    assert cash_question(said) is None
    assert caught(said, demo_ledger()) is None


@pytest.mark.parametrize(
    "said",
    ["我一共入了多少金", "上个月入了多少金", "我入了30美金", "上个月入金多少", "充值了几次"],
)
def test_money_put_in_is_still_a_question_about_cash(said: str) -> None:
    """真问入金的话，仍然认成问入金。
    例：「我一共入了多少金」「充值了几次」。
    """
    assert cash_question(said) is CashAsk.DEPOSIT
