"""这个文件测手动试助手的脚本在现金上打印什么。
一是每种钱一行的余额，二是说出来的钱的动向。
脚本用带现金的演示账本跑，没有调用模型。
它存在是为了防余额打印错，或者把说出来的入金当成送进了账本。数都是编的。
"""

from __future__ import annotations

import io

from ledger_hand.ledger.demo_cash import demo_ledger_with_cash
from ledger_hand.ledger.fake_ledger import FakeLedger
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel


def run(*sentences: str, ledger: FakeLedger) -> str:
    """这个函数用 `ledger` 把 `sentences` 各说一遍，返回脚本打印的全部文字。"""
    out = io.StringIO()
    try_assistant.main(list(sentences), model=RoutedModel(), max_steps=6, ledger=ledger, out=out)
    return out.getvalue()


def test_the_balances_are_printed_one_line_a_money_as_the_ledger_gave_them() -> None:
    """问「我还有多少USDT」，脚本一种钱打印一行余额，照账本给的数：
    USDT 是 140080.18724，USD 是 17093.94，算到 2026-11-24，没有送东西进账本。
    """
    printed = run("我还有多少USDT", ledger=demo_ledger_with_cash().taking_cards())

    assert "cash balances: read from the ledger, counted up to 2026-11-24" in printed
    assert "  USDT (Tether): 140080.18724 USDT" in printed
    assert "  USD (US dollar): 17093.94 USD" in printed
    assert "sent to the ledger: nothing" in printed


def test_a_ledger_with_no_tool_is_said_to_have_none() -> None:
    """账本没有查余额的工具时，脚本说账本没有这个工具。"""
    printed = run("我还有多少USDT", ledger=FakeLedger())

    assert "cash balances: the ledger has no tool for them" in printed


def test_money_moved_is_named_and_nothing_is_sent() -> None:
    """说「我今天入金了500 USDT」，脚本点出这是要手记的入金，请用户自己在账本里记。
    没有送东西进账本。
    """
    printed = run("我今天入金了500 USDT", ledger=demo_ledger_with_cash().taking_cards())

    assert "money moved, to record by hand: deposits" in printed
    assert "Please record it in the ledger yourself." in printed
    assert "sent to the ledger: nothing" in printed
