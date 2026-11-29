"""这个文件测交还给模型的查询结果。金额一律是原样的文字，每个金额都写明是哪种钱。

没算出来的数，交还的是原因，不是一个数。每笔卖出都带着它的盈亏。
程序自己的回答带一个状态词。
它存在是为了防模型拿到被改写或编出来的数，再把它说给用户。
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from ledger_hand.assistant.lookups import Lookup
from ledger_hand.assistant.results import (
    lookup_text,
    not_connected_text,
    positions_text,
)
from ledger_hand.assistant.tools import ToolName
from ledger_hand.core.ledger_records import LedgerTrade, PeriodRequest, PeriodSummary, TradeFilter
from ledger_hand.core.trade import Side
from ledger_hand.ledger.fake_ledger import FakeLedger


def trades_text(trades: Sequence[LedgerTrade]) -> str:
    """这个函数把这些买卖，按读工具交给模型的样子写成文字。"""
    listed = Lookup(tool=ToolName.LIST_TRADES, trades=tuple(trades), trade_count=len(trades))
    return lookup_text(listed)


def summary_text(summary: PeriodSummary) -> str:
    """这个函数把一段时间的汇总，按读工具交给模型的样子写成文字。"""
    return lookup_text(Lookup(tool=ToolName.GET_PERIOD_SUMMARY, summary=summary))


def test_holdings_name_their_money_and_give_a_reason_where_there_is_no_figure() -> None:
    """持仓结果里，每个资产写明用哪种钱买的：MSFT 是用 USD 买的，成本也是 USD。

    BTC 的数量是文字；ADA 没有市场价，浮动盈亏写成「没算出来」和原因，不给数。
    """
    held = {
        entry["asset"]: entry
        for entry in json.loads(positions_text(FakeLedger().positions()))["positions"]
    }

    assert held["MSFT"]["bought_with"] == "USD"
    assert held["MSFT"]["cost"]["currency"] == "USD"
    assert isinstance(held["BTC"]["quantity"], str)
    assert "market price" in held["ADA"]["unrealized_profit"]["not_worked_out"]


def test_a_sell_carries_its_profit_and_every_amount_is_text() -> None:
    """ETH 那笔卖出带着已实现盈亏 56.84221053 USDT，标价和手续费都用 USDT。

    数量、成交价、成交金额、手续费四个数都是文字。
    """
    (sell,) = json.loads(
        trades_text(FakeLedger().list_trades(TradeFilter(asset="ETH", side=Side.SELL)).trades)
    )["trades"]

    assert sell["realized_profit"] == {"amount": "56.84221053", "currency": "USDT"}
    assert (sell["priced_in"], sell["fee_in"]) == ("USDT", "USDT")
    assert all(isinstance(sell[name], str) for name in ("quantity", "price", "total", "fee"))


def test_sums_are_given_for_each_money_apart() -> None:
    """汇总按钱分开给：先 USD 后 USDT 各一组，不加在一起；一共 11 笔买卖。"""
    summary = json.loads(summary_text(FakeLedger().period_summary(PeriodRequest())))

    assert [entry["currency"] for entry in summary["by_currency"]] == ["USD", "USDT"]
    assert summary["trade_count"] == 11


def test_a_tool_not_built_yet_says_so() -> None:
    """还没接上账本的工具，回答的状态是「not_connected」。"""
    assert json.loads(not_connected_text())["status"] == "not_connected"
