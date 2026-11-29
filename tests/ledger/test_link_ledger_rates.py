"""这个文件测「真账本的插头去问账本记的汇率」。
答复是照账本的 `assistant-link/README.md`，和它 dev 提交 1b016ec 的代码写的。
问的工具是 `list_exchange_rates`。
由假连接按顺序放，并记下插头问了什么；时间用一个只有被告知才往前走的假时钟。
汇率、日期、编号都是编的。
它存在是为了防汇率读多读少、不守时限，或账本中途变了却把两次的结果混在一起。
还测账本没有这个工具、缺字段的行、账本拒绝时各怎么说。
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest

from ledger_hand.core.ledger_rate import NO_RATE_TOOL, RATE_TOOL, RateRequest
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_ledger import (
    CALL_FAILURES,
    MOST_RATE_PAGES,
    RATE_SECONDS,
    LinkLedger,
)
from ledger_hand.ports import LedgerError, LedgerErrorKind

TODAY = date(2026, 11, 27)
REQUEST = RateRequest(
    currency_id="asset-eur",
    other_id="asset-usd",
    last_day=date(2026, 11, 20),
    enough_day=date(2026, 11, 20),
)
TOOLS = [{"name": name} for name in ("list_assets", RATE_TOOL, "propose_trade_add")]


def row(rate: str, day: str, base: str = "EUR", quote: str = "USD", **extra: Any) -> dict[str, Any]:
    """这个函数造账本汇率表的一行：1 个 `base` 换 `rate` 个 `quote`，日期 `day`，来源 manual。
    `extra` 里的字段会换掉原来的。
    """
    found = {
        "baseCurrencyAssetId": f"asset-{base.lower()}",
        "baseCurrencyCode": base,
        "quoteCurrencyAssetId": f"asset-{quote.lower()}",
        "quoteCurrencyCode": quote,
        "rate": rate,
        "rateDate": day,
        "source": "manual",
        "onlineSourceId": None,
    }
    return found | extra


def page(*rows: dict[str, Any], token: str | None = None) -> ToolAnswer:
    """这个函数造账本答的一页汇率：今天 2026-11-27，每页 50 行，`token` 是下一页的页标记。"""
    return ToolAnswer(
        kind=AnswerKind.RESULT,
        content={
            "kind": "exchange-rate-list",
            "todayDate": TODAY.isoformat(),
            "rates": list(rows),
            "pageSize": 50,
            "nextPageToken": token,
        },
    )


def error(code: str, message: str = "Invented words of the ledger.", **extra: Any) -> ToolAnswer:
    """这个函数造账本的一个错误答复：`code` 是错误码，`message` 是账本的话。"""
    return ToolAnswer(
        kind=AnswerKind.ERROR,
        content={"code": code, "category": "invalid-arguments", "message": message, **extra},
    )


class Clock:
    """这个类是假时钟：只有一条答复说它花了几秒，时间才往前走。"""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class RateLink:
    """这个类是假连接：按顺序放答复，每条各花指定的秒数，记下问过什么和肯等多久。"""

    def __init__(
        self,
        *script: tuple[ToolAnswer | Exception, float],
        clock: Clock,
        tools: list[dict[str, Any]] | None = TOOLS,
    ) -> None:
        self.script = list(script)
        self.clock = clock
        self.listed = tools
        self.asked: list[tuple[str, dict[str, Any], float]] = []

    def tools(self) -> list[dict[str, Any]]:
        """这个方法返回连接列出的工具清单；造它时给的是没有清单，就抛「没启动」的错。"""
        if self.listed is None:
            raise LedgerLinkError(LinkFailure.NOT_STARTED)
        return self.listed

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """这个方法同 `call_within`，肯等 60 秒。"""
        return self.call_within(name, arguments, 60.0)

    def call_within(self, name: str, arguments: Mapping[str, Any], seconds: float) -> ToolAnswer:
        """这个方法记下这次调用，放出下一条答复；答复花的秒数超过 `seconds` 就抛超时。"""
        self.asked.append((name, copy.deepcopy(dict(arguments)), seconds))
        assert self.script, f"nothing left to answer {name}"
        answer, took = self.script.pop(0)
        if took > seconds:
            self.clock.now += seconds
            raise LedgerLinkError(LinkFailure.TIMED_OUT, "waiting for an answer")
        self.clock.now += took
        if isinstance(answer, Exception):
            raise answer
        return answer


def plug(*script: tuple[ToolAnswer | Exception, float], **kept: Any) -> tuple[LinkLedger, RateLink]:
    """这个函数造真插头，接在一条按 `script` 放答复的假连接上，用假时钟；返回插头和假连接。"""
    clock = Clock()
    link = RateLink(*script, clock=clock, **kept)
    return LinkLedger(link, model_name="qwen2.5:7b", today=lambda: TODAY, timer=clock), link


def test_it_asks_for_the_two_moneys_up_to_the_latest_day_and_keeps_every_row_as_text() -> None:
    """问欧元和美元的汇率、最晚到 2026-11-20：调用带两种钱的编号和 `endDate`，肯等 `RATE_SECONDS`。
    读出两行（一行手填的，一行在线取的），原样存成文字；今天是 2026-11-27，没有更多，没有跳过的行。
    """
    online = row("0.925", "2026-11-19", "USD", "EUR", source="online", onlineSourceId="frankfurter")
    ledger, link = plug((page(row("1.08", "2026-11-20"), online), 0.1))

    listed = ledger.exchange_rates(REQUEST)

    assert link.asked == [
        (
            RATE_TOOL,
            {
                "currencyAssetId": "asset-eur",
                "otherCurrencyAssetId": "asset-usd",
                "endDate": "2026-11-20",
            },
            RATE_SECONDS,
        )
    ]
    assert listed.today == TODAY and not listed.more and listed.odd == 0
    assert [one.as_listed() for one in listed.rows] == [row("1.08", "2026-11-20"), online]


def test_pages_are_read_until_one_reaches_the_earliest_day() -> None:
    """要的最早日是 2026-11-15：第一页只到 11-20，带页标记 t1，要接着读。
    第二页到了 11-12，已经够早，不再读。共读出 3 行，没有更多。
    """
    ledger, link = plug(
        (page(row("1.1", "2026-11-20"), token="t1"), 0.1),
        (page(row("1.09", "2026-11-19"), row("1.08", "2026-11-12"), token="t2"), 0.1),
    )
    request = RateRequest(
        currency_id="asset-eur",
        other_id="asset-usd",
        last_day=date(2026, 11, 20),
        enough_day=date(2026, 11, 15),
    )

    listed = ledger.exchange_rates(request)

    assert [arguments.get("pageToken") for _, arguments, _ in link.asked] == [None, "t1"]
    assert [one.rate for one in listed.rows] == ["1.1", "1.09", "1.08"]
    assert not listed.more


def test_at_most_three_pages_are_read() -> None:
    """五页都带页标记、要的最早日是 11-01：只读 3 页（`MOST_RATE_PAGES`）。
    读出 3 行，标明还有更多。
    """
    pages = [(page(row("1.1", "2026-11-20"), token=f"t{n}"), 0.1) for n in range(5)]
    ledger, link = plug(*pages)
    request = RateRequest(
        currency_id="asset-eur",
        other_id="asset-usd",
        last_day=date(2026, 11, 20),
        enough_day=date(2026, 11, 1),
    )

    listed = ledger.exchange_rates(request)

    assert len(link.asked) == MOST_RATE_PAGES == 3
    assert listed.more and len(listed.rows) == 3


def test_a_ledger_that_changed_is_read_again_from_the_first_page_once_never_mixed() -> None:
    """第一页带页标记 t1，第二次账本说中途变了：从头再读一次。
    调用带的页标记依次是无、t1、无；读出的只有重读那次的 1.08，第一轮的 9.9 没混进来。
    """
    ledger, link = plug(
        (page(row("9.9", "2026-11-25"), token="t1"), 0.1),
        (error("LEDGER_CHANGED_START_FROM_FIRST_PAGE"), 0.1),
        (page(row("1.08", "2026-11-20")), 0.1),
    )

    listed = ledger.exchange_rates(REQUEST)

    assert [arguments.get("pageToken") for _, arguments, _ in link.asked] == [None, "t1", None]
    assert [one.rate for one in listed.rows] == ["1.08"]


@pytest.mark.parametrize("code", ["LEDGER_CHANGED_START_FROM_FIRST_PAGE", "INVALID_PAGE_TOKEN"])
def test_a_ledger_that_changes_twice_is_not_read(code: str) -> None:
    """账本两次都中途变了，或页标记无效：各试这两个代码，共调用 4 次后放弃。
    报 `LEDGER_CHANGED_START_FROM_FIRST_PAGE`。
    """
    ledger, link = plug(
        (page(row("1.1", "2026-11-25"), token="t1"), 0.1),
        (error(code), 0.1),
        (page(row("1.1", "2026-11-25"), token="t2"), 0.1),
        (error(code), 0.1),
    )

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert caught.value.code == "LEDGER_CHANGED_START_FROM_FIRST_PAGE"
    assert len(link.asked) == 4


def test_a_ledger_whose_tools_lack_it_has_no_tool_and_is_not_asked() -> None:
    """工具清单里没有汇率工具：报 `NO_RATE_TOOL`，种类 `OTHER`，一次也没有去问。"""
    ledger, link = plug(tools=[{"name": "list_assets"}, {"name": "propose_trade_add"}])

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert (caught.value.code, caught.value.kind) == (NO_RATE_TOOL, LedgerErrorKind.OTHER)
    assert link.asked == []


def test_a_ledger_that_answers_unknown_tool_has_no_tool() -> None:
    """读不到工具清单，去问账本答「不认识这个工具」（`UNKNOWN_TOOL`）：也报 `NO_RATE_TOOL`。"""
    ledger, _ = plug((error("UNKNOWN_TOOL"), 0.1), tools=None)

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert caught.value.code == NO_RATE_TOOL


def test_the_first_page_out_of_time_is_timed_out() -> None:
    """第一页的答复要 `RATE_SECONDS` 加 5 秒才来：报超时，种类 `TIMED_OUT`。
    错误码 `HAND_RATES_TIMED_OUT`；这次调用肯等的是 `RATE_SECONDS` 秒。
    """
    ledger, link = plug((page(row("1.08", "2026-11-20")), RATE_SECONDS + 5))

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert caught.value.kind is LedgerErrorKind.TIMED_OUT
    assert caught.value.code == "HAND_RATES_TIMED_OUT"
    assert [seconds for _, _, seconds in link.asked] == [RATE_SECONDS]


def test_each_later_page_waits_only_for_the_time_left() -> None:
    """第一页花了 20 秒，第二页要 15 秒：报超时。
    两次调用肯等的秒数依次是 `RATE_SECONDS` 和 `RATE_SECONDS` 减 20，只等剩下的时间。
    """
    ledger, link = plug(
        (page(row("1.1", "2026-11-25"), token="t1"), 20.0),
        (page(row("1.08", "2026-11-20")), 15.0),
    )

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert caught.value.kind is LedgerErrorKind.TIMED_OUT
    assert [seconds for _, _, seconds in link.asked] == [RATE_SECONDS, RATE_SECONDS - 20.0]


def test_a_row_lacking_a_field_is_passed_over_and_counted() -> None:
    """一页三行：一行缺日期，一行汇率是数字不是文字，一行正常。
    只读出正常的那行（汇率 1.07），另两行被跳过，数着 `odd` 是 2。
    """
    broken = row("1.08", "2026-11-20")
    del broken["rateDate"]
    numeric = row("1.08", "2026-11-20") | {"rate": 1.08}
    ledger, _ = plug((page(broken, numeric, row("1.07", "2026-11-19")), 0.1))

    listed = ledger.exchange_rates(REQUEST)

    assert listed.odd == 2
    assert [one.rate for one in listed.rows] == ["1.07"]


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("ASSET_IS_NOT_CURRENCY", LedgerErrorKind.OTHER),
        ("ASSET_NOT_FOUND", LedgerErrorKind.UNKNOWN_ASSET),
        ("LEDGER_NOT_READY", LedgerErrorKind.UNREACHABLE),
        ("UNEXPECTED_PROGRAM_ERROR", LedgerErrorKind.OTHER),
    ],
)
def test_the_ledgers_refusal_comes_back_with_its_code_and_words(
    code: str, kind: LedgerErrorKind
) -> None:
    """账本拒绝的四个错误码，各自带着账本的话和出错的字段：错误码和话原样交回。
    种类分别是：`ASSET_IS_NOT_CURRENCY` 为 `OTHER`，`ASSET_NOT_FOUND` 为 `UNKNOWN_ASSET`，
    `LEDGER_NOT_READY` 为 `UNREACHABLE`，`UNEXPECTED_PROGRAM_ERROR` 为 `OTHER`。
    """
    ledger, _ = plug((error(code, "Its own words.", field="otherCurrencyAssetId"), 0.1))

    with pytest.raises(LedgerError) as caught:
        ledger.exchange_rates(REQUEST)

    assert (caught.value.code, caught.value.kind, caught.value.message) == (
        code,
        kind,
        "Its own words.",
    )


def test_the_new_code_is_on_the_table_of_call_failures() -> None:
    """新的错误码 `ASSET_IS_NOT_CURRENCY` 在「整个调用被拒」的表里，种类是 `OTHER`。"""
    assert CALL_FAILURES["ASSET_IS_NOT_CURRENCY"] is LedgerErrorKind.OTHER
