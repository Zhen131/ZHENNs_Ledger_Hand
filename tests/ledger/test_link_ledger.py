"""这个文件测「真账本的插头」`LinkLedger`：对着账本真实答过的话来测。
分几块：资产、列买卖、汇总、持仓、原话和模型名的长度、提议、提议状态、失败和错误码表。
大多数答复来自 `tests/ledger/samples/`，是 2026-11-25 抓来的账本自己的答复。
由一个假连接按顺序放出，并记下插头问了什么；有一条走真的连接客户端。
抓不到的几条，照账本的 `assistant-link/README.md` 写，写的地方都注明了。
它存在是为了防插头把账本的话翻错，或者发给账本的参数不对。数字都是编的。
"""

from __future__ import annotations

import copy
import dataclasses
import json
from collections.abc import Mapping
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.assistant.lookups import when_text
from ledger_hand.core.ledger_records import (
    MOST_TRADES_LISTED,
    AssetKind,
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
from ledger_hand.ledger.link_client import AnswerKind, LedgerLink, ToolAnswer
from ledger_hand.ledger.link_failures import LedgerLinkError, LinkFailure
from ledger_hand.ledger.link_ledger import (
    ALL_TIME_START,
    CALL_FAILURES,
    MODEL_NAME_MOST,
    SOURCE_TEXT_MOST,
    TRADE_REFUSALS,
    LinkLedger,
    codes_on_no_table,
)
from ledger_hand.ports import LedgerError, LedgerErrorKind
from tests.ledger.test_link_client import ledger_folder, node, setup

__all__ = ["ledger_folder", "node"]  # 假连接的几个夹具，下面要用。

SAMPLES = Path(__file__).resolve().parent / "samples"
TODAY = date(2026, 11, 25)
MODEL = "qwen2.5:7b"
SAID = "今天10:15买了0.01 BTC，价格60000 USDT，手续费0"


def sample(name: str) -> ToolAnswer:
    """这个函数读 `samples/` 里名为 `name` 的账本答复，造成一个 `ToolAnswer`。"""
    answer = json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))["answer"]
    return ToolAnswer(kind=AnswerKind(answer["kind"]), content=answer["content"])


def written_from_the_readme(code: str, message: str) -> ToolAnswer:
    """这个函数造一个抓来的样本里没有的账本错误。
    写法照账本说明文档给每个错误的样子。
    """
    return ToolAnswer(
        kind=AnswerKind.ERROR,
        content={"code": code, "category": "temporarily-unavailable", "message": message},
    )


class SampleLink:
    """这个类是假连接，按顺序放账本的答复，并记下问过什么。
    每条答复必须由它回答的那个工具来问。
    """

    def __init__(self, *script: tuple[str, ToolAnswer | Exception]) -> None:
        self.script = list(script)
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolAnswer:
        """这个方法记下这次调用，并放出下一条答复；问的工具和答复对不上就断言失败。"""
        self.asked.append((name, copy.deepcopy(dict(arguments))))
        assert self.script, f"nothing left to answer {name}"
        tool, answer = self.script.pop(0)
        assert tool == name, f"asked {name}, the script answers {tool}"
        if isinstance(answer, Exception):
            raise answer
        return answer

    def names(self) -> list[str]:
        """这个方法按顺序返回问过的工具名。"""
        return [name for name, _ in self.asked]


def plug(*script: tuple[str, ToolAnswer | Exception]) -> tuple[LinkLedger, SampleLink]:
    """这个函数造真插头，接在一个按 `script` 放答复的假连接上，返回插头和假连接。"""
    link = SampleLink(*script)
    return LinkLedger(link, model_name=MODEL, today=lambda: TODAY), link


ASSETS = ("list_assets", sample("list-assets"))


# --- 资产 ---


def test_assets_carry_their_kind_whether_they_price_a_trade_and_their_own_money() -> None:
    """每个资产带着种类、能不能给买卖标价，和它自己用的钱。
    BTC 的编号 asset-btc、币、标价用 USDT；NVDA 是股票、用 USD；CNY 是现金。
    能给买卖标价的只有 USDT、USD、CNY 三个。
    """
    ledger, _ = plug(ASSETS)

    assets = {asset.code: asset for asset in ledger.list_assets()}

    assert (assets["BTC"].id, assets["BTC"].kind, assets["BTC"].price_currency) == (
        "asset-btc",
        AssetKind.CRYPTO,
        "USDT",
    )
    assert (assets["NVDA"].kind, assets["NVDA"].price_currency) == (AssetKind.STOCK, "USD")
    assert assets["CNY"].kind is AssetKind.CASH
    assert {code for code, a in assets.items() if a.pricing is Pricing.CAN_PRICE} == {
        "USDT",
        "USD",
        "CNY",
    }


# --- 列买卖 ---


def test_trades_come_oldest_first_and_a_day_only_trade_is_its_day_alone() -> None:
    """不加条件列买卖：只调一次 `list_trades`，最老的在前，没有被截短。
    只记了日期的 NVDA 那笔，就是 2026-11-14 这一天，没有时区。
    BTC 卖出那笔是上海时间 2026-11-16 03:00，已实现盈亏 195 USDT，平台和备注都是空。
    """
    ledger, link = plug(("list_trades", sample("list-trades-no-filter")))

    listed = ledger.list_trades(TradeFilter())

    assert link.asked == [("list_trades", {})]
    assert not listed.cut
    # 最老的在前：账本自己是按真实时刻、最新的在前，这里倒过来。
    newest_first = [row["tradeId"] for row in sample("list-trades-no-filter").content["trades"]]
    assert [trade.id for trade in listed.trades] == newest_first[::-1]
    nvda = next(trade for trade in listed.trades if trade.facts.asset == "NVDA")
    assert nvda.facts.date_only and nvda.facts.day == date(2026, 11, 14)
    assert when_text(nvda.facts) == "2026-11-14"
    assert nvda.facts.zone is None
    sell = next(t for t in listed.trades if t.facts.asset == "BTC" and t.facts.side is Side.SELL)
    assert sell.facts.occurred == datetime(2026, 11, 16, 3, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert sell.facts.zone == "Asia/Shanghai"
    assert sell.realized == MoneyAmount(currency="USDT", amount=Decimal("195"))
    assert sell.realized_unreliable is None
    assert (sell.facts.platform, sell.facts.note) == ("", "")


def test_the_ledgers_own_machine_text_is_never_taken_for_the_users_words() -> None:
    """账本自己页面记的买卖，原话是它的机器文字，不是用户说的：读出来原话是没有。
    另一份样本里本程序存下的那笔，原话原样读出。
    """
    ledger, _ = plug(("list_trades", sample("list-trades-no-filter")))

    listed = ledger.list_trades(TradeFilter())

    assert all(trade.facts.raw_text is None for trade in listed.trades)
    (zoned,) = ledger_with_zoned_trade()
    assert zoned.facts.raw_text == "Ledger Hand sample capture: invented trades only"


def ledger_with_zoned_trade() -> tuple[Any, ...]:
    """这个函数用样本造插头，读 2026-11-20 那一天的买卖，返回读出的买卖。"""
    ledger, _ = plug(("list_trades", sample("list-trades-on-2026-11-20-after-zoned-save")))
    day = date(2026, 11, 20)
    return ledger.list_trades(TradeFilter(first_day=day, last_day=day)).trades


def test_a_day_is_asked_as_both_its_ends_and_a_trade_falls_on_its_own_clock() -> None:
    """查 2026-11-20 这一天：发出去的开始日期和结束日期都是 2026-11-20。
    样本里那笔是纽约时间 22:30，按 UTC 已是 21 日，但按它自己的钟点仍算 20 日。
    """
    ledger, link = plug(("list_trades", sample("list-trades-on-2026-11-20-after-zoned-save")))

    (trade,) = ledger.list_trades(
        TradeFilter(first_day=date(2026, 11, 20), last_day=date(2026, 11, 20))
    ).trades

    assert link.asked == [("list_trades", {"startDate": "2026-11-20", "endDate": "2026-11-20"})]
    # 纽约 20 日 22:30，按 UTC 是 21 日 03:30：它仍算在 20 日。
    assert trade.facts.day == date(2026, 11, 20)
    assert trade.facts.occurred.astimezone(timezone.utc).day == 21


def test_every_page_is_read_and_the_second_asks_with_the_first_pages_token() -> None:
    """账本分两页答：第一页 50 笔，第二页 17 笔，共读出 67 笔，没有被截短。
    第二次调用带的是第一页给的页标记。
    """
    first = sample("list-trades-page-1")
    ledger, link = plug(("list_trades", first), ("list_trades", sample("list-trades-page-2")))

    listed = ledger.list_trades(TradeFilter())

    assert len(listed.trades) == 50 + 17
    assert not listed.cut
    assert link.asked[1] == ("list_trades", {"pageToken": first.content["nextPageToken"]})


def test_a_ledger_changed_in_between_starts_again_and_never_mixes_two_runs() -> None:
    """读完第一页后，账本说中途变了（`LEDGER_CHANGED_START_FROM_FIRST_PAGE`），就从头再读。
    读出 67 笔，编号没有重复，两轮的结果没混；第三次调用是不带页标记的第一页。
    """
    changed = written_from_the_readme(
        "LEDGER_CHANGED_START_FROM_FIRST_PAGE", "The ledger changed since the previous page."
    )
    ledger, link = plug(
        ("list_trades", sample("list-trades-page-1")),
        ("list_trades", changed),
        ("list_trades", sample("list-trades-page-1")),
        ("list_trades", sample("list-trades-page-2")),
    )

    listed = ledger.list_trades(TradeFilter())

    assert len(listed.trades) == 67
    assert len({trade.id for trade in listed.trades}) == 67
    assert link.asked[2] == ("list_trades", {})


def test_a_ledger_that_keeps_changing_is_given_up_on_after_three_new_starts() -> None:
    """每次读完第一页，账本都说页标记无效：重来三次、一共四轮后放弃。
    报 `LEDGER_CHANGED_START_FROM_FIRST_PAGE`，共调用了 8 次。
    """
    changed = written_from_the_readme("INVALID_PAGE_TOKEN", "Start again.")
    script = [("list_trades", sample("list-trades-page-1")), ("list_trades", changed)] * 4
    ledger, link = plug(*script)

    with pytest.raises(LedgerError) as caught:
        ledger.list_trades(TradeFilter())

    assert caught.value.code == "LEDGER_CHANGED_START_FROM_FIRST_PAGE"
    assert len(link.asked) == 8


def test_more_than_two_thousand_trades_keep_the_latest_two_thousand_and_say_so() -> None:
    """账本的买卖超过 2000 笔时，读了 41 页（每页 50 笔）后只留最近 2000 笔。
    结果标明被截短了。
    """
    page = sample("list-trades-page-1")
    pages = MOST_TRADES_LISTED // 50 + 1
    ledger, link = plug(*[("list_trades", page)] * pages)

    listed = ledger.list_trades(TradeFilter())

    assert listed.cut
    assert len(listed.trades) == MOST_TRADES_LISTED == 2000
    assert len(link.asked) == 41


def test_trades_of_one_asset_are_asked_by_its_identifier() -> None:
    """按资产 BTC、买入来查：先列资产，第二次调用带的是编号 `asset-btc` 和 `buy`。
    读出两笔，资产都是 BTC。
    """
    ledger, link = plug(ASSETS, ("list_trades", sample("list-trades-asset")))

    listed = ledger.list_trades(TradeFilter(asset="BTC", side=Side.BUY))

    assert link.asked[1] == ("list_trades", {"assetId": "asset-btc", "side": "buy"})
    assert [trade.facts.asset for trade in listed.trades] == ["BTC", "BTC"]


def test_trades_asked_by_a_money_are_told_apart_with_the_ledgers_own_sentence() -> None:
    """按现金 USDT 查买卖：报 `ASSET_IS_CURRENCY`。
    错误信息是账本自己的话，以「这个编号是现金货币」开头。
    """
    ledger, _ = plug(ASSETS, ("list_trades", sample("list-trades-asset-is-currency")))

    with pytest.raises(LedgerError) as caught:
        ledger.list_trades(TradeFilter(asset="USDT"))

    assert caught.value.kind is LedgerErrorKind.ASSET_IS_CURRENCY
    assert caught.value.message.startswith("这个编号是现金货币")


def twin_assets() -> ToolAnswer:
    """这个函数造一份账本的资产清单：在抓来的样本上，加一只代码也是 BTC 的股票。
    账本说明文档说币和股票可以共用代码；抓来的样本里没有这种。
    """
    answer = sample("list-assets")
    content = copy.deepcopy(dict(answer.content))
    content["assets"].append(
        {
            "assetId": "asset-stock-btc",
            "assetCode": "BTC",
            "assetName": "Invented BTC Holdings",
            "assetKind": "stock",
            "stockMarket": "US",
            "priceCurrencyAssetId": "asset-usd",
            "priceCurrencyCode": "USD",
            "canBeTradeCurrency": False,
        }
    )
    return ToolAnswer(kind=AnswerKind.RESULT, content=content)


def test_a_code_two_assets_share_is_never_picked_from() -> None:
    """账本里两个资产共用代码 BTC（一个币、一个股票）：按 BTC 查买卖，不替用户挑。
    报 `HAND_SAME_CODE`，信息里写明是哪两个，只调了 `list_assets`。
    """
    ledger, link = plug(("list_assets", twin_assets()))

    with pytest.raises(LedgerError) as caught:
        ledger.list_trades(TradeFilter(asset="BTC"))

    assert caught.value.code == "HAND_SAME_CODE"
    assert "Bitcoin (crypto) and Invented BTC Holdings (stock)" in caught.value.message
    assert link.names() == ["list_assets"]


# --- 汇总 ---


def test_all_time_runs_from_1970_to_today_and_each_money_is_a_group_of_its_own() -> None:
    """「全部时间」从 1970-01-01 查到今天 2026-11-25，每种钱各是一组。
    USD 买 2 卖 1，花 2952、收 1199、手续费 3，已实现盈亏 48，按资产只有 AAPL 的 48。
    USDT 买 3 卖 1；总笔数 7。
    """
    ledger, link = plug(("get_period_summary", sample("period-summary-all-time")))

    summary = ledger.period_summary(PeriodRequest())

    assert link.asked == [
        ("get_period_summary", {"startDate": "1970-01-01", "endDate": "2026-11-25"})
    ]
    assert date(1970, 1, 1) == ALL_TIME_START
    usd, usdt = summary.by_currency
    assert (usd.currency, usd.buy_count, usd.sell_count) == ("USD", 2, 1)
    assert usd.spent == MoneyAmount(currency="USD", amount=Decimal("2952"))
    assert usd.received == MoneyAmount(currency="USD", amount=Decimal("1199"))
    assert usd.fees == (MoneyAmount(currency="USD", amount=Decimal("3")),)
    assert usd.realized == MoneyAmount(currency="USD", amount=Decimal("48"))
    assert usd.realized_from_transfers == MoneyAmount(currency="USD", amount=Decimal("0"))
    assert [(row.asset, row.realized.amount) for row in usd.by_asset] == [("AAPL", Decimal("48"))]
    assert (usdt.buy_count, usdt.sell_count) == (3, 1)
    assert summary.trade_count == 2 + 1 + 3 + 1


def test_a_sum_the_ledger_could_not_add_up_is_its_reason_never_the_partial_number() -> None:
    """账本说 USDT 一组里「花了多少」没能加出来，并附一个部分和 6505。
    读出来是「算不出来」加账本给的理由，部分和 6505 不会出现。
    """
    answer = sample("period-summary-all-time")
    content = copy.deepcopy(dict(answer.content))
    # 在样本上照说明文档的字段改：一笔买入没能算进去。
    group = content["currencyGroups"][1]
    group["buyTotalSpent"] = None
    group["buyTotalSpentMissingReasons"] = ["一笔买入算不出花了多少"]
    group["partialBuyTotalSpent"] = "6505"
    group["partialBuyTotalSpentLeftOutTradeCount"] = 1
    ledger, _ = plug(("get_period_summary", ToolAnswer(kind=AnswerKind.RESULT, content=content)))

    usdt = ledger.period_summary(PeriodRequest()).by_currency[1]

    assert usdt.spent == NotWorkedOut(reason="一笔买入算不出花了多少")
    assert "6505" not in repr(usdt)


def test_one_assets_sums_add_its_trades_money_here_and_take_its_profit_from_the_ledger() -> None:
    """只查 BTC 一个资产：先查汇总，再列资产，再按 BTC 的编号列买卖。
    USDT 一组：买 1 卖 1，花 6505、收 2797，手续费共 8，盈亏 195 取自账本给的那一行。
    来自转账的盈亏是「算不出来」。
    """
    ledger, link = plug(
        ("get_period_summary", sample("period-summary-all-time")),
        ASSETS,
        ("list_trades", sample("list-trades-asset")),
    )

    summary = ledger.period_summary(PeriodRequest(asset="BTC"))

    assert link.asked[2] == (
        "list_trades",
        {"startDate": "1970-01-01", "endDate": "2026-11-25", "assetId": "asset-btc"},
    )
    (usdt,) = summary.by_currency
    # 买入花了 6505 USDT，卖出收进 2797 USDT（手续费已算在里面）。
    # 手续费分别是 5 和 3 USDT，账本自己给的 BTC 盈亏是 195 USDT。
    assert (usdt.currency, usdt.buy_count, usdt.sell_count) == ("USDT", 1, 1)
    assert usdt.spent == MoneyAmount(currency="USDT", amount=Decimal("6505"))
    assert usdt.received == MoneyAmount(currency="USDT", amount=Decimal("2797"))
    assert usdt.fees == (MoneyAmount(currency="USDT", amount=Decimal("8")),)
    assert usdt.realized == MoneyAmount(currency="USDT", amount=Decimal("195"))
    assert isinstance(usdt.realized_from_transfers, NotWorkedOut)


def test_one_trade_whose_money_the_ledger_could_not_work_out_leaves_its_sum_not_worked_out() -> (
    None
):
    """其中一笔买入的金额，账本说算不出，原因是手续费的币没有市场价。
    USDT 的「花了多少」就是「算不出来」加这个原因。
    另有一笔日期晚于今天的卖出，不进任何和：卖出仍是 1 笔，收进 2797。
    """
    answer = sample("list-trades-asset")
    content = copy.deepcopy(dict(answer.content))
    # 在样本上照说明文档的字段改：一笔的金额算不出来。
    content["trades"][1]["cashSpentOrReceived"] = None
    content["trades"][1]["cashSpentOrReceivedMissingReason"] = "手续费的币没有市场价"
    future = copy.deepcopy(content["trades"][0])
    future["tradeId"], future["isDatedAfterToday"] = "trade-later", True
    content["trades"].insert(0, future)
    ledger, _ = plug(
        ("get_period_summary", sample("period-summary-all-time")),
        ASSETS,
        ("list_trades", ToolAnswer(kind=AnswerKind.RESULT, content=content)),
    )

    (usdt,) = ledger.period_summary(PeriodRequest(asset="BTC")).by_currency

    assert usdt.spent == NotWorkedOut(reason="手续费的币没有市场价")
    # 日期晚于今天的卖出不进任何和：仍是 1 笔卖出、2797，和之前一样。
    assert (usdt.sell_count, usdt.received) == (
        1,
        MoneyAmount(currency="USDT", amount=Decimal("2797")),
    )


# --- 持仓 ---


def test_holdings_leave_the_sold_out_out_and_are_in_each_assets_own_money() -> None:
    """持仓不含卖光的，只有 BTC、ETH、NVDA、ADA；每个用自己资产的钱。
    NVDA 数量 10，用美元，成本 1801 美元；浮动盈亏是「算不出来」，理由是账本的话。
    成本没有被标成不精确。
    """
    ledger, _ = plug(("get_positions", sample("positions")), ASSETS)

    held = {position.asset: position for position in ledger.positions()}

    assert set(held) == {"BTC", "ETH", "NVDA", "ADA"}
    nvda = held["NVDA"]
    assert (nvda.currency, nvda.quantity, nvda.cost) == (
        "USD",
        Decimal("10"),
        MoneyAmount(currency="USD", amount=Decimal("1801")),
    )
    assert nvda.unrealized == NotWorkedOut(reason="没有能用的市场价，算不出市值和浮动盈亏")
    assert nvda.cost_unreliable is None


def test_a_holding_of_an_asset_the_ledger_lists_as_cash_is_never_handed_back() -> None:
    """账本把 USDT 列为现金，持仓答复里即使有一行 USDT（数量 250），也不交回。
    交回的只有 BTC、ETH、NVDA、ADA；调用了 `get_positions` 和 `list_assets`。
    """
    answer = sample("positions")
    rows = answer.content["positions"]
    usdt = {**rows[1], "assetId": "asset-usdt", "assetCode": "USDT", "quantity": "250"}
    held = ToolAnswer(kind=answer.kind, content={**answer.content, "positions": [*rows, usdt]})
    ledger, link = plug(("get_positions", held), ASSETS)

    codes = {position.asset for position in ledger.positions()}

    assert "USDT" not in codes
    assert codes == {"BTC", "ETH", "NVDA", "ADA"}
    assert link.names() == ["get_positions", "list_assets"]


def test_words_longer_than_the_ledger_keeps_are_not_sent_nor_cut_short() -> None:
    """用户的原话比账本留的上限多一个字（上限 16384）：什么也不发，也不截短。
    提议新增两笔、提议删除一笔，每笔都得「原话太长」的失败检查（`HAND_SAID_TOO_LONG`）。
    """
    ledger, link = plug()
    said = "买" * (SOURCE_TEXT_MOST + 1)

    added = ledger.propose_add((facts(), facts()), said)
    deleted = ledger.propose_delete("trade-1", said)

    assert [check.code for check in added.checks] == ["HAND_SAID_TOO_LONG"] * 2
    assert all(check.outcome is CheckOutcome.FAILED for check in added.checks)
    assert [check.code for check in deleted.checks] == ["HAND_SAID_TOO_LONG"]
    assert link.asked == []


def test_words_as_long_as_the_ledger_keeps_are_measured_in_its_own_characters() -> None:
    """原话是 8193 个表情符号。账本按它自己的字符算，每个表情算 2 个，共 16386，超过 16384。
    提议新增得 `HAND_SAID_TOO_LONG`，什么也没发。
    """
    ledger, link = plug()
    # 一个表情符号是账本的两个字符：8193 个就是 16386 个。
    said = "\U0001f600" * (SOURCE_TEXT_MOST // 2 + 1)

    added = ledger.propose_add((facts(),), said)

    assert [check.code for check in added.checks] == ["HAND_SAID_TOO_LONG"]
    assert link.asked == []


def test_a_model_name_longer_than_the_ledger_takes_sends_nothing() -> None:
    """模型名比账本收的上限多一个字（上限 128，写了 129 个 m）：
    提议新增、提议更改都得 `HAND_MODEL_NAME_TOO_LONG`，什么也没发。
    """
    link = SampleLink()
    ledger = LinkLedger(link, model_name="m" * (MODEL_NAME_MOST + 1), today=lambda: TODAY)

    added = ledger.propose_add((facts(),), SAID)
    changed = ledger.propose_update("trade-1", facts(), SAID)

    assert [check.code for check in added.checks] == ["HAND_MODEL_NAME_TOO_LONG"]
    assert [check.code for check in changed.checks] == ["HAND_MODEL_NAME_TOO_LONG"]
    assert link.asked == []


# --- 记账 ---

BUDAPEST = ZoneInfo("Europe/Budapest")


def facts(**changed: object) -> TradeFacts:
    """这个函数造一笔编的买卖：2026-11-24 10:15 在布达佩斯买 0.01 个 BTC。
    成交价 60000，成交金额 600 USDT，手续费 0；`changed` 里给的会换掉原来的值。
    """
    fields: dict[str, object] = {
        "occurred": datetime(2026, 11, 24, 10, 15, tzinfo=BUDAPEST),
        "side": Side.BUY,
        "asset": "BTC",
        "quantity": Decimal("0.01"),
        "price": Decimal("60000"),
        "total": Decimal("600"),
        "quote": "USDT",
        "fee": Decimal("0"),
        "fee_asset": "BTC",
        "platform": "",
        "note": "",
        "raw_text": SAID,
        "zone": "Europe/Budapest",
        "date_only": False,
        "cost_rate": None,
    }
    fields.update(changed)
    return TradeFacts(**fields)  # type: ignore[arg-type]


def test_two_trades_sent_at_once_come_back_one_check_each_in_their_order() -> None:
    """一次发两笔：卖 50 个 BTC（比手里多），和买 0.01 个 BTC（平台 Binance）。
    第一笔被拒，错误码 `INSUFFICIENT_HOLDINGS`；第二笔通过，拿到账本给的提议编号。
    发出去的第二笔，各字段都对；手续费是 0，币种用成交用的钱；带着原话和模型名。
    """
    sell = facts(side=Side.SELL, quantity=Decimal("50"), total=Decimal("3000000"))
    ledger, link = plug(ASSETS, ("propose_trade_add", sample("propose-add-one-refused")))

    result = ledger.propose_add((sell, facts(platform="Binance")), SAID)

    first, second = result.checks
    assert (first.outcome, first.code, first.message) == (
        CheckOutcome.FAILED,
        "INSUFFICIENT_HOLDINGS",
        "卖出数量超过该时间点的可用持仓",
    )
    assert (second.outcome, second.proposal_id) == (
        CheckOutcome.PASSED,
        "b43937bc-74c9-4b94-be1f-9a7c4ab2f1ed",
    )
    _, sent = link.asked[1]
    assert sent["sourceText"] == SAID and sent["modelName"] == MODEL
    assert sent["trades"][1] == {
        "type": "buy",
        "assetId": "asset-btc",
        "quantity": "0.01",
        "price": "60000",
        "totalValue": "600",
        "quoteAssetId": "asset-usdt",
        "fee": "0",
        # 手续费是 0 时，用成交用的那种钱。
        "feeAssetId": "asset-usdt",
        "costRate": None,
        "platform": "Binance",
        "note": None,
        "occurredDate": "2026-11-24",
        "occurredTime": "10:15",
        "occurredTimeZone": "Europe/Budapest",
    }


def test_a_time_with_seconds_and_a_trade_in_another_money_are_not_sent_and_the_rest_are() -> None:
    """一次提议三笔：时间带秒的，用美元付的（要汇率而本程序没带），和一笔正常的。
    前两笔得本程序自己的失败检查（`HAND_TIME_HAS_SECONDS`、`HAND_NEEDS_COST_RATE`）。
    第三笔通过，拿到账本给的编号；实际发出去的只有这一笔。
    """
    seconds = facts(occurred=datetime(2026, 11, 24, 10, 15, 30, tzinfo=BUDAPEST))
    dollars = facts(quote="USD", fee=Decimal("1"), fee_asset="USD")
    ledger, link = plug(ASSETS, ("propose_trade_add", sample("propose-add-time-with-zone")))

    result = ledger.propose_add((seconds, dollars, facts()), SAID)

    assert [check.code for check in result.checks] == [
        "HAND_TIME_HAS_SECONDS",
        "HAND_NEEDS_COST_RATE",
        None,
    ]
    assert result.checks[2].proposal_id == "968a2b6e-1bb9-4f30-bc2a-2b72e0ddd80c"
    _, sent = link.asked[1]
    assert len(sent["trades"]) == 1


def test_nothing_is_sent_when_every_trade_is_one_this_program_does_not_send() -> None:
    """只提议一笔而且没有时区：得 `HAND_NO_TIME_ZONE`。
    只调了 `list_assets`，提议本身一个字也没发。
    """
    ledger, link = plug(ASSETS)

    result = ledger.propose_add((facts(zone=None),), SAID)

    assert result.checks[0].code == "HAND_NO_TIME_ZONE"
    assert link.names() == ["list_assets"]


def listed_then(
    *script: tuple[str, ToolAnswer | Exception],
) -> tuple[LinkLedger, SampleLink, dict[str, LedgerTrade]]:
    """这个函数造好插头，先把所有买卖列一遍，因为更改总是接在列出之后。
    返回插头、假连接，和「买卖编号对买卖」的字典。
    """
    ledger, link = plug(("list_trades", sample("list-trades-no-filter")), *script)
    listed = ledger.list_trades(TradeFilter()).trades
    return ledger, link, {trade.id: trade for trade in listed}


def test_a_fee_changed_alone_sends_the_whole_trade_its_time_left_out_the_rest_as_listed() -> None:
    """把 ETH 那笔的手续费改成 1.5：发出去的是整笔买卖，不带时间，其余照列出的样子。
    数量 2、成交价 3000、成交金额 6000，平台和备注为空，带上用户的话和模型名。
    拿到账本给的提议编号。
    """
    ledger, link, listed = listed_then(
        ASSETS, ("propose_trade_update", sample("propose-update-fee-only"))
    )
    eth = "dc36a1d6-6022-4020-acd5-20f08e3786d0"
    changed = dataclasses.replace(listed[eth].facts, fee=Decimal("1.5"))

    result = ledger.propose_update(eth, changed, "把11月12号那笔ETH手续费改成1.5")

    (check,) = result.checks
    assert check.proposal_id == "d3289b8e-ac48-4866-aabb-3bb03612bfe2"
    assert link.asked[-1] == (
        "propose_trade_update",
        {
            "tradeId": eth,
            "trade": {
                "type": "buy",
                "assetId": "asset-eth",
                "quantity": "2",
                "price": "3000",
                "totalValue": "6000",
                "quoteAssetId": "asset-usdt",
                "fee": "1.5",
                "feeAssetId": "asset-usdt",
                "costRate": None,
                "platform": None,
                "note": None,
            },
            "sourceText": "把11月12号那笔ETH手续费改成1.5",
            "modelName": MODEL,
        },
    )


@pytest.mark.parametrize(
    ("line", "change", "fee_asset_id"),
    [
        ("14, the fee changed to 2", {"fee": Decimal(2)}, "asset-ada"),
        ("15, the fee changed to 0", {"fee": Decimal(0)}, "asset-usdt"),
        ("16, the fee's money changed to USDT", {"fee_asset": "USDT"}, "asset-usdt"),
    ],
)
def test_a_change_keeps_the_fee_s_stored_money_unless_the_fee_is_0_or_its_money_changed(
    line: str, change: dict[str, Any], fee_asset_id: str
) -> None:
    """账本里那笔 ETH 的手续费存的是 ADA，不是 USDT。三种改法各看发出去的手续费币种：
    手续费改成 2：仍是 ADA；改成 0：改用成交的钱 USDT；手续费币种改成 USDT：USDT。
    """
    # 21B 第 6 部分第 14 到 16 行：ETH 那笔的手续费存的是 ADA，不是 USDT。
    eth = "dc36a1d6-6022-4020-acd5-20f08e3786d0"
    listing = copy.deepcopy(dict(sample("list-trades-no-filter").content))
    (stored,) = [one for one in listing["trades"] if one["tradeId"] == eth]
    stored.update(feeAssetCode="ADA", feeAssetId="asset-ada")
    ledger, link = plug(
        ("list_trades", ToolAnswer(kind=AnswerKind.RESULT, content=listing)),
        ASSETS,
        ("propose_trade_update", sample("propose-update-fee-only")),
    )
    listed = {trade.id: trade for trade in ledger.list_trades(TradeFilter()).trades}
    assert listed[eth].facts.fee_asset == "ADA"

    ledger.propose_update(eth, dataclasses.replace(listed[eth].facts, **change), "改手续费")

    assert link.asked[-1][1]["trade"]["feeAssetId"] == fee_asset_id, line


def test_a_change_keeps_the_listed_platform_and_note_and_a_new_time_sends_all_three() -> None:
    """把 Binance 那笔的时间改成 2026-11-10 11:45：发出去的平台和备注沿用列出的。
    也就是 Binance 和 "invented: first BTC buy"；日期、时刻、时区三项一起发。
    """
    ledger, link, listed = listed_then(
        ASSETS, ("propose_trade_update", sample("propose-update-fee-only"))
    )
    (bought,) = [trade for trade in listed.values() if trade.facts.platform == "Binance"]
    moved = dataclasses.replace(
        bought.facts, occurred=datetime(2026, 11, 10, 11, 45, tzinfo=BUDAPEST)
    )

    ledger.propose_update(bought.id, moved, "时间改成11:45")

    trade = link.asked[-1][1]["trade"]
    assert (trade["platform"], trade["note"]) == ("Binance", "invented: first BTC buy")
    assert (trade["occurredDate"], trade["occurredTime"], trade["occurredTimeZone"]) == (
        "2026-11-10",
        "11:45",
        "Europe/Budapest",
    )


def test_a_change_or_deletion_of_a_trade_gone_is_a_failed_check_saying_so() -> None:
    """删一笔账本里已经没有的买卖：账本答找不到，得失败检查，错误码是 `TARGET_NOT_FOUND`。
    信息是账本的话。（这条只试了删除。）
    """
    ledger, _ = plug(("propose_trade_delete", sample("propose-update-not-found")))

    (check,) = ledger.propose_delete("trade-does-not-exist", "删掉那笔").checks

    assert check.code == TARGET_NOT_FOUND
    assert check.message == "账本里找不到要改或要删的那一笔"


def test_a_trade_not_listed_in_this_session_is_not_changed() -> None:
    """这一场没列过的买卖（`t-unknown`）不许改：得失败检查 `HAND_TRADE_NOT_LISTED`。
    什么也没发给账本。
    """
    ledger, link = plug()

    (check,) = ledger.propose_update("t-unknown", facts(), "改一下").checks

    assert check.code == "HAND_TRADE_NOT_LISTED"
    assert link.asked == []


# --- 提议到了哪一步 ---


@pytest.mark.parametrize(
    ("name", "status"),
    [
        ("status-pending", ProposalStatus.PENDING),
        ("status-saved", ProposalStatus.SAVED),
        ("status-rejected", ProposalStatus.REJECTED),
        ("status-void", ProposalStatus.VOID),
    ],
)
def test_each_status_comes_back_with_what_the_ledger_said(
    name: str, status: ProposalStatus
) -> None:
    """账本说提议是等着、已存、已拒绝、作废中的哪一种，就读回哪一种。
    调用的是 `get_proposal_status`，带着问的编号。
    已存的带账本给的买卖编号；作废的带原因 `ASSISTANT_DISCONNECTED` 和账本的话。
    """
    ledger, link = plug(("get_proposal_status", sample(name)))

    state = ledger.proposal_status("p-asked")

    assert state.status is status
    assert link.asked == [("get_proposal_status", {"proposalId": "p-asked"})]
    if status is ProposalStatus.SAVED:
        assert state.trade_id == "f5b5b78b-9691-40b8-b12d-6d274a9e0ecf"
    if status is ProposalStatus.VOID:
        assert state.reason == "ASSISTANT_DISCONNECTED"
        assert state.message == "和助手的连接断开了，这一轮的提议都作废了"


def test_a_proposal_forgotten_after_a_reload_is_unknown_never_unsaved() -> None:
    """账本页面重新加载后不记得这条提议：报 `RESULT_UNKNOWN`（结果不明），信息是账本的话。
    不能当成「没存」。
    """
    ledger, _ = plug(("get_proposal_status", sample("status-not-found-after-reload")))

    with pytest.raises(LedgerError) as caught:
        ledger.proposal_status("p-1")

    assert caught.value.kind is LedgerErrorKind.RESULT_UNKNOWN
    assert caught.value.message == "没有这个编号的提议"


# --- 失败 ---


@pytest.mark.parametrize("name", ["page-not-connected", "page-disconnected-call"])
def test_a_page_not_connected_is_unreachable_with_the_ledgers_words(name: str) -> None:
    """两个样本（页面没连上、调用时页面断开）：查持仓都报 `UNREACHABLE`。
    错误信息是账本自己的话。
    """
    ledger, _ = plug(("get_positions", sample(name)))

    with pytest.raises(LedgerError) as caught:
        ledger.positions()

    assert caught.value.kind is LedgerErrorKind.UNREACHABLE
    assert caught.value.message == sample(name).content["message"]


def test_a_proposal_the_page_did_not_answer_in_time_is_timed_out_and_asked_once() -> None:
    """账本说页面没来得及答（`LEDGER_PAGE_TIMEOUT`，写法照说明文档）：
    提议新增报 `TIMED_OUT`，`propose_trade_add` 只调了一次，不重发。
    """
    late = written_from_the_readme("LEDGER_PAGE_TIMEOUT", "The ledger page did not answer in time.")
    ledger, link = plug(ASSETS, ("propose_trade_add", late))

    with pytest.raises(LedgerError) as caught:
        ledger.propose_add((facts(),), SAID)

    assert caught.value.kind is LedgerErrorKind.TIMED_OUT
    assert link.names().count("propose_trade_add") == 1


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (LinkFailure.TIMED_OUT, LedgerErrorKind.TIMED_OUT),
        (LinkFailure.LINK_GONE, LedgerErrorKind.UNREACHABLE),
        (LinkFailure.PORT_IN_USE, LedgerErrorKind.UNREACHABLE),
        (LinkFailure.HANDSHAKE_REFUSED, LedgerErrorKind.UNREACHABLE),
        (LinkFailure.NOT_STARTED, LedgerErrorKind.UNREACHABLE),
        (LinkFailure.REPLY_NOT_JSON, LedgerErrorKind.OTHER),
    ],
)
def test_a_link_that_fails_is_sorted_into_a_ledger_failure(
    failure: LinkFailure, kind: LedgerErrorKind
) -> None:
    """连接的失败分成账本的失败：超时算 `TIMED_OUT`；连接没了、端口被占、握手被拒、
    没启动都算 `UNREACHABLE`；答复不是 JSON 算 `OTHER`。
    """
    ledger, _ = plug(("list_assets", LedgerLinkError(failure)))

    with pytest.raises(LedgerError) as caught:
        ledger.list_assets()

    assert caught.value.kind is kind


# 账本 assistant-link/README.md 末尾错误表里的每个代码，是 dev@a6ba639 那一版，
# 再加上 dev 1b016ec 为汇率新加的那一个。
# 账本那一层的检查，会拿这份清单去对说明文档本身。
README_CODES = [
    "INVALID_ARGUMENTS",
    "UNKNOWN_TOOL",
    "LEDGER_NOT_READY",
    "TOO_MANY_TRADES",
    "INVALID_DATE",
    "START_DATE_AFTER_END_DATE",
    "ASSET_NOT_FOUND",
    "ASSET_IS_CURRENCY",
    "ASSET_IS_NOT_CURRENCY",
    "INVALID_PAGE_TOKEN",
    "LEDGER_CHANGED_START_FROM_FIRST_PAGE",
    "LEDGER_RECORDS_CONTRADICT",
    "UNEXPECTED_PROGRAM_ERROR",
    "PROPOSAL_PROPOSER_INVALID",
    "PROPOSAL_LIST_FULL",
    "PROPOSAL_ID_UNAVAILABLE",
    "PROPOSAL_TARGET_NOT_FOUND",
    "PROPOSAL_TARGET_ALREADY_PENDING",
    "PROPOSAL_TARGET_CHANGED",
    "PROPOSAL_NO_CHANGE",
    "PROPOSAL_NOT_FOUND",
    "PROPOSAL_NOT_PENDING",
    "PROPOSAL_TIME_INVALID",
    "PROPOSAL_TIME_ZONE_MISSING",
    "PROPOSAL_TIME_ZONE_WITHOUT_TIME",
    "PROPOSAL_TIME_ZONE_UNKNOWN",
    "PROPOSAL_TIME_NONEXISTENT",
    "PROPOSAL_TIME_AMBIGUOUS",
    "INVALID_DECIMAL",
    "VALUE_MUST_BE_POSITIVE",
    "FEE_MUST_BE_NON_NEGATIVE",
    "ASSET_FEE_MUST_BE_LESS_THAN_QUANTITY",
    "TOTAL_VALUE_MISMATCH",
    "INSUFFICIENT_HOLDINGS",
    "CURRENCY_MISMATCH",
    "FEE_CURRENCY_MISMATCH",
    "FUTURE_FACT",
    "TRADE_UPDATE_BREAKS_LEDGER_TIMELINE",
    "TRADE_REMOVAL_BREAKS_LEDGER_TIMELINE",
    "TRADE_ID_GENERATION_EXHAUSTED",
    "TRADE_DEPENDENCY_FAILURE",
    "LEDGER_PAGE_NOT_CONNECTED",
    "LEDGER_PAGE_TIMEOUT",
    "LEDGER_PAGE_DISCONNECTED",
    "LEDGER_PAGE_REPLY_INVALID",
]


def test_every_code_of_the_ledger_is_on_one_of_the_two_tables() -> None:
    """清单共 45 个代码，每个都在两张表之一里；两张表里也没有清单以外的代码。
    `LEDGER_PAGE_TIMEOUT` 归「超时」，`PROPOSAL_NOT_FOUND` 归「结果不明」。
    """
    assert len(README_CODES) == 45
    missing = [code for code in README_CODES if code not in CALL_FAILURES | TRADE_REFUSALS]
    assert missing == []
    assert CALL_FAILURES["LEDGER_PAGE_TIMEOUT"] is LedgerErrorKind.TIMED_OUT
    assert CALL_FAILURES["PROPOSAL_NOT_FOUND"] is LedgerErrorKind.RESULT_UNKNOWN
    unused = [code for code in CALL_FAILURES | TRADE_REFUSALS if code not in README_CODES]
    assert unused == []


# --- 经过连接客户端，由假连接放样本 ---


def test_the_plug_over_the_real_client_reads_the_samples_and_fails_as_they_say(
    ledger_folder: Path, node: str, tmp_path: Path
) -> None:
    """用真的连接客户端，由假连接放三条样本：列资产、列 BTC 的买卖、页面断开的错。
    读出 BTC 的买入、卖出两笔。
    再查持仓报 `UNREACHABLE`，错误码是账本答的 `LEDGER_PAGE_NOT_CONNECTED`。
    """
    played = tmp_path / "played.json"
    answers = [
        json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))["answer"]
        for name in ("list-assets", "list-trades-asset", "page-disconnected-call")
    ]
    played.write_text(json.dumps(answers), encoding="utf-8")
    the_setup = setup(ledger_folder, node, "samples", FAKE_LINK_SAMPLES=str(played))

    with LedgerLink(the_setup) as link:
        ledger = LinkLedger(link, model_name=MODEL, today=lambda: TODAY)
        listed = ledger.list_trades(TradeFilter(asset="BTC"))
        with pytest.raises(LedgerError) as caught:
            ledger.positions()

    assert [trade.facts.side for trade in listed.trades] == [Side.BUY, Side.SELL]
    assert caught.value.kind is LedgerErrorKind.UNREACHABLE
    assert caught.value.code == "LEDGER_PAGE_NOT_CONNECTED"  # 页面离开后，账本答的那句话


def test_a_code_the_readme_adds_is_found_on_no_table() -> None:
    """说明文档的错误表里多出一个 `INVENTED_NEW_CODE`：`codes_on_no_table` 只报它。
    没有「Error codes」标题的文字，报一句「说明文档没有这个标题」。
    """
    readme = (
        "# Assistant link\n\n## Error codes\n\n| Code | Category |\n| --- | --- |\n"
        "| `LEDGER_PAGE_TIMEOUT` | temporarily-unavailable |\n"
        "| `INVENTED_NEW_CODE` | check-failed |\n"
    )

    assert codes_on_no_table(readme) == ["INVENTED_NEW_CODE"]
    assert codes_on_no_table("# no table") == ["(the README has no heading 'Error codes')"]
