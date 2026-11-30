"""这个文件测演示账本里编出来的欧元汇率，助手页面和试跑脚本用它。
带欧元的演示账本，默认没有查汇率的工具，要打开（`demo_ledger_with_euro_rates`）才有。
这样别的测试用到的账本不变。
演示句是 2 股 KO 花了 128 欧元、每股 69.5 美元，成本汇率算出 1.0859375，不标可疑。
用的是假模型，句子和数字都是编的。
"""

from __future__ import annotations

import io
from datetime import date

import pytest

from ledger_hand.core.ledger_rate import LedgerRateOutcome, RateRequest
from ledger_hand.core.marks import MarkKind
from ledger_hand.ledger.demo_euro import (
    DEMO_EURO_RATES,
    demo_ledger_with_euro,
    demo_ledger_with_euro_rates,
)
from ledger_hand.ledger.invented_book import INVENTED_NOW
from ledger_hand.ports import LedgerError
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_paid_apart_examples import E1, E1_ROW, RECORD, mark_on, one, sent


def test_the_demo_ledger_with_a_euro_alone_has_no_tool_for_exchange_rates() -> None:
    """只带欧元的演示账本被问汇率时，应该抛出 `LedgerError`，错误码是 `NO_RATE_TOOL`。"""
    request = RateRequest(
        currency_id="asset-eur",
        other_id="asset-usd",
        last_day=date(2026, 11, 24),
        enough_day=date(2026, 11, 24),
    )
    with pytest.raises(LedgerError) as caught:
        demo_ledger_with_euro().exchange_rates(request)

    assert caught.value.code == "NO_RATE_TOOL"


def test_its_made_up_rates_go_both_ways_on_different_days_none_after_its_today() -> None:
    """编出来的汇率应该欧元对美元、美元对欧元两个方向都有。
    共有两个不同的日期，没有一个晚于演示账本的今天。
    """
    directions = {(rate.base_code, rate.quote_code) for rate in DEMO_EURO_RATES}
    days = {rate.rate_date for rate in DEMO_EURO_RATES}

    assert directions == {("EUR", "USD"), ("USD", "EUR")}
    assert len(days) == 2
    assert all(date.fromisoformat(day) <= INVENTED_NOW.date() for day in days)


def test_the_demonstration_sentence_is_compared_with_the_ledgers_rate_and_not_marked() -> None:
    """演示句交给打开了汇率的演示账本。
    应该拿账本的汇率比过（2026-11-21，frankfurter，1 USD = 0.93 EUR），差得不远。
    成本汇率没有被标为可疑，回复里也没有「没比过」的说法。
    """
    said = one(E1, E1_ROW, demo_ledger_with_euro_rates())
    (card,) = sent(said)

    assert said.recorded is not None
    note = said.recorded.marked[0].rate
    assert note is not None and note.ledger is not None
    assert note.ledger.outcome is LedgerRateOutcome.COMPARED and not note.ledger.far
    assert note.ledger.picked is not None and note.ledger.picked.row.source == "online"
    found = mark_on(card, "costRate")
    assert found is not None and found[0] != MarkKind.SUSPICIOUS.value
    assert "compared with the ledger's exchange rate of 2026-11-21 (frankfurter)" in said.reply
    assert "1 USD = 0.93 EUR" in said.reply
    assert "was not compared with one" not in said.reply


def test_the_try_out_script_uses_the_demo_ledger_with_its_rates_by_default() -> None:
    """试跑脚本处理演示句，没指定账本。
    输出里应该写明和账本的汇率 1.0752688172（2026-11-21，frankfurter）比过。
    """
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "KO"))], extraction=[table(row(**E1_ROW))]
    )
    out = io.StringIO()
    try_assistant.main([E1], model=model, max_steps=6, out=out)

    printed = out.getvalue()
    assert "compared with: the ledger's rate 1.0752688172 of 2026-11-21 (frankfurter)" in printed
