"""这个文件测手动试助手的脚本 `scripts/try_assistant.py` 在每笔送出的买卖下面多打印的两行。
一行是「marks」：这笔买卖的每个标记，一格一格列出并写明理由，没有标记就写「marks: none」。
另一行是「price check」：成交价和账本里的市场价比了以后的结果。
这两行跟在金额那一行后面，脚本以前打印的内容不变。假模型和演示账本代替真的；句子和数都是编的。
"""

from __future__ import annotations

import io
from decimal import Decimal

from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_TRADES, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_marks_examples import RECORD, ROW_1_CELLS, ROW_1_WORDS


def run(words: str, cells: dict[str, str], ledger: FakeLedger, gap: str = "5") -> list[str]:
    """这个函数说一句 `words`，假模型照 `cells` 抄成一笔，市场价差距的界限是 `gap`。
    返回脚本打印的每一行；状态码不是 0 就报错。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", cells["coin"]))],
        extraction=[table(row(**cells))],
    )
    out = io.StringIO()
    status = try_assistant.main(
        [words], out=out, model=model, ledger=ledger, max_steps=6, price_gap=Decimal(gap)
    )
    assert status == 0
    return out.getvalue().splitlines()


def under_the_trade(lines: list[str]) -> list[str]:
    """这个函数取出那一笔送出的买卖的金额那一行后面的两行。"""
    at = next(index for index, line in enumerate(lines) if line.startswith("    money:"))
    return lines[at + 1 : at + 3]


def test_the_fourth_sentence_prints_the_price_suspicious_and_the_total_worked_out() -> None:
    """说「0.01个BTC 花了950U」，假模型把 950U 抄成成交价：成交价标可疑。
    理由写明离账本里 BTC 的市场价 64880 USDT 太远，成交金额标算出来的。
    「price check」一行说离市场价远，比它低约 68 倍。
    """
    marks, price = under_the_trade(run(ROW_1_WORDS, ROW_1_CELLS, demo_ledger()))

    assert marks.startswith(
        "    marks: price: suspicious (far from the market price of BTC in the ledger, 64880 USDT"
    )
    assert marks.endswith("; totalValue: computed (worked out as quantity × price)")
    assert price == (
        "    price check: far from the market price: 64880 USDT on 2026-11-24, about 68 times lower"
    )


def test_a_trade_with_no_mark_and_no_market_price_says_so() -> None:
    """买 100 个 ADA、成交价 5 USDT、成交金额 500 时，没有标记。
    账本里也没有 ADA 的市场价，两行各说明。
    """
    cells = {
        "side": "buy",
        "coin": "ADA",
        "quantity": "100个ADA",
        "price": "5 USDT",
        "total": "500 USDT",
        "fee": "0",
        "time": "今天上午10点",
    }
    lines = run("今天上午10点买了100个ADA，价格5 USDT，共500 USDT，手续费0", cells, demo_ledger())

    assert under_the_trade(lines) == [
        "    marks: none",
        "    price check: no market price in the ledger",
    ]


def test_a_market_price_in_another_money_prints_not_compared() -> None:
    """ETH 的市场价是用 USD 记的，这笔买卖用 USDT。
    「price check」一行说没比，因为两种钱不当成一种。
    """
    ledger = FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices={("ETH", "USD"): Decimal("2700")}
    )
    cells = {
        "side": "buy",
        "coin": "ETH",
        "quantity": "0.1个ETH",
        "price": "2600 USDT",
        "fee": "0",
        "time": "今天上午10点",
    }
    lines = run("今天上午10点买了0.1个ETH，成交价2600 USDT，手续费0", cells, ledger)

    assert under_the_trade(lines)[1] == (
        "    price check: not compared: the market price is in USD and the trade in USDT, "
        "never taken as one money"
    )
