"""这个文件测交给模型的查询结果里新加的字段：只加新的，原来的字段名和值都不变。

真的账本会给出虚构账本里没有的情况。
例如只知道日子的买卖、日期晚于今天的买卖、给了但不可靠的盈亏、加不起来的总数。
还有转移拿走的成本、不可靠的成本、已作废的提议。
每一种都变成模型看到的一个独立字段，放在原有字段旁边。这里的数都是编的。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

from ledger_hand.assistant.lookups import when_text
from ledger_hand.assistant.results import (
    ledger_error_text,
    positions_text,
    status_text,
)
from ledger_hand.core.ledger_records import (
    AssetRealized,
    CurrencyTotals,
    LedgerTrade,
    MoneyAmount,
    NotWorkedOut,
    PeriodRequest,
    PeriodSummary,
    Position,
    TradeFacts,
)
from ledger_hand.core.proposals import ProposalState, ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.assistant.test_results import summary_text, trades_text


def usd(amount: str) -> MoneyAmount:
    """这个函数造一笔 USD 的金额，数目是 `amount`。"""
    return MoneyAmount(currency="USD", amount=Decimal(amount))


def nvda(*, date_only: bool) -> TradeFacts:
    """这个函数造一笔编的 NVDA 卖出：10 个、成交价 180、成交金额 1800 USD。

    `date_only` 决定只知道日子，还是有具体时刻。
    """
    occurred = (
        datetime(2026, 11, 14, tzinfo=timezone.utc)
        if date_only
        else datetime(2026, 11, 14, 15, 30, tzinfo=timezone.utc)
    )
    return TradeFacts(
        occurred=occurred,
        side=Side.SELL,
        asset="NVDA",
        quantity=Decimal("10"),
        price=Decimal("180"),
        total=Decimal("1800"),
        quote="USD",
        fee=Decimal("1"),
        fee_asset="USD",
        platform="",
        note="",
        raw_text=None,
        zone=None,
        date_only=date_only,
        cost_rate=None,
    )


def test_a_trade_known_only_to_its_day_is_its_day_alone_never_midnight() -> None:
    """只知道日子的买卖，时间只写日期「2026-11-14」，绝不写成午夜 00:00。

    它还带「只有日期」「日期晚于今天」和「盈亏不可靠」三个新字段。
    """
    trade = LedgerTrade(
        id="t-1",
        facts=nvda(date_only=True),
        realized=usd("48"),
        realized_unreliable="a fee was paid in BNB",
        dated_after_today=True,
    )

    (entry,) = json.loads(trades_text((trade,)))["trades"]

    assert entry["time"] == "2026-11-14"
    assert "00:00" not in json.dumps(entry)
    assert entry["date_only"] is True
    assert entry["dated_after_today"] is True
    assert entry["realized_profit"] == {"amount": "48", "currency": "USD"}
    assert entry["realized_profit_not_reliable"] == "a fee was paid in BNB"
    assert when_text(trade.facts) == "2026-11-14"


def test_a_trade_with_its_time_has_none_of_the_added_fields() -> None:
    """有具体时刻、盈亏可靠的买卖，时间写完整，也没有上面那三个新字段。"""
    trade = LedgerTrade(
        id="t-1",
        facts=nvda(date_only=False),
        realized=usd("48"),
        realized_unreliable=None,
        dated_after_today=False,
    )

    (entry,) = json.loads(trades_text((trade,)))["trades"]

    assert entry["time"] == "2026-11-14T15:30:00+00:00"
    assert not {"date_only", "dated_after_today", "realized_profit_not_reliable"} & set(entry)
    assert when_text(trade.facts) == "2026-11-14 15:30"


def group(**changed: object) -> CurrencyTotals:
    """这个函数造一组编的 USD 汇总：买 2 笔、卖 1 笔、花 2952、收 1199、盈亏 48。

    `changed` 里的项再覆盖。
    """
    fields: dict[str, object] = {
        "currency": "USD",
        "buy_count": 2,
        "sell_count": 1,
        "spent": usd("2952"),
        "received": usd("1199"),
        "fees": (usd("3"),),
        "realized": usd("48"),
        "realized_from_sells": usd("48"),
        "realized_from_transfers": usd("0"),
        "by_asset": (AssetRealized(asset="AAPL", realized=usd("48"), unreliable=None),),
    }
    fields.update(changed)
    return CurrencyTotals(**fields)  # type: ignore[arg-type]


def test_one_group_is_handed_as_before() -> None:
    """汇总只有一种钱时，交给模型的结构和以前完全一样：花了 2952、收了 1199、盈亏 48 USD。"""
    summary = PeriodSummary(request=PeriodRequest(), by_currency=(group(),))

    assert json.loads(summary_text(summary)) == {
        "trade_count": 3,
        "by_currency": [
            {
                "currency": "USD",
                "spent_on_buys": "2952",
                "received_from_sells": "1199",
                "realized_profit": {"amount": "48", "currency": "USD"},
            }
        ],
        "fees": [{"amount": "3", "currency": "USD"}],
    }


def test_two_groups_say_their_own_counts_and_fees_and_a_sum_not_added_says_why() -> None:
    """汇总有 USD 和 USDT 两种钱时，各自写自己的笔数和手续费。

    USDT 那组的「花了多少」算不出，就写原因；它还带转移拿走的成本 -60 和不可靠的盈亏。
    """
    usdt = group(
        currency="USDT",
        buy_count=3,
        sell_count=1,
        spent=NotWorkedOut(reason="一笔买入算不出花了多少"),
        received=MoneyAmount(currency="USDT", amount=Decimal("2797")),
        fees=(MoneyAmount(currency="USDT", amount=Decimal("10.5")),),
        realized=MoneyAmount(currency="USDT", amount=Decimal("135")),
        realized_from_sells=MoneyAmount(currency="USDT", amount=Decimal("195")),
        realized_from_transfers=MoneyAmount(currency="USDT", amount=Decimal("-60")),
        by_asset=(
            AssetRealized(
                asset="BTC",
                realized=MoneyAmount(currency="USDT", amount=Decimal("135")),
                unreliable="a fee of BTC was paid in BNB",
            ),
        ),
    )
    summary = PeriodSummary(request=PeriodRequest(), by_currency=(group(), usdt))

    handed = json.loads(summary_text(summary))

    assert handed["trade_count"] == 7
    first, second = handed["by_currency"]
    assert (first["buy_count"], first["sell_count"], second["buy_count"]) == (2, 1, 3)
    assert first["fees"] == [{"amount": "3", "currency": "USD"}]
    assert second["spent_on_buys"] == {"not_worked_out": "一笔买入算不出花了多少"}
    assert second["received_from_sells"] == "2797"
    assert second["realized_from_sells"] == {"amount": "195", "currency": "USDT"}
    assert second["cost_taken_out_by_transfers"] == {"amount": "-60", "currency": "USDT"}
    assert second["realized_not_reliable"] == [
        {
            "asset": "BTC",
            "realized_profit": {"amount": "135", "currency": "USDT"},
            "why": "a fee of BTC was paid in BNB",
        }
    ]
    assert "cost_taken_out_by_transfers" not in first
    assert not any(key.startswith("partial") for key in json.dumps(handed))


def test_a_holding_keeps_bought_with_for_its_own_money_and_says_a_cost_not_reliable() -> None:
    """NVDA 持仓写明是用 USD 买的，成本 1801 USD，浮动盈亏因没有市场价而写原因。

    成本不可靠时，多一个「成本不可靠」字段说明原因。
    """
    holding = Position(
        asset="NVDA",
        currency="USD",
        quantity=Decimal("10"),
        cost=usd("1801"),
        cost_unreliable="a fee was paid in another asset",
        unrealized=NotWorkedOut(reason="没有能用的市场价，算不出市值和浮动盈亏"),
    )

    (entry,) = json.loads(positions_text((holding,)))["positions"]

    assert entry == {
        "asset": "NVDA",
        "bought_with": "USD",
        "quantity": "10",
        "cost": {"amount": "1801", "currency": "USD"},
        "unrealized_profit": {"not_worked_out": "没有能用的市场价，算不出市值和浮动盈亏"},
        "cost_not_reliable": "a fee was paid in another asset",
    }


def test_one_proposal_is_handed_as_before_and_a_void_one_says_why() -> None:
    """一条等待中的提议，结果和以前一样；已作废的提议多写作废原因和说明。

    两条混在一起时，总状态是「mixed」，再按顺序列出每条的状态。
    """
    pending = ProposalState(proposal_id="p-1", status=ProposalStatus.PENDING)
    void = ProposalState(
        proposal_id="p-2",
        status=ProposalStatus.VOID,
        reason="ASSISTANT_DISCONNECTED",
        message="已断开和助手的连接。",
    )

    assert json.loads(status_text((pending,))) == {"proposal": "p-1", "status": "pending"}
    assert json.loads(status_text((void,))) == {
        "proposal": "p-2",
        "status": "void",
        "void_reason": "ASSISTANT_DISCONNECTED",
        "message": "已断开和助手的连接。",
    }
    both = json.loads(status_text((pending, void)))
    assert (both["proposal"], both["status"]) == ("p-1", "mixed")
    assert [one["status"] for one in both["proposals"]] == ["pending", "void"]


def test_a_timeout_and_a_forgotten_proposal_say_what_they_mean_and_others_do_not() -> None:
    """账本超时，和提议找不到，错误里各多一句「这意味着什么」。

    超时的那句写「不要再发一次」，找不到的那句写「不代表没存下」。别的错只有状态、代码和话。
    """
    late = LedgerError(LedgerErrorKind.TIMED_OUT, "LEDGER_PAGE_TIMEOUT", "Too late.")
    forgotten = LedgerError(LedgerErrorKind.RESULT_UNKNOWN, "PROPOSAL_NOT_FOUND", "找不到。")
    plain = LedgerError(LedgerErrorKind.UNKNOWN_ASSET, "ASSET_NOT_FOUND", "No such asset.")

    assert "do not send it again" in json.loads(ledger_error_text(late))["what_it_means"]
    assert "not mean it was not saved" in json.loads(ledger_error_text(forgotten))["what_it_means"]
    assert json.loads(ledger_error_text(plain)) == {
        "status": "ledger_error",
        "code": "ASSET_NOT_FOUND",
        "message": "No such asset.",
    }
