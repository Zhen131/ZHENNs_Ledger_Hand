"""这个文件测一份提议现在是什么状态，以及演示账本上的存下和拒绝。
状态每次都向账本去问；账本答不出时，就如实说答不出。
存下和拒绝只对演示账本有用，换成别的账本什么都不做。
它存在是为了防状态说错，或把真账本当演示账本改了。买卖都是编的。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.ledger_records import TradeFacts, TradeFilter
from ledger_hand.core.proposals import ProposalState, ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.flows.standing import (
    DemoOutcome,
    LedgerKind,
    demo_reject,
    demo_save,
    standing,
)
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError, LedgerErrorKind

BUY = TradeFacts(
    occurred=datetime(2026, 11, 24, 9, 40, tzinfo=ZoneInfo("Europe/Budapest")),
    side=Side.BUY,
    asset="BTC",
    quantity=Decimal("0.02"),
    price=Decimal("94900"),
    total=Decimal("1898"),
    quote="USDT",
    fee=Decimal("2"),
    fee_asset="USDT",
    platform="Binance",
    note="",
    raw_text="invented",
    zone=None,
    date_only=False,
    cost_rate=None,
)


class NotTheDemo:
    """这个类是一个不是演示账本的假账本，只会回答一份提议现在是什么状态。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def proposal_status(self, proposal_id: str) -> ProposalState:
        """这个方法记下被问的提议编号，总说这份提议在等确认。"""
        self.calls.append(proposal_id)
        return ProposalState(proposal_id=proposal_id, status=ProposalStatus.PENDING)


def proposed(ledger: FakeLedger) -> str:
    (proposal,) = ledger.propose_add((BUY,), "invented").proposal_ids
    return proposal


def test_the_two_kinds_name_the_demo_ledger_as_invented_and_the_page_as_real() -> None:
    """账本分两种，演示和页面。演示的说明里写着是演示、不是你的真账本。
    页面的说明里写着是你的账本页面、你的真账本。
    """
    assert [kind.name for kind in LedgerKind] == ["DEMO", "PAGE"]
    assert "demo" in LedgerKind.DEMO.value
    assert "not your real ledger" in LedgerKind.DEMO.value
    assert "your ledger page" in LedgerKind.PAGE.value
    assert "your real ledger" in LedgerKind.PAGE.value


def test_a_pending_proposal_is_said_pending_then_saved_after_a_demo_save() -> None:
    """新提议的状态是在等确认；在演示账本上存下以后，状态变成已存下，账本里多了 1 笔买卖。"""
    ledger = FakeLedger()
    proposal = proposed(ledger)
    before = len(ledger.list_trades(TradeFilter()).trades)

    assert standing(ledger, proposal).status is ProposalStatus.PENDING
    done = demo_save(ledger, proposal)

    assert done.outcome is DemoOutcome.DONE
    assert standing(ledger, proposal).status is ProposalStatus.SAVED
    assert len(ledger.list_trades(TradeFilter()).trades) == before + 1


def test_a_demo_reject_leaves_the_book_as_it_was() -> None:
    """在演示账本上拒绝一份提议，状态变成已拒绝，账本里的买卖和原来一样。"""
    ledger = FakeLedger()
    proposal = proposed(ledger)
    before = ledger.list_trades(TradeFilter()).trades

    assert demo_reject(ledger, proposal).outcome is DemoOutcome.DONE
    assert standing(ledger, proposal).status is ProposalStatus.REJECTED
    assert ledger.list_trades(TradeFilter()).trades == before


def test_an_unknown_proposal_is_said_as_the_ledgers_failure_not_as_a_status() -> None:
    """问一份账本里没有的提议，得到的不是状态，而是账本说「找不到」的错误。"""
    now = standing(FakeLedger(), "proposal-9")

    assert now.status is None
    assert now.failure is not None and now.failure.kind is LedgerErrorKind.NOT_FOUND


def test_a_ledger_that_fails_is_said_as_failing() -> None:
    """账本连不上时，得到的没有状态，只有账本给的那个错误。"""
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "unreachable", "Invented: no answer.")

    now = standing(FakeLedger(failure=failure), "proposal-1")

    assert now.status is None and now.failure is failure


def test_saving_what_is_no_longer_pending_is_the_ledgers_refusal() -> None:
    """提议已经被拒绝，再存下就失败，错误码是 `proposal_not_pending`，是账本不收。"""
    ledger = FakeLedger()
    proposal = proposed(ledger)
    demo_reject(ledger, proposal)

    done = demo_save(ledger, proposal)

    assert done.outcome is DemoOutcome.FAILED
    assert done.failure is not None and done.failure.code == "proposal_not_pending"


def test_with_any_other_ledger_save_and_reject_do_nothing() -> None:
    """对不是演示账本的假账本，存下和拒绝都说不是演示账本，账本一次都没被问过。"""
    other = NotTheDemo()

    assert demo_save(other, "proposal-1").outcome is DemoOutcome.NOT_DEMO  # type: ignore[arg-type]
    assert demo_reject(other, "proposal-1").outcome is DemoOutcome.NOT_DEMO  # type: ignore[arg-type]
    assert other.calls == []
