"""这个文件测「成交金额不等于数量乘成交价」的牌，发给假账本时怎么处理。
真账本从 dev 提交 3f4223e（2026-11-27）起这样做。
收牌时，每格都给了、只有成交金额不对的牌，被留着：没备齐，不缺格。
成交金额上显示 `TOTAL_VALUE_MISMATCH`。再加上卖得比手里多，整张拒绝。
存它会被拒；它不改账本，存别的买卖也不会让它作废。
不收牌时，整条买卖发来也被拒；对得上的整张牌照常备齐。
它存在是为了防假账本和真账本的做法不一样。数字都是编的。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.core.proposals import CheckOutcome, ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError
from tests.ledger.test_cards_to_the_ledger import eth

# 0.1 个 ETH、成交价 2600 USDT，成交金额应是 260，不是 250。
OFF = {"total": Decimal("250")}


def taking() -> FakeLedger:
    """这个函数造一本收牌的演示账本。"""
    return demo_ledger().taking_cards()


def test_a_whole_card_whose_total_does_not_agree_is_kept_not_ready() -> None:
    """0.1 个 ETH、成交价 2600，成交金额却是 250（应是 260）的整张牌：收下留着，没备齐，不缺格。
    问题是 `TOTAL_VALUE_MISMATCH`，出在成交金额（`totalValue`），类别是 `check-failed`。
    它的状态是等着。
    """
    ledger = taking()

    (check,) = ledger.propose_cards((eth(**OFF),), "invented").checks

    assert check.outcome is CheckOutcome.PASSED
    assert check.ready is False and check.missing == ()
    assert check.problem is not None
    assert (check.problem.code, check.problem.field) == ("TOTAL_VALUE_MISMATCH", "totalValue")
    assert check.problem.category == "check-failed"
    assert check.proposal_id is not None
    status = ledger.proposal_status(check.proposal_id).status
    assert status is ProposalStatus.PENDING


def test_the_same_card_selling_more_than_held_is_turned_down_whole() -> None:
    """卖 1000 个 ETH、成交价 2600、成交金额 1：金额对不上，又卖得比手里多。
    整张拒绝，错误码仍是 `TOTAL_VALUE_MISMATCH`，信息里还带着「卖得比手里多」那一句。
    """
    ledger = taking()
    sell = eth(side=Side.SELL, quantity=Decimal("1000"), price=Decimal("2600"), total=Decimal("1"))

    (check,) = ledger.propose_cards((sell,), "invented").checks

    assert check.outcome is CheckOutcome.FAILED
    assert check.code == "TOTAL_VALUE_MISMATCH"
    assert check.message is not None and "more than was held" in check.message


def test_saving_it_is_refused_and_it_stays_pending_with_the_book_unchanged() -> None:
    """成交金额对不上的那张牌，存的时候被拒，错误码是 `TOTAL_VALUE_MISMATCH`。
    它的状态仍是等着，账本里的持仓没变。
    """
    ledger = taking()
    (check,) = ledger.propose_cards((eth(**OFF),), "invented").checks
    assert check.proposal_id is not None
    before = ledger.positions()

    with pytest.raises(LedgerError) as refused:
        ledger.save(check.proposal_id)

    assert refused.value.code == "TOTAL_VALUE_MISMATCH"
    assert ledger.proposal_status(check.proposal_id).status is ProposalStatus.PENDING
    assert ledger.positions() == before


def test_saving_another_trade_leaves_it_pending() -> None:
    """同时提议两张牌：一张成交金额对不上，一张整张都对。
    存对的那张后，它变成已存，对不上的那张仍是等着。
    """
    ledger = taking()
    off, whole = ledger.propose_cards((eth(**OFF), eth()), "invented").checks
    assert off.proposal_id is not None and whole.proposal_id is not None
    assert whole.ready is True

    ledger.save(whole.proposal_id)

    assert ledger.proposal_status(whole.proposal_id).status is ProposalStatus.SAVED
    assert ledger.proposal_status(off.proposal_id).status is ProposalStatus.PENDING


def test_a_card_kept_whose_total_does_not_agree_changes_no_book_for_the_cards_after() -> None:
    """先一张买 5 个 ETH、成交金额 1 的牌（对不上，留着），再一张卖「ETH 持仓加 1」的牌。
    第一张收下但没备齐；第二张被拒，因为留着的牌没有改账本，那笔卖出仍比手里多。
    """
    ledger = taking()
    held = sum((row.quantity for row in ledger.positions() if row.asset == "ETH"), start=Decimal(0))
    buy_off = eth(quantity=Decimal("5"), total=Decimal("1"))
    sell = eth(side=Side.SELL, quantity=held + Decimal("1"), total=(held + 1) * Decimal("2600"))

    first, second = ledger.propose_cards((buy_off, sell), "invented").checks

    assert first.outcome is CheckOutcome.PASSED and first.ready is False
    assert second.outcome is CheckOutcome.FAILED


@pytest.mark.parametrize("way", ["add", "update"])
def test_sent_whole_with_no_cards_taken_it_is_turned_down(way: str) -> None:
    """不收牌的演示账本，整条买卖发来，成交金额 250 对不上，被拒，错误码是 `TOTAL_VALUE_MISMATCH`。
    两种发法都试：新增一笔，和改账本里最后一笔。
    """
    ledger = demo_ledger()
    facts = eth(**OFF).facts
    assert facts is not None

    if way == "add":
        (check,) = ledger.propose_add((facts,), "invented").checks
    else:
        trade = ledger.list_trades(TradeFilter()).trades[-1]
        (check,) = ledger.propose_update(trade.id, facts, "invented").checks

    assert check.outcome is CheckOutcome.FAILED
    assert check.code == "TOTAL_VALUE_MISMATCH"


def test_a_whole_card_that_agrees_is_still_taken_ready() -> None:
    """成交金额 260 对得上的整张牌，照常收下，而且备齐。"""
    (check,) = taking().propose_cards((eth(),), "invented").checks

    assert check.outcome is CheckOutcome.PASSED and check.ready is True
