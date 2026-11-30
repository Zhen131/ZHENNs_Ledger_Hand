"""这个文件测手动试助手的脚本在一笔用另一种钱付的买卖上打印什么：汇率，和追问。
脚本用带欧元的演示账本跑，没有调用模型去读真话。
它存在是为了防汇率及其来源打印错，或者该追问的成交价没追问。句子和数都是编的。
"""

from __future__ import annotations

import io

from ledger_hand.ledger.demo_euro import demo_ledger_with_euro
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_paid_apart_examples import E1, E1_ROW, E16, E16_ROW, RECORD


def run(*sentences: str, cells: dict[str, str]) -> str:
    """这个函数把 `sentences` 各说一遍，假模型照 `cells` 抄成一笔，返回脚本打印的全部文字。"""
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "KO"))], extraction=[table(row(**cells))]
    )
    out = io.StringIO()
    try_assistant.main(
        list(sentences),
        model=model,
        max_steps=6,
        ledger=demo_ledger_with_euro().taking_cards(),
        out=out,
    )
    return out.getvalue()


def test_the_rate_is_printed_under_the_trade_with_what_it_came_from() -> None:
    """用 128 欧元买 2 股 KO，一股 69.5 美元：脚本打印成交价 64、汇率 1.0859375 和它的来源。
    来源是用户说的一股 69.5 USD，账本里没有可比的买卖；回话说 128 欧元不含换汇费。
    """
    printed = run(E1, cells=E1_ROW)

    assert "at 64 EUR, total 128 EUR, fee 0.19 EUR" in printed
    assert (
        "    rate: 1.0859375 USD for 1 EUR, from the 69.5 USD a share said (2 × 69.5 ÷ 128); "
        "compared with: none in the ledger"
    ) in printed
    assert "without any FX fee" in printed


def test_the_question_of_the_price_in_dollars_is_named() -> None:
    """用户没说一股值多少美元时，脚本打印追问的是美元价，追问的话是「一股值多少美元」。"""
    printed = run(E16, cells=E16_ROW)

    assert "asked about: price-in-USD" in printed
    assert "How much was one share in USD?" in printed
