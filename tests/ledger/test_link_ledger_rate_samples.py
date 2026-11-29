"""这个文件测「真账本的插头读账本真实交回的汇率」。
`samples/list-exchange-rates-*-050e7dd.json` 里的答复，是 2026-11-27 从一本编造的账本抓来的。
抓的时候走账本的助手连接和页面，账本在 dev 提交 050e7dd。
由假连接按顺序放出，并记下插头问了什么。数字都是编的。
它存在是为了防真实的汇率行读错方向，或者读不全页。
也看没有汇率时是空清单，问到不是现金的资产时账本拒绝。
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ledger_hand.core.ledger_rate import RateRequest, pick, rate_gap
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_ledger import LinkLedger
from ledger_hand.ports import LedgerError
from tests.ledger.test_link_ledger_rates import RateLink, plug

SAMPLES = Path(__file__).resolve().parent / "samples"


def sample(name: str) -> dict[str, Any]:
    """这个函数读 `list-exchange-rates-<name>-050e7dd.json` 样本的全部内容。"""
    found: dict[str, Any] = json.loads(
        (SAMPLES / f"list-exchange-rates-{name}-050e7dd.json").read_text(encoding="utf-8")
    )
    return found


def answer(name: str) -> ToolAnswer:
    """这个函数把样本里的答复造成 `ToolAnswer`。"""
    kept = sample(name)["answer"]
    return ToolAnswer(kind=AnswerKind(kept["kind"]), content=kept["content"])


def request(name: str, enough: date) -> RateRequest:
    """这个函数照样本里记的两种钱造一次查汇率的请求：最晚到 2026-11-27，`enough` 是够早的那天。"""
    asked = sample(name)["arguments"]
    return RateRequest(
        currency_id=asked["currencyAssetId"],
        other_id=asked["otherCurrencyAssetId"],
        last_day=date(2026, 11, 27),
        enough_day=enough,
    )


def ledger(*names: str) -> tuple[LinkLedger, RateLink]:
    """这个函数造真插头，按顺序放这几份样本的答复，每条花 0.1 秒（假时钟）。"""
    return plug(*((answer(name), 0.1) for name in names))


def test_both_ways_round_read_as_stored_and_compared_without_assuming_a_direction() -> None:
    """样本 `both-ways`：读出两行，EUR 的 1.08（11-20）和 USD 的 0.925（11-19），今天是 2026-11-27。
    挑 11-20 那天的欧元对美元，挑中第一行，没有反过来；挑 11-19 那天，挑中第二行，是反过来的，
    换算成 1.0810810811；它和 1.08 比，`rate_gap` 算出的差是 0.001。
    """
    found, _ = ledger("both-ways")

    listed = found.exchange_rates(request("both-ways", date(2026, 11, 19)))

    assert [(row.base_code, row.rate, row.rate_date) for row in listed.rows] == [
        ("EUR", "1.08", "2026-11-20"),
        ("USD", "0.925", "2026-11-19"),
    ]
    assert listed.today == date(2026, 11, 27)
    on_the_20th, _ = pick(listed.rows, "asset-eur", "asset-usd", date(2026, 11, 20))
    on_the_19th, _ = pick(listed.rows, "asset-eur", "asset-usd", date(2026, 11, 19))
    assert on_the_20th is not None and not on_the_20th.inverted
    assert on_the_19th is not None and on_the_19th.inverted
    assert str(on_the_19th.converted) == "1.0810810811"
    assert rate_gap(Decimal("1.08"), on_the_19th) == Decimal("0.001")


def test_a_pair_with_no_rate_is_an_empty_list() -> None:
    """样本 `none`：这一对钱没有汇率，读出来是空清单。"""
    found, _ = ledger("none")

    assert found.exchange_rates(request("none", date(2026, 11, 20))).rows == ()


def test_a_share_named_as_a_money_is_the_ledgers_refusal_with_its_field() -> None:
    """把一个不是现金的资产当成钱来问：账本拒绝，错误码是 `ASSET_IS_NOT_CURRENCY`。
    样本里账本点出出错的字段是 `otherCurrencyAssetId`。
    """
    found, _ = ledger("not-currency")

    with pytest.raises(LedgerError) as caught:
        found.exchange_rates(request("not-currency", date(2026, 11, 20)))

    assert caught.value.code == "ASSET_IS_NOT_CURRENCY"
    assert sample("not-currency")["answer"]["content"]["field"] == "otherCurrencyAssetId"


def test_the_second_page_is_asked_with_the_token_as_handed_back() -> None:
    """第一页带页标记；第二次调用带的就是它给的页标记，和样本第二页记的参数一样。
    共读出 51 行，没有更多。
    """
    found, link = ledger("page-one", "page-two")

    listed = found.exchange_rates(request("page-one", date(2026, 9, 1)))

    assert len(listed.rows) == 51 and not listed.more
    token = sample("page-one")["answer"]["content"]["nextPageToken"]
    assert link.asked[1][1]["pageToken"] == token == sample("page-two")["arguments"]["pageToken"]


def test_a_page_reaching_the_earliest_day_is_the_last_one_read() -> None:
    """第一页已经到了要的最早日（2026-11-01）：只调用一次，读出 50 行。"""
    found, link = ledger("page-one")

    listed = found.exchange_rates(request("page-one", date(2026, 11, 1)))

    assert len(link.asked) == 1 and len(listed.rows) == 50
