"""这个文件测插头的几种少见情形：一次发十一笔，和账本答了不认识的状态。
十一笔分两次发（`MOST_PER_CALL` 是 10）。第一次就超时，整个提议报超时。
第一次已被收下、第二次失败时，前十笔当作等着交回。
第十一笔按失败的样子说，例如超时的说「可能已经到了账本」，而且绝不再发。
前十笔的结果写法照抓来的样本 `propose-add-two-taken.json`，编号是编的。
账本答的状态本程序不认识，只算一般失败，不算程序错。数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.proposals import CheckOutcome
from ledger_hand.ledger.link_client import AnswerKind, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_ledger import MOST_PER_CALL
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.ledger.test_link_ledger import ASSETS, SAID, facts, plug


def taken(count: int) -> ToolAnswer:
    """这个函数造账本对一次提议的答复：`count` 笔都被收下，编号从 invented-01 起。
    写法照样本 `propose-add-two-taken`。
    """
    results = [{"ok": True, "proposalId": f"invented-{n:02d}"} for n in range(1, count + 1)]
    return ToolAnswer(kind=AnswerKind.RESULT, content={"results": results})


ELEVEN = tuple(
    facts(quantity=Decimal(f"0.0{n}"), total=Decimal(f"{n}00")) for n in range(1, 10)
) + (
    facts(quantity=Decimal("0.1"), total=Decimal("6000")),
    facts(quantity=Decimal("0.2"), total=Decimal("12000")),
)


def test_eleven_trades_go_in_two_calls_of_ten_and_one() -> None:
    """一次提议十一笔：分两次调用，一次 10 笔、一次 1 笔，共得到 11 个检查结果。"""
    assert MOST_PER_CALL == 10
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(10)), ("propose_trade_add", taken(1)))

    result = ledger.propose_add(ELEVEN, SAID)

    assert len(result.checks) == 11
    assert [len(arguments["trades"]) for name, arguments in link.asked[1:]] == [10, 1]


def test_a_second_call_timing_out_keeps_ten_and_says_the_last_may_have_arrived() -> None:
    """第二次调用超时：前十笔当作等着交回，编号是 invented-01 到 invented-10。
    第十一笔得失败检查 `HAND_MAY_HAVE_ARRIVED`，信息说可能已经到了账本，也提到账本的待处理清单。
    绝不重发：问过的依次是列资产、第一次、第二次，之后没有了。
    """
    timed_out = LedgerLinkError(LinkFailure.TIMED_OUT, "waiting for an answer")
    ledger, link = plug(ASSETS, ("propose_trade_add", taken(10)), ("propose_trade_add", timed_out))

    result = ledger.propose_add(ELEVEN, SAID)

    assert result.proposal_ids == tuple(f"invented-{n:02d}" for n in range(1, 11))
    last = result.checks[10]
    assert (last.outcome, last.code) == (CheckOutcome.FAILED, "HAND_MAY_HAVE_ARRIVED")
    assert "may already have reached the ledger" in (last.message or "")
    assert "pending list" in (last.message or "")
    # 绝不重发：列资产、第一次、第二次，之后没有。
    assert link.names() == ["list_assets", "propose_trade_add", "propose_trade_add"]


def test_a_second_call_finding_the_page_gone_keeps_ten_and_says_the_last_was_not_sent() -> None:
    """第二次调用时账本说页面断开了（`LEDGER_PAGE_DISCONNECTED`）：前十笔照样交回。
    第十一笔的错误码是 `LEDGER_PAGE_DISCONNECTED`，信息是「It was not sent: 」加账本的话。
    """
    gone = ToolAnswer(
        kind=AnswerKind.ERROR,
        content={
            "code": "LEDGER_PAGE_DISCONNECTED",
            "category": "temporarily-unavailable",
            "message": "The ledger page disconnected.",
        },
    )
    ledger, _ = plug(ASSETS, ("propose_trade_add", taken(10)), ("propose_trade_add", gone))

    result = ledger.propose_add(ELEVEN, SAID)

    assert len(result.proposal_ids) == 10
    last = result.checks[10]
    assert (last.code, last.message) == (
        "LEDGER_PAGE_DISCONNECTED",
        "It was not sent: The ledger page disconnected.",
    )


def test_a_first_call_that_times_out_is_still_the_ledgers_failure() -> None:
    """第一次调用就超时：整个提议报账本的失败，种类是 `TIMED_OUT`。"""
    timed_out = LedgerLinkError(LinkFailure.TIMED_OUT, "waiting for an answer")
    ledger, _ = plug(ASSETS, ("propose_trade_add", timed_out))

    with pytest.raises(LedgerError) as raised:
        ledger.propose_add(ELEVEN, SAID)

    assert raised.value.kind is LedgerErrorKind.TIMED_OUT


def test_a_status_word_this_program_does_not_know_is_a_plain_failure() -> None:
    """账本答的状态是 "archived"，本程序不认识：报一般失败。
    种类 `OTHER`，错误码 `HAND_STATUS_UNKNOWN`；信息里带着 'archived'，并请用户去看账本。
    """
    odd = ToolAnswer(
        kind=AnswerKind.RESULT, content={"proposalId": "invented-01", "status": "archived"}
    )
    ledger, _ = plug(("get_proposal_status", odd))

    with pytest.raises(LedgerError) as raised:
        ledger.proposal_status("invented-01")

    assert (raised.value.kind, raised.value.code) == (LedgerErrorKind.OTHER, "HAND_STATUS_UNKNOWN")
    assert "'archived'" in raised.value.message
    assert "please look at the ledger" in raised.value.message
