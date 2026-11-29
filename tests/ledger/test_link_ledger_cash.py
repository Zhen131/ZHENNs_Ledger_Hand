"""这个文件测「真账本的插头读现金余额」，对着照账本说明文档写出来的答复测。
没有问过运行着的账本。三份样本照账本的 `assistant-link/README.md` 和它自己的测试写成。
样本的 `_source` 里写明了「not captured」（是写的，不是抓的），测试名里的 documented 就是这个意思。
另有几条答复直接在测试里造，例如「没有打开的账本」和几种不像说明文档的答复。
还测连接的工具清单：没列这个工具就不去调，列了就每次先读清单再调。
它存在是为了防插头把现金余额翻错，或者答复不像说明文档时，还给出一个数。
数字都是编的。
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import NO_CASH_TOOL
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_ledger import LinkLedger
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.ledger.test_link_ledger import SAMPLES, plug, sample


def test_documented_samples_say_they_were_written_not_captured() -> None:
    """三份现金余额样本（有余额、空的、未知工具）的 `_source` 里，都写着 not captured。
    它们记的工具都是 `get_cash_balances`，参数是空的。
    """
    for name in (
        "cash-balances-documented",
        "cash-balances-empty-documented",
        "cash-balances-unknown-tool-documented",
    ):
        kept = json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))
        assert "not captured" in kept["_source"]
        assert (kept["tool"], kept["arguments"]) == ("get_cash_balances", {})


def test_documented_balances_come_back_one_row_a_money_as_the_ledger_gave_them() -> None:
    """样本里有三种钱：USDT 1200.5、USD -30、CNY 0，日期 2026-11-25。
    读出来一种钱一行，原样；调用的是 `get_cash_balances`，参数是空的。
    """
    ledger, link = plug(("get_cash_balances", sample("cash-balances-documented")))

    balances = ledger.cash_balances()

    assert link.asked == [("get_cash_balances", {})]
    assert balances.day == date(2026, 11, 25)
    assert [(row.code, row.name, row.balance) for row in balances.balances] == [
        ("USDT", "Tether USD", Decimal("1200.5")),
        ("USD", "US Dollar", Decimal("-30")),
        ("CNY", "Chinese Yuan", Decimal("0")),
    ]


def test_documented_empty_balances_come_back_as_no_row() -> None:
    """样本里的余额清单是空的：读出来一行也没有。"""
    ledger, _ = plug(("get_cash_balances", sample("cash-balances-empty-documented")))

    assert ledger.cash_balances().balances == ()


def test_documented_unknown_tool_is_said_as_a_ledger_with_no_cash_tool() -> None:
    """账本答「不认识这个工具」：说成账本没有现金工具，错误码 `NO_CASH_TOOL`，种类 `OTHER`。"""
    ledger, _ = plug(("get_cash_balances", sample("cash-balances-unknown-tool-documented")))

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert raised.value.code == NO_CASH_TOOL
    assert raised.value.kind is LedgerErrorKind.OTHER


def test_documented_ledger_not_ready_stays_a_ledger_that_could_not_be_asked() -> None:
    """账本答 `LEDGER_NOT_READY`（没有打开的账本）：错误种类是 `UNREACHABLE`。
    错误码仍是它。意思是「没能问到」，不当成没有现金工具。
    """
    not_ready = ToolAnswer(
        kind=AnswerKind.ERROR,
        content={
            "code": "LEDGER_NOT_READY",
            "category": "temporarily-unavailable",
            "message": "No ledger is open.",
        },
    )
    ledger, _ = plug(("get_cash_balances", not_ready))

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert (raised.value.kind, raised.value.code) == (
        LedgerErrorKind.UNREACHABLE,
        "LEDGER_NOT_READY",
    )


@pytest.mark.parametrize(
    "content",
    [
        {"kind": "cash-balances", "todayDate": "not a day", "balances": []},
        {"kind": "cash-balances", "todayDate": "2026-11-25"},
        {"kind": "cash-balances", "todayDate": "2026-11-25", "balances": [{"currencyCode": "X"}]},
        {
            "kind": "cash-balances",
            "todayDate": "2026-11-25",
            "balances": [{"currencyCode": "USDT", "currencyName": "Tether", "balance": "a lot"}],
        },
    ],
    ids=["no day", "no list", "a row cut short", "no number"],
)
def test_an_answer_not_as_documented_is_a_failure_never_a_figure(
    content: dict[str, object],
) -> None:
    """四种不像说明文档的答复：日期不是日期；没有余额清单；一行只有代码；余额不是数字。
    每种都报 `HAND_ANSWER_UNEXPECTED`，不当成数字交回。
    """
    ledger, _ = plug(("get_cash_balances", ToolAnswer(kind=AnswerKind.RESULT, content=content)))

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert raised.value.code == "HAND_ANSWER_UNEXPECTED"


class _ListingLink:
    """这个类是假连接：像真连接一样会列出工具，每次调用放出 `answers` 里的下一条。"""

    def __init__(self, names: list[str], *answers: ToolAnswer | Exception) -> None:
        self.names = names
        self.answers = list(answers)
        self.asked: list[str] = []

    def tools(self) -> list[dict[str, str]]:
        self.asked.append("tools/list")
        return [{"name": name} for name in self.names]

    def call(self, name: str, arguments: object) -> ToolAnswer:
        self.asked.append(name)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


OLD_LINK_TOOLS = ["list_assets", "list_trades", "get_positions", "propose_trade_add"]


def test_a_link_that_does_not_list_the_tool_is_a_ledger_with_no_cash_tool_and_is_not_called() -> (
    None
):
    """连接没列 `get_cash_balances`：说成账本没有现金工具（`NO_CASH_TOOL`，种类 `OTHER`）。
    而且没有去调它，只读了一次工具清单。
    """
    # 2026-11-25 以前的连接，会把这个调用当 JSON-RPC 的 -32602 拒绝，
    # `link_client` 把它变成 `CALL_REFUSED`；因为先读清单，所以根本不会去调。
    refused = LedgerLinkError(LinkFailure.CALL_REFUSED, "Tool get_cash_balances not found")
    link = _ListingLink(OLD_LINK_TOOLS, refused)
    ledger = LinkLedger(link, model_name="qwen2.5:7b", today=lambda: date(2026, 11, 25))

    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert (raised.value.kind, raised.value.code) == (LedgerErrorKind.OTHER, NO_CASH_TOOL)
    assert link.asked == ["tools/list"]


def test_a_link_that_lists_the_tool_is_asked_each_time_and_still_takes_unknown_tool() -> None:
    """连接列了这个工具：每次问现金余额，都先读工具清单，再调用，共两遍。
    第一次读出 3 行；第二次账本答「不认识这个工具」，仍说成 `NO_CASH_TOOL`。
    """
    link = _ListingLink(
        [*OLD_LINK_TOOLS, "get_cash_balances"],
        sample("cash-balances-documented"),
        sample("cash-balances-unknown-tool-documented"),
    )
    ledger = LinkLedger(link, model_name="qwen2.5:7b", today=lambda: date(2026, 11, 25))

    assert len(ledger.cash_balances().balances) == 3
    with pytest.raises(LedgerError) as raised:
        ledger.cash_balances()

    assert raised.value.code == NO_CASH_TOOL
    assert link.asked == ["tools/list", "get_cash_balances"] * 2
