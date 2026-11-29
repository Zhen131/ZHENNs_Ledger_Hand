"""这个文件测「账本接口」：读买卖、持仓、汇总，和提议、存下、拒绝。
带 `ledger` 夹具的测试，对 `PLUGS` 里每一种插头都要通过，现在只有假账本一种。
以后接上真账本的插头，就把它加进 `PLUGS`，过同样的测试。
另有几条只对假账本测，例如一天的两头、截短、存了一条让另一条作废。
每条测试都从编造的账开始，资产、买卖、市场价不抄任何真实的。
它存在是为了防不同的插头对同一件事给出不一样的结果。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.ledger_records import (
    LedgerTrade,
    MoneyAmount,
    NotWorkedOut,
    PeriodRequest,
    Pricing,
    TradeFacts,
    TradeFilter,
)
from ledger_hand.core.proposals import TARGET_NOT_FOUND, CheckOutcome, ProposalStatus
from ledger_hand.core.trade import Side
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind, LedgerPort

BUDAPEST = ZoneInfo(INVENTED_ZONE)
PLUGS: dict[str, Callable[[], LedgerPort]] = {"fake": FakeLedger}


@pytest.fixture(params=sorted(PLUGS))
def ledger(request: pytest.FixtureRequest) -> LedgerPort:
    """这个夹具给 `PLUGS` 里的每一种插头各造一个账本接口，用到它的测试每种跑一遍。"""
    return PLUGS[request.param]()


def day(year: int, month: int, number: int) -> TradeFilter:
    """这个函数造只查某一天的买卖过滤条件。"""
    one = date(year, month, number)
    return TradeFilter(first_day=one, last_day=one)


def listed(ledger: LedgerPort, trade_filter: TradeFilter) -> tuple[LedgerTrade, ...]:
    """这个函数列出符合 `trade_filter` 的买卖，并断言没有被截短。"""
    found = ledger.list_trades(trade_filter)
    assert not found.cut
    return found.trades


def facts(
    side: Side, asset: str, quantity: str, *, quote: str = "USDT", when: int = 23
) -> TradeFacts:
    """这个函数造一笔编的买卖：成交价 10，成交金额是数量乘 10，手续费 0.1，在 OKX，
    默认 11 月 23 日 12:00。手续费用 `quote` 那种钱付。
    """
    return TradeFacts(
        occurred=datetime(2026, 11, when, 12, 0, tzinfo=BUDAPEST),
        side=side,
        asset=asset,
        quantity=Decimal(quantity),
        price=Decimal("10"),
        total=Decimal(quantity) * 10,
        quote=quote,
        fee=Decimal("0.1"),
        fee_asset=quote,
        platform="OKX",
        note="",
        raw_text=f"Bought {quantity} {asset} at 10 on OKX.",
        zone=None,
        date_only=False,
        cost_rate=None,
    )


# --- 读 ---


def test_the_assets_include_two_moneys_that_can_price_a_trade(ledger: LedgerPort) -> None:
    """资产里有 USDT、USD、BTC、ETH、ADA；其中能给买卖标价的只有 USDT 和 USD。"""
    assets = {asset.code: asset for asset in ledger.list_assets()}

    assert {"USDT", "USD", "BTC", "ETH", "ADA"} <= set(assets)
    pricing = {code for code, asset in assets.items() if asset.pricing is Pricing.CAN_PRICE}
    assert pricing == {"USDT", "USD"}


def test_6_october_holds_exactly_a_btc_buy_and_an_eth_buy_each_naming_its_money_and_fee(
    ledger: LedgerPort,
) -> None:
    """10 月 6 日正好两笔：买 BTC、买 ETH，两笔的编号不同。
    标价的钱都是 USDT，手续费用 BTC、ETH 或 USDT 付，买入没有已实现盈亏。
    """
    trades = listed(ledger, day(2026, 10, 6))

    assert [(trade.facts.asset, trade.facts.side) for trade in trades] == [
        ("BTC", Side.BUY),
        ("ETH", Side.BUY),
    ]
    for trade in trades:
        assert trade.facts.quote == "USDT"
        assert trade.facts.fee_asset in {"BTC", "ETH", "USDT"}
        assert trade.realized is None
    assert len({trade.id for trade in trades}) == 2


def test_25_september_holds_exactly_one_ada_buy(ledger: LedgerPort) -> None:
    """9 月 25 日正好一笔：买 ADA。"""
    trades = listed(ledger, day(2026, 9, 25))

    assert [(trade.facts.asset, trade.facts.side) for trade in trades] == [("ADA", Side.BUY)]


def test_a_filter_by_asset_and_side_narrows_the_list(ledger: LedgerPort) -> None:
    """只查 ETH 的卖出：列出来正好一笔，是 ETH 的卖出。"""
    sells = listed(ledger, TradeFilter(asset="ETH", side=Side.SELL))

    assert [trade.facts.asset for trade in sells] == ["ETH"]
    assert all(trade.facts.side is Side.SELL for trade in sells)


def test_a_sell_carries_its_profit_by_the_moving_average(ledger: LedgerPort) -> None:
    """ETH 的那笔卖出（卖 0.2 个）带着已实现盈亏 56.84221053 USDT，用移动平均成本算。"""
    (sell,) = listed(ledger, TradeFilter(asset="ETH", side=Side.SELL))

    # 先买 0.42 个花 960.54 加手续费 0.96054，再买 0.15 个花 366.9 加手续费 0.3669。
    # 共 0.57 个，成本 1328.76744。卖 0.2 个，带走成本 1328.76744 × 0.2 ÷ 0.57 = 466.23418947。
    # 收进 523.6 - 0.5236 = 523.0764，所以盈利 56.84221053 USDT。
    assert sell.realized == MoneyAmount(currency="USDT", amount=Decimal("56.84221053"))


def test_a_stock_bought_with_dollars_is_summed_apart_from_the_coins(ledger: LedgerPort) -> None:
    """10 月整月共 5 笔，按币种分成 USD 和 USDT 两组汇总，两组不混在一起。
    USD 花 1237.11、收 0；USDT 花 874.808、收 920.32；USD 买 1 卖 0，USDT 买 2 卖 2。
    USDT 的已实现盈亏全来自卖出，来自转账的是 0。
    """
    summary = ledger.period_summary(
        PeriodRequest(first_day=date(2026, 10, 1), last_day=date(2026, 10, 31))
    )

    totals = {totals.currency: totals for totals in summary.by_currency}
    assert summary.trade_count == 5
    assert set(totals) == {"USD", "USDT"}
    usd, usdt = totals["USD"], totals["USDT"]
    assert (usd.spent, usd.received) == (
        MoneyAmount(currency="USD", amount=Decimal("1237.11")),
        MoneyAmount(currency="USD", amount=Decimal(0)),
    )
    assert usdt.spent == MoneyAmount(currency="USDT", amount=Decimal("874.808"))
    assert usdt.received == MoneyAmount(currency="USDT", amount=Decimal("920.32"))
    assert isinstance(usdt.realized, MoneyAmount)
    # 每一组只数自己的买和卖；汇总的笔数是全部的。
    assert (usd.buy_count, usd.sell_count, usdt.buy_count, usdt.sell_count) == (1, 0, 2, 2)
    assert usdt.realized_from_sells == usdt.realized
    assert usdt.realized_from_transfers == MoneyAmount(currency="USDT", amount=Decimal(0))


def test_a_holding_with_no_market_price_gives_a_reason_not_a_figure(ledger: LedgerPort) -> None:
    """持仓有 ADA、BTC、ETH、MSFT 四个。ADA 没有市场价，账面盈亏给的是「算不出来」和理由，
    不是数字；BTC 的账面盈亏是一个金额；MSFT 用美元，它的成本也用美元。
    """
    held = {position.asset: position for position in ledger.positions()}

    assert set(held) == {"ADA", "BTC", "ETH", "MSFT"}
    assert isinstance(held["ADA"].unrealized, NotWorkedOut)
    assert "market price" in held["ADA"].unrealized.reason
    assert isinstance(held["BTC"].unrealized, MoneyAmount)
    assert held["MSFT"].currency == "USD"
    assert held["MSFT"].cost.currency == "USD"


def test_an_asset_the_ledger_does_not_know_is_an_error_when_listing(ledger: LedgerPort) -> None:
    """按账本里没有的资产 DOGE 列买卖：报错，种类是 `UNKNOWN_ASSET`，错误码是 `unknown_asset`。"""
    with pytest.raises(LedgerError) as caught:
        ledger.list_trades(TradeFilter(asset="DOGE"))

    assert caught.value.kind is LedgerErrorKind.UNKNOWN_ASSET
    assert caught.value.code == "unknown_asset"


def test_a_day_counts_both_its_ends_on_the_trades_own_clock() -> None:
    """两笔买入都在 11 月 30 日 23:59，一笔按上海时间，一笔按纽约时间，各按自己的钟点都算当天。
    查 11 月 30 日，两笔都在；查 12 月 1 日，一笔也没有；按 11 月 30 日汇总，笔数是 2。
    """
    # 纽约那笔按 UTC 已是 12 月 1 日，但按它自己的钟点仍是 11 月 30 日。
    shanghai = dataclasses.replace(
        facts(Side.BUY, "BTC", "0.01"),
        occurred=datetime(2026, 11, 30, 23, 59, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    new_york = dataclasses.replace(
        facts(Side.BUY, "ETH", "0.02"),
        occurred=datetime(2026, 11, 30, 23, 59, tzinfo=ZoneInfo("America/New_York")),
    )
    ledger = FakeLedger(trades=(("t-a", shanghai), ("t-b", new_york)))

    last_of_november = listed(ledger, day(2026, 11, 30))
    first_of_december = listed(ledger, day(2026, 12, 1))
    both_ends = listed(
        ledger, TradeFilter(first_day=date(2026, 11, 30), last_day=date(2026, 11, 30))
    )

    assert [trade.id for trade in last_of_november] == ["t-b", "t-a"] or [
        trade.id for trade in last_of_november
    ] == ["t-a", "t-b"]
    assert first_of_december == ()
    assert {trade.id for trade in both_ends} == {"t-a", "t-b"}
    summary = ledger.period_summary(
        PeriodRequest(first_day=date(2026, 11, 30), last_day=date(2026, 11, 30))
    )
    assert summary.trade_count == 2


def test_a_list_longer_than_the_most_listed_keeps_the_latest_and_says_it_was_cut() -> None:
    """最多列 4 笔时，虚构账本的 11 笔只留最近 4 笔（t-08 到 t-11），并说明被截短了。
    只查 10 月 6 日（2 笔）的那次没有被截短。
    """
    ledger = FakeLedger(most_listed=4)

    found = ledger.list_trades(TradeFilter())

    # 虚构账本共 11 笔，最近 4 笔是 t-08 到 t-11。
    assert found.cut
    assert [trade.id for trade in found.trades] == ["t-08", "t-09", "t-10", "t-11"]
    assert not ledger.list_trades(day(2026, 10, 6)).cut


# --- 提议 ---

SAID = "Bought 0.01 BTC and 5 DOGE at 10 on OKX."


def test_a_pending_proposal_changes_nothing_until_it_is_saved() -> None:
    """提议新增一笔买 0.01 个 BTC：通过，只有一个提议编号，状态是等着。
    存下之前，账本里的买卖和持仓都没变。
    存下后多一笔、持仓变了，状态是已存，新买卖编号是 t-12，`said` 记着发来的那句话。
    """
    ledger = FakeLedger()
    before = (listed(ledger, TradeFilter()), ledger.positions())

    result = ledger.propose_add((facts(Side.BUY, "BTC", "0.01"),), SAID)

    assert result.all_passed
    (proposal,) = result.proposal_ids
    assert (listed(ledger, TradeFilter()), ledger.positions()) == before
    assert ledger.proposal_status(proposal).status is ProposalStatus.PENDING

    ledger.save(proposal)

    assert len(listed(ledger, TradeFilter())) == len(before[0]) + 1
    assert ledger.positions() != before[1]
    state = ledger.proposal_status(proposal)
    assert state.status is ProposalStatus.SAVED
    assert state.trade_id == "t-12"
    assert ledger.said == [SAID]


def test_every_trade_comes_back_with_the_words_it_was_recorded_from() -> None:
    """账本里每笔买卖列出来都带着记下它时的原话。
    存一笔原话前后带空格和换行的买入，读回来的原话和发的一模一样。
    """
    ledger = FakeLedger()
    said = "  Bought 0.01 BTC at 10 on OKX.\n"
    proposed = dataclasses.replace(facts(Side.BUY, "BTC", "0.01"), raw_text=said)

    assert all(trade.facts.raw_text for trade in listed(ledger, TradeFilter()))
    (proposal,) = ledger.propose_add((proposed,), said).proposal_ids
    ledger.save(proposal)

    (added,) = [t for t in listed(ledger, TradeFilter()) if t.facts == proposed]
    assert added.facts.raw_text == said


def test_a_rejected_proposal_changes_nothing() -> None:
    """提议删掉第一笔买卖，再拒绝它：状态是已拒绝，账本里的买卖不变。"""
    ledger = FakeLedger()
    before = listed(ledger, TradeFilter())
    (proposal,) = ledger.propose_delete(before[0].id, "delete the first one").proposal_ids

    ledger.reject(proposal)

    assert ledger.proposal_status(proposal).status is ProposalStatus.REJECTED
    assert listed(ledger, TradeFilter()) == before


def test_saving_one_proposal_leaves_the_others_that_still_fit_pending() -> None:
    """先后提议买 0.01 个 BTC 和买 0.01 个 ETH，存了第一个。
    第二个仍是等着，因为它放进账本还是行的。
    """
    ledger = FakeLedger()
    (first,) = ledger.propose_add((facts(Side.BUY, "BTC", "0.01"),), SAID).proposal_ids
    (second,) = ledger.propose_add((facts(Side.BUY, "ETH", "0.01"),), SAID).proposal_ids

    ledger.save(first)

    assert ledger.proposal_status(second).status is ProposalStatus.PENDING


def test_saving_one_voids_the_others_it_spoils_and_says_why() -> None:
    """对 ETH 的那笔卖出，先提议删掉它，再提议把它的手续费改成 0.4。
    存了删除之后，修改那条作废，原因代码是 `TARGET_CHANGED`，并带着说明。
    """
    ledger = FakeLedger()
    trades = listed(ledger, TradeFilter(asset="ETH", side=Side.SELL))
    (sell,) = trades
    (delete,) = ledger.propose_delete(sell.id, "delete the ETH sell").proposal_ids
    changed = dataclasses.replace(sell.facts, fee=Decimal("0.4"))
    (change,) = ledger.propose_update(sell.id, changed, "fee 0.4").proposal_ids

    ledger.save(delete)

    state = ledger.proposal_status(change)
    assert state.status is ProposalStatus.VOID
    assert state.reason == "TARGET_CHANGED" and state.message


def test_two_trades_one_with_an_unknown_asset_wait_one_and_turn_one_down(
    ledger: LedgerPort,
) -> None:
    """一次提议两笔：买 0.01 个 BTC，买 5 个 DOGE（账本里没有）。
    第一笔通过，编号 `proposal-1`，状态是等着；第二笔失败，错误码 `unknown_asset`，没有编号。
    """
    result = ledger.propose_add(
        (facts(Side.BUY, "BTC", "0.01"), facts(Side.BUY, "DOGE", "5")), SAID
    )

    assert [check.outcome for check in result.checks] == [
        CheckOutcome.PASSED,
        CheckOutcome.FAILED,
    ]
    assert result.checks[0].proposal_id == "proposal-1"
    assert result.checks[1].proposal_id is None
    assert result.checks[1].code == "unknown_asset"
    assert result.checks[1].message
    assert result.proposal_ids == ("proposal-1",)
    assert not result.all_passed and not result.none_passed
    assert ledger.proposal_status("proposal-1").status is ProposalStatus.PENDING


def test_three_trades_taken_wait_under_three_identifiers(ledger: LedgerPort) -> None:
    """一次提议三笔（买 0.01 个 BTC、0.2 个 ETH、30 个 ADA），都收下，
    编号依次是 `proposal-1`、`proposal-2`、`proposal-3`。
    """
    result = ledger.propose_add(
        (
            facts(Side.BUY, "BTC", "0.01"),
            facts(Side.BUY, "ETH", "0.2"),
            facts(Side.BUY, "ADA", "30"),
        ),
        SAID,
    )

    assert result.proposal_ids == ("proposal-1", "proposal-2", "proposal-3")


def test_selling_more_than_is_held_fails_the_check(ledger: LedgerPort) -> None:
    """卖 5 个 BTC，比手里多：检查失败，错误码 `sells_more_than_held`，没有提议编号。"""
    result = ledger.propose_add((facts(Side.SELL, "BTC", "5"),), SAID)

    assert result.checks[0].outcome is CheckOutcome.FAILED
    assert result.checks[0].code == "sells_more_than_held"
    assert result.none_passed and result.proposal_ids == ()


def test_a_money_that_cannot_price_a_trade_fails_the_check(ledger: LedgerPort) -> None:
    """用 BTC 给 ETH 的买卖标价，而 BTC 不能标价：检查失败，错误码 `cannot_price`。"""
    result = ledger.propose_add((facts(Side.BUY, "ETH", "0.01", quote="BTC"),), SAID)

    assert result.checks[0].code == "cannot_price"


def test_a_change_or_a_deletion_that_leaves_a_later_sell_short_fails_the_check() -> None:
    """先删掉 9 月的 BTC 买入并存下，只剩 10 月那笔，还够盖住 10 月 21 日卖的 0.006 个。
    再提议把 10 月那笔挪到 10 月 22 日，或者删掉它：两个检查都失败，
    错误码 `sells_more_than_held`，没有提议编号。
    """
    ledger = FakeLedger()
    september, october = listed(
        ledger, TradeFilter(asset="BTC", side=Side.BUY, last_day=date(2026, 10, 6))
    )
    # 9 月那笔买入没了，10 月那笔单独还够盖住 10 月 21 日卖的 0.006 个 BTC。
    # 把它挪到那笔卖出之后，或者删掉它，就不够了。
    (first,) = ledger.propose_delete(september.id, "delete it").proposal_ids
    ledger.save(first)
    moved = dataclasses.replace(october.facts, occurred=datetime(2026, 10, 22, tzinfo=BUDAPEST))

    changed = ledger.propose_update(october.id, moved, "move it")
    deleted = ledger.propose_delete(october.id, "delete it")

    for result in (changed, deleted):
        assert result.checks[0].code == "sells_more_than_held"
        assert result.proposal_ids == ()


def test_a_change_or_deletion_of_a_trade_not_in_the_ledger_fails_its_check(
    ledger: LedgerPort,
) -> None:
    """对账本里没有的 t-99，提议删除或提议更改，检查都失败，错误码是 `TARGET_NOT_FOUND`。"""
    for result in (
        ledger.propose_delete("t-99", "delete it"),
        ledger.propose_update("t-99", facts(Side.BUY, "BTC", "0.01"), "change it"),
    ):
        (check,) = result.checks
        assert check.outcome is CheckOutcome.FAILED
        assert check.code == TARGET_NOT_FOUND


def test_a_failing_ledger_raises_its_failure_on_every_call() -> None:
    """造账本时给了「连不上」的错：问持仓就抛出这同一个错，`calls` 里只记了这一次 `positions`。"""
    failure = LedgerError(LedgerErrorKind.UNREACHABLE, "offline", "The ledger is not open.")
    ledger = FakeLedger(failure=failure)

    with pytest.raises(LedgerError) as caught:
        ledger.positions()

    assert caught.value is failure
    assert ledger.calls == ["positions"]
