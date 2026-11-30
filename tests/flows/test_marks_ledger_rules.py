"""这个文件测示例表里 12 行买卖打出的标记，是否都符合账本对标记定的规矩。
规矩有：标记只有「field」「kind」「reason」三项，两个名字账本都认得；
一个格子一个标记；可疑的标记要有理由；理由不超过 256 个单位；
空着的格子只能带可疑标记。另有一条查只说了日子时，不送几点和时区。
它存在是为了防送出的标记被账本拒收。句子都是编的。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from ledger_hand.core.marks import Field, MarkKind, fields_sent, reason_length, sent_marks
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_MARKET_PRICES, DEMO_TRADES
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.flows.test_marks_examples import ETH_2600, ETH_2600_CELLS, ROW_1_CELLS, ROW_1_WORDS, send


def ledger(**prices: Any) -> FakeLedger:
    """这个函数造一本装着演示资产和买卖的假账本；可以另给市场价，或让查市场价出错。"""
    return FakeLedger(assets=DEMO_ASSETS, trades=DEMO_TRADES, **prices)


def btc(price: str) -> tuple[str, dict[str, str]]:
    """这个函数造出一句买 0.01 个 BTC、成交价是 `price` 的话，和模型读到的表。"""
    cells = {
        "side": "buy",
        "coin": "BTC",
        "quantity": "0.01个BTC",
        "price": price,
        "fee": "0",
        "time": "今天上午10点",
    }
    return f"今天上午10点买了0.01个BTC，价格{price}，手续费0", cells


def eth30(price: str) -> tuple[str, dict[str, str]]:
    """这个函数造出一句花 30 美金买 ETH、均价是 `price` 的话，和模型读到的表。"""
    cells = {
        "side": "buy",
        "coin": "ETH",
        "total": "30美金",
        "price": price,
        "fee": "0",
        "time": "今天上午10点",
    }
    return f"今天上午10点花了30美金买了ETH，均价{price}，手续费0", cells


FAILING = LedgerError(LedgerErrorKind.TIMED_OUT, "timed_out", "No answer.")
# 每一行是：用户说的话、模型读到的表、用的账本（None 就用演示账本）。
ROWS = {
    "01": (ROW_1_WORDS, ROW_1_CELLS, None),
    "02": (*btc("12976 USDT"), None),
    "03": (*btc("12977 USDT"), None),
    "04": (*btc("324400 USDT"), None),
    "05": (*btc("324399 USDT"), None),
    "07": (ETH_2600, ETH_2600_CELLS, ledger(prices={("ETH", "USD"): Decimal("2700")})),
    "07c": (*btc("950 USDT"), ledger(prices={("BTC", "USDT"): Decimal("0")})),
    "08": (*eth30("2400"), None),
    "09": (*eth30("240"), None),
    "12": (ROW_1_WORDS, ROW_1_CELLS, ledger(prices=DEMO_MARKET_PRICES, market_failure=FAILING)),
    "16": (
        "今天10点花了950U买了10个BTC，手续费0",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "10个BTC",
            "total": "950U",
            "fee": "0",
            "time": "今天10点",
        },
        None,
    ),
    "17": (
        "11月20号买了0.1个ETH，价格2600 USDT，手续费0",
        {
            "side": "buy",
            "coin": "ETH",
            "quantity": "0.1个ETH",
            "price": "2600 USDT",
            "fee": "0",
            "time": "11月20号",
        },
        None,
    ),
}


def ledger_problems(wire: tuple[dict[str, Any], ...], empty: frozenset[Field]) -> list[str]:
    """这个函数列出账本会拒收 `wire` 里的哪些毛病；`wire` 是一笔买卖送出的标记。
    `empty` 是这笔买卖没送出的那些格子。没有毛病就返回空列表。
    """
    problems: list[str] = []
    names = {field.value for field in Field}
    kinds = {kind.value for kind in MarkKind}
    seen = [mark.get("field") for mark in wire]
    if len(set(seen)) != len(seen):
        problems.append("two marks on one field")
    for mark in wire:
        if set(mark) != {"field", "kind", "reason"}:
            problems.append(f"keys {sorted(mark)}")
        if mark["field"] not in names or mark["kind"] not in kinds:
            problems.append(f"unknown {mark}")
        reason = mark["reason"]
        if mark["kind"] == "suspicious" and (not isinstance(reason, str) or not reason.strip()):
            problems.append("suspicious without a reason")
        if isinstance(reason, str) and reason_length(reason) > 256:
            problems.append("reason too long")
        if mark["field"] in {field.value for field in empty} and mark["kind"] != "suspicious":
            problems.append("an empty field marked other than suspicious")
    return problems


@pytest.mark.parametrize("row", sorted(ROWS))
def test_the_marks_of_every_row_pass_the_ledgers_rules(row: str) -> None:
    """示例表里这 12 行各说一遍，每笔买卖送出的标记都应该符合账本的规矩。
    送出的标记个数，和这笔买卖原有的标记个数一样多。
    """
    words, cells, book = ROWS[row]
    said, _ = send(words, cells, ledger=book)

    recorded = said.recorded
    assert recorded is not None and recorded.trades, said.reply
    for facts, marked in zip(recorded.trades, recorded.marked, strict=True):
        sent = fields_sent(facts)
        wire = tuple(mark.as_dict() for mark in sent_marks(marked.marks, sent))
        assert ledger_problems(wire, frozenset(Field) - sent) == []
        assert len(wire) == len(marked.marks.marks)


def test_a_day_alone_sends_no_time_of_day() -> None:
    """用户只说了日子（示例表第 17 行）时，送给账本的格子里不应该有几点和时区这两项。"""
    words, cells, _ = ROWS["17"]
    said, _ = send(words, cells)

    assert said.recorded is not None
    (facts,) = said.recorded.trades
    assert not {Field.OCCURRED_TIME, Field.OCCURRED_TIME_ZONE} & fields_sent(facts)
