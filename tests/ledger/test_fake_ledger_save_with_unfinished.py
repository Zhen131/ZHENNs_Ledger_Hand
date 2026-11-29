"""这个文件测假账本里「存一笔买卖，旁边有张有空格的牌在等」的情形。
真账本只存被要求的那一条提议，旁边有空格的牌原样等着。
假账本也这样：存一张整张的牌，只把这一笔写进账本、标成已存。
有空格的牌仍然等着，不论它只是有空格，还是三个数也对不上。数字都是编的。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from tests.ledger.test_cards_to_the_ledger import eth

DAY = TradeFilter(first_day=date(2026, 11, 24), last_day=date(2026, 11, 24), asset="ETH")

# 两种有空格的牌：一是没写手续费；二是没写手续费，成交金额也不对。
# 0.1 个 ETH、成交价 2600 USDT，成交金额应是 260，不是 250。
UNFINISHED = {
    "no fee": {"fee": None, "fee_asset": None},
    "no fee and a total that does not agree": {
        "fee": None,
        "fee_asset": None,
        "total": Decimal("250"),
    },
}


def taking() -> FakeLedger:
    """这个函数造一本收牌的演示账本。"""
    return demo_ledger().taking_cards()


def eth_on_the_day(ledger: FakeLedger) -> int:
    """这个函数数 2026-11-24 这天账本里 ETH 的买卖有几笔。"""
    return len(ledger.list_trades(DAY).trades)


@pytest.mark.parametrize("unfinished", UNFINISHED.values(), ids=UNFINISHED.keys())
def test_saving_a_whole_card_leaves_the_unfinished_one_pending(
    unfinished: dict[str, object],
) -> None:
    """同时提议一张有空格的牌和一张整张的牌，前一张没备齐，后一张备齐。
    存整张的牌后：它变成已存，有空格的那张仍是等着，当天 ETH 的买卖多一笔。
    有空格的牌试两种：只是没写手续费；没写手续费、而且成交金额 250 对不上。
    """
    ledger = taking()
    waiting, whole = ledger.propose_cards((eth(**unfinished), eth()), "invented").checks
    assert waiting.proposal_id is not None and whole.proposal_id is not None
    assert waiting.ready is False and whole.ready is True
    before = eth_on_the_day(ledger)

    ledger.save(whole.proposal_id)

    assert ledger.proposal_status(whole.proposal_id).status is ProposalStatus.SAVED
    assert ledger.proposal_status(waiting.proposal_id).status is ProposalStatus.PENDING
    assert eth_on_the_day(ledger) == before + 1
