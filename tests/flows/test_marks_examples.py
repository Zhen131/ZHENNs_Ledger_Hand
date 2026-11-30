"""这个文件测助手给送出的每笔买卖打的标记对不对。
多数测试对应示例表里的一行；末尾一组反过来查：没有可疑标记就不说远。
标记有三种：算出来的、程序假定的、可疑的。
用演示账本，「现在」固定是 2026-11-24 23:55（布达佩斯时间）。
成交价和市场价差 5 倍或更多算远，个别行另设。
市场价是 BTC 64880 USDT、ETH 2701 USDT、MSFT 441.62 USD、SOL 150 USDT、
INTC 24 USD、KO 70 USD、AAPL 230 USD、NVDA 130 USD；ADA、PEP、DOT 没有。
假模型照每条测试里写好的表抄。句子和数字都是编的。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ledger_hand.core.ledger_records import TradeFacts
from ledger_hand.core.marks import FAR_REASON_START, Field, FieldMark, MarkKind, TradeMarks
from ledger_hand.core.price_check import PriceVerdict
from ledger_hand.flows import conversation
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import MarkedTrade, RecordEnding
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_MARKET_PRICES, DEMO_TRADES, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.flows.test_conversation_asset_pick import pick

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
FAR = "far from the market price"
NOT_COMPARED = "not compared with the market price"
GUESS = "This is a guess"


def send(
    words: str,
    cells: dict[str, str],
    *,
    ledger: FakeLedger | None = None,
    gap: Decimal = Decimal(5),
    picks: tuple[str, ...] = (),
) -> tuple[Said, FakeLedger]:
    """这个函数对账本说一句话，假模型照 `cells` 抄成一笔，返回这次的结果和账本。
    账本默认是演示账本；`gap` 是成交价和市场价相差几倍算远，默认 5。
    """
    ledger = ledger if ledger is not None else demo_ledger()
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", cells["coin"]))],
        extraction=[table(row(**cells))],
        picks=picks,
    )
    said = say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
        price_gap=gap,
    )
    return said, ledger


def sent_one(said: Said) -> tuple[TradeFacts, MarkedTrade]:
    """这个函数确认这次送出了 1 笔，返回那笔买卖和它的标记。"""
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT, said.reply
    (trade,) = recorded.trades
    (marked,) = recorded.marked
    return trade, marked


def kinds(marks: TradeMarks) -> dict[Field, MarkKind]:
    """这个函数列出一笔买卖上每个有标记的格子，和它的标记种类。"""
    return {mark.field: mark.kind for mark in marks.marks}


def mark_on(marks: TradeMarks, field: Field) -> FieldMark:
    """这个函数取某个格子上的标记；那个格子没有标记就报错。"""
    found = marks.on(field)
    assert found is not None, marks
    return found


def btc_buy(price: str) -> dict[str, str]:
    """这个函数造出模型读到的表：今天上午 10 点买 0.01 个 BTC，成交价是 `price`，手续费 0。"""
    return {
        "side": "buy",
        "coin": "BTC",
        "quantity": "0.01个BTC",
        "price": price,
        "fee": "0",
        "time": "今天上午10点",
    }


def btc_words(price: str) -> str:
    """这个函数造出用户说的那句：买 0.01 个 BTC，成交价是 `price`。"""
    return f"今天上午10点买了0.01个BTC，价格{price}，手续费0"


def btc_said(price: str, **options: object) -> tuple[Said, FakeLedger]:
    """这个函数说一句成交价是 `price` 的 BTC 买入，返回这次的结果和账本。"""
    return send(btc_words(price), btc_buy(price), **options)  # type: ignore[arg-type]


ROW_1_WORDS = "今天上午11点在币安0.01个BTC 花了950U，手续费0"
ROW_1_CELLS = {
    "side": "buy",
    "coin": "BTC",
    "quantity": "0.01个BTC",
    "price": "950U",
    "fee": "0",
    "time": "今天上午11点",
    "platform": "币安",
}


# --- 第 1 行 ---------------------------------------------------------


def test_row_01_950u_as_the_price_is_suspicious_and_the_total_worked_out() -> None:
    """用户说在币安买 0.01 个 BTC「花了 950U」，模型把 950U 当成交价。
    成交金额应该算成 9.50 USDT；成交价标可疑，理由写着市场价 64880 USDT。
    回话说它离市场价远，约低 68 倍。
    """
    said, _ = send(ROW_1_WORDS, ROW_1_CELLS)

    trade, marked = sent_one(said)
    assert (trade.quantity, trade.price, trade.total, trade.quote) == (
        Decimal("0.01"),
        Decimal("950"),
        Decimal("9.50"),
        "USDT",
    )
    assert kinds(marked.marks) == {
        Field.PRICE: MarkKind.SUSPICIOUS,
        Field.TOTAL_VALUE: MarkKind.COMPUTED,
    }
    reason = mark_on(marked.marks, Field.PRICE).reason or ""
    assert reason.startswith(FAR_REASON_START)
    assert "64880" in reason and "USDT" in reason
    assert marked.price.verdict is PriceVerdict.FAR
    assert FAR in said.reply
    assert "about 68 times lower" in said.reply


# --- 第 2 到 5 行：正好 5 倍的界线，高低两头都测 ---------------------------------


def test_row_02_exactly_a_fifth_of_the_market_price_is_far() -> None:
    """BTC 成交价 12976 USDT，正好是市场价 64880 的五分之一，应该算远。
    成交价标可疑，回话里有「离市场价远」的话。
    """
    said, _ = btc_said("12976 USDT")

    _, marked = sent_one(said)
    assert mark_on(marked.marks, Field.PRICE).kind is MarkKind.SUSPICIOUS
    assert FAR in said.reply


def test_row_03_just_above_a_fifth_is_not_marked() -> None:
    """BTC 成交价 12977 USDT，刚过市场价的五分之一，不算远。
    只有成交金额是算出来的标记，成交价没有标记，回话里没有「离市场价远」的话。
    """
    said, _ = btc_said("12977 USDT")

    _, marked = sent_one(said)
    assert kinds(marked.marks) == {Field.TOTAL_VALUE: MarkKind.COMPUTED}
    assert marked.price.verdict is PriceVerdict.WITHIN
    assert FAR not in said.reply


def test_row_04_exactly_five_times_the_market_price_is_far_and_higher() -> None:
    """BTC 成交价 324400 USDT，正好是市场价的 5 倍，应该算远。
    成交价标可疑，回话里说它是高出若干倍。
    """
    said, _ = btc_said("324400 USDT")

    _, marked = sent_one(said)
    assert mark_on(marked.marks, Field.PRICE).kind is MarkKind.SUSPICIOUS
    assert FAR in said.reply
    assert "times higher" in said.reply


def test_row_05_just_below_five_times_is_not_marked() -> None:
    """BTC 成交价 324399 USDT，刚不到市场价的 5 倍，成交价不标记，回话里也不提远。"""
    said, _ = btc_said("324399 USDT")

    _, marked = sent_one(said)
    assert marked.marks.on(Field.PRICE) is None
    assert FAR not in said.reply


# --- 第 6、7 行：没有可比的市场价 ------------------------------------------------


def test_row_06_an_asset_with_no_market_price_is_not_spoken_of() -> None:
    """买 100 个 ADA、成交价 5 USDT，而 ADA 没有市场价时，成交价不标记。
    核对结论是「没有市场价」，回话里不提市场价。
    """
    cells = {
        "side": "buy",
        "coin": "ADA",
        "quantity": "100个ADA",
        "price": "5 USDT",
        "fee": "0",
        "time": "今天上午10点",
    }
    said, _ = send("今天上午10点买了100个ADA，价格5 USDT，手续费0", cells)

    _, marked = sent_one(said)
    assert marked.marks.on(Field.PRICE) is None
    assert marked.price.verdict is PriceVerdict.NO_MARKET_PRICE
    assert "market price" not in said.reply


ETH_2600 = "今天上午10点买了0.1个ETH，成交价2600 USDT，手续费0"
ETH_2600_CELLS = {
    "side": "buy",
    "coin": "ETH",
    "quantity": "0.1个ETH",
    "price": "2600 USDT",
    "fee": "0",
    "time": "今天上午10点",
}


def test_row_07_a_market_price_in_another_money_is_not_compared_and_said_so() -> None:
    """买 0.1 个 ETH、成交价 2600 USDT，而账本里 ETH 的市场价只有美元的 2700。
    两个币种不同，不能比：成交价不标记，核对结论是「币种不同」。
    回话里有一行说没拿来比，那一行同时提到 USDT 和 USD。
    """
    ledger = FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices={("ETH", "USD"): Decimal("2700")}
    )
    said, _ = send(ETH_2600, ETH_2600_CELLS, ledger=ledger)

    trade, marked = sent_one(said)
    assert trade.quote == "USDT"
    assert marked.marks.on(Field.PRICE) is None
    assert marked.price.verdict is PriceVerdict.OTHER_MONEY
    (line,) = [line for line in said.reply.splitlines() if NOT_COMPARED in line]
    assert "USDT" in line and "USD," in line


def test_row_07b_dollars_against_a_market_price_in_usdt_are_not_compared() -> None:
    """买 0.1 个 ETH、成交价写「2600美元」，而演示账本里 ETH 的市场价是 USDT 的。
    这笔若被送出，核对结论应该是「币种不同」，成交价不标记，回话说没拿来比。
    若没有被送出，回话里不应该提市场价。
    """
    cells = ETH_2600_CELLS | {"price": "2600美元"}
    said, _ = send("今天上午10点买了0.1个ETH，价格2600美元，手续费0", cells)

    recorded = said.recorded
    assert recorded is not None
    if recorded.ending is RecordEnding.SENT:
        _, marked = sent_one(said)
        assert marked.price.verdict is PriceVerdict.OTHER_MONEY
        assert marked.marks.on(Field.PRICE) is None
        assert NOT_COMPARED in said.reply
    else:
        assert "market price" not in said.reply


def test_row_07c_a_market_price_of_zero_is_no_market_price() -> None:
    """账本里 BTC 的市场价是 0 时，成交价 950 USDT 不标记。
    核对结论是「没有市场价」，回话里不提市场价。
    """
    ledger = FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices={("BTC", "USDT"): Decimal("0")}
    )
    said, _ = btc_said("950 USDT", ledger=ledger)

    _, marked = sent_one(said)
    assert marked.marks.on(Field.PRICE) is None
    assert marked.price.verdict is PriceVerdict.NO_MARKET_PRICE
    assert "market price" not in said.reply


# --- 第 8 到 10 行：程序假定的 ---------------------------------------------------


def eth_for_30(price: str) -> tuple[Said, FakeLedger]:
    """这个函数说一句「花了 30 美金买 ETH，均价 `price`」，返回这次的结果和账本。"""
    cells = {
        "side": "buy",
        "coin": "ETH",
        "total": "30美金",
        "price": price,
        "fee": "0",
        "time": "今天上午10点",
    }
    return send(f"今天上午10点花了30美金买了ETH，均价{price}，手续费0", cells)


def test_row_08_the_money_guessed_is_assumed_and_the_quantity_worked_out() -> None:
    """花 30 美金买 ETH、均价 2400 时，数量应该算成 0.0125，币种按 USDT 算。
    数量标算出来的，币种标程序假定的；假定的理由里有 USDT 和 2026-11-19。
    回话里有「This is a guess」那句，没有「离市场价远」。
    """
    said, _ = eth_for_30("2400")

    trade, marked = sent_one(said)
    assert (trade.quantity, trade.quote) == (Decimal("0.0125"), "USDT")
    # 手续费 0 按成交用的那种钱算，所以只有这一种钱是程序假定的。
    assert kinds(marked.marks) == {
        Field.QUANTITY: MarkKind.COMPUTED,
        Field.QUOTE_ASSET_ID: MarkKind.INFERRED,
    }
    reason = mark_on(marked.marks, Field.QUOTE_ASSET_ID).reason or ""
    assert "USDT" in reason and "2026-11-19" in reason
    assert GUESS in said.reply
    assert FAR not in said.reply


def test_row_09_all_three_kinds_on_one_trade() -> None:
    """花 30 美金买 ETH、均价 240 时，数量应该算成 0.125，一笔买卖上三种标记都有。
    币种是程序假定的，数量是算出来的，成交价可疑（约比 ETH 市场价低 11 倍）。
    回话里有「约低 11 倍」和「This is a guess」。
    """
    said, _ = eth_for_30("240")

    trade, marked = sent_one(said)
    assert trade.quantity == Decimal("0.125")
    found = kinds(marked.marks)
    assert found[Field.QUOTE_ASSET_ID] is MarkKind.INFERRED
    assert found[Field.QUANTITY] is MarkKind.COMPUTED
    assert found[Field.PRICE] is MarkKind.SUSPICIOUS
    assert "about 11 times lower" in said.reply
    assert GUESS in said.reply


def test_row_10_an_asset_the_model_matched_is_assumed(monkeypatch: pytest.MonkeyPatch) -> None:
    """用户说买 1.5 股「微软的股票」、一股 412.5 美元，模型把它选成 MSFT。
    资产标程序假定的，成交金额算成 618.750 并标算出来的，成交价不标记。
    假定的理由里有「微软」「MSFT」「Microsoft」，回话也说了这个对应。
    """
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    # 这里关掉程序自带的名字对照表，让模型来选。
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)
    cells = {
        "side": "buy",
        "coin": "微软的股票",
        "quantity": "1.5股",
        "price": "412.5美元",
        "fee": "0",
        "time": "今天15:30",
    }
    said, _ = send(
        "今天15:30买了1.5股微软的股票，一股412.5美元，手续费0",
        cells,
        picks=(pick("微软", "MSFT"),),
    )

    trade, marked = sent_one(said)
    assert (trade.asset, trade.total) == ("MSFT", Decimal("618.750"))
    found = kinds(marked.marks)
    assert found[Field.ASSET_ID] is MarkKind.INFERRED
    assert found[Field.TOTAL_VALUE] is MarkKind.COMPUTED
    assert Field.PRICE not in found
    reason = mark_on(marked.marks, Field.ASSET_ID).reason or ""
    assert "微软" in reason and "MSFT" in reason and "Microsoft" in reason
    assert 'Took "微软" as MSFT' in said.reply


# --- 第 11 到 17 行 ---------------------------------------------------------------------------


def test_row_11_a_share_at_exactly_five_times_is_far() -> None:
    """买 2 股 KO、每股 350 美元，正好是 KO 市场价 70 的 5 倍，应该算远。
    成交价标可疑，回话里有「离市场价远」的话。
    """
    cells = {
        "side": "buy",
        "coin": "KO",
        "quantity": "2股KO",
        "price": "350美元",
        "fee": "1美元",
        "time": "今天16:00",
    }
    said, _ = send("今天16:00买了2股KO，每股350美元，手续费1美元", cells)

    _, marked = sent_one(said)
    assert mark_on(marked.marks, Field.PRICE).kind is MarkKind.SUSPICIOUS
    assert FAR in said.reply


def test_row_12_a_ledger_that_cannot_be_asked_for_prices_still_gets_the_trade() -> None:
    """账本查市场价时超时没答，第 1 行那句话（成交价 950）仍应送出这笔买卖。
    成交价不标记，核对结论是「没问到」，回话里有一行说没拿来比，并带着账本的错误话。
    账本被调用的顺序是列资产、查市场价、送提议。
    """
    failure = LedgerError(LedgerErrorKind.TIMED_OUT, "timed_out", "The ledger did not answer.")
    ledger = FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices=DEMO_MARKET_PRICES, market_failure=failure
    )
    said, ledger = send(ROW_1_WORDS, ROW_1_CELLS, ledger=ledger)

    trade, marked = sent_one(said)
    assert trade.price == Decimal("950")
    assert marked.marks.on(Field.PRICE) is None
    assert marked.price.verdict is PriceVerdict.NOT_ASKED
    (line,) = [line for line in said.reply.splitlines() if NOT_COMPARED in line]
    assert "The ledger did not answer." in line
    assert ledger.calls == ["list_assets", "market_prices", "propose_add"]


def test_row_13_at_three_times_the_same_price_is_far() -> None:
    """BTC 成交价 20000 USDT，远的界线设成 3 倍时，应该算远。
    成交价标可疑，回话里有「离市场价远」的话。
    """
    said, _ = btc_said("20000 USDT", gap=Decimal(3))

    _, marked = sent_one(said)
    assert mark_on(marked.marks, Field.PRICE).kind is MarkKind.SUSPICIOUS
    assert FAR in said.reply


def test_row_13_at_five_times_it_is_not() -> None:
    """同样的成交价 20000 USDT，界线设成 5 倍时，不算远：不标记，回话里不提远。"""
    said, _ = btc_said("20000 USDT", gap=Decimal(5))

    _, marked = sent_one(said)
    assert marked.marks.on(Field.PRICE) is None
    assert FAR not in said.reply


def test_row_14_a_sell_has_its_total_worked_out_and_nothing_else() -> None:
    """卖 0.1 个 BTC、成交价 60000 USDT 时，成交金额应该算成 6000.0。
    这笔只有成交金额一个算出来的标记，回话里不提远。
    """
    cells = {
        "side": "sell",
        "coin": "BTC",
        "quantity": "0.1个BTC",
        "price": "60000 USDT",
        "fee": "0",
        "time": "今天上午9点",
    }
    said, _ = send("今天上午9点卖了0.1个BTC，价格60000 USDT，手续费0", cells)

    trade, marked = sent_one(said)
    assert trade.total == Decimal("6000.0")
    assert kinds(marked.marks) == {Field.TOTAL_VALUE: MarkKind.COMPUTED}
    assert FAR not in said.reply


def test_row_15_both_moneys_guessed_are_assumed() -> None:
    """买 3 股 MSFT、每股 400 刀、手续费 1 刀时，成交价和手续费的币种都按 USD 算。
    成交金额算成 1200 并标算出来的，两个币种都标程序假定的；回话说手续费按 USD 算。
    """
    cells = {
        "side": "buy",
        "coin": "MSFT",
        "quantity": "3股MSFT",
        "price": "400刀",
        "fee": "1刀",
        "time": "今天15:30",
    }
    said, _ = send("今天15:30买了3股MSFT，每股400刀，手续费1刀", cells)

    trade, marked = sent_one(said)
    assert (trade.quote, trade.fee_asset, trade.total) == ("USD", "USD", Decimal("1200"))
    assert kinds(marked.marks) == {
        Field.TOTAL_VALUE: MarkKind.COMPUTED,
        Field.QUOTE_ASSET_ID: MarkKind.INFERRED,
        Field.FEE_ASSET_ID: MarkKind.INFERRED,
    }
    assert "its fee is taken in USD" in said.reply


def test_row_16_a_price_worked_out_and_far_is_suspicious_saying_it_was_worked_out() -> None:
    """用户说花了 950U 买 10 个 BTC、没说成交价，成交价应该算成 95。
    这一笔只有成交价标可疑，理由先写「是算出来的」，再写离市场价远；回话里也提到远。
    """
    cells = {
        "side": "buy",
        "coin": "BTC",
        "quantity": "10个BTC",
        "total": "950U",
        "fee": "0",
        "time": "今天10点",
    }
    said, _ = send("今天10点花了950U买了10个BTC，手续费0", cells)

    trade, marked = sent_one(said)
    assert trade.price == Decimal("95")
    assert kinds(marked.marks) == {Field.PRICE: MarkKind.SUSPICIOUS}
    reason = mark_on(marked.marks, Field.PRICE).reason or ""
    assert reason.startswith("worked out")
    assert FAR_REASON_START in reason
    assert FAR in said.reply


def test_row_17_a_trade_known_only_to_its_day_is_sent_with_no_mark_on_its_time() -> None:
    """用户只说了「11月20号」、没说几点时，这笔应该只记日子，日子是 2026-11-20。
    成交金额算成 260.0，只有它一个标记；回话里没有「没有几点」的话。
    """
    cells = {
        "side": "buy",
        "coin": "ETH",
        "quantity": "0.1个ETH",
        "price": "2600 USDT",
        "fee": "0",
        "time": "11月20号",
    }
    said, _ = send("11月20号买了0.1个ETH，价格2600 USDT，手续费0", cells)

    trade, marked = sent_one(said)
    assert trade.date_only
    assert trade.day == date(2026, 11, 20)
    assert trade.total == Decimal("260.0")
    assert kinds(marked.marks) == {Field.TOTAL_VALUE: MarkKind.COMPUTED}
    assert "has no time of day" not in said.reply


# --- 反过来：没有可疑标记，就没有「远」那句 ---------------------------------


@pytest.mark.parametrize("price", ["12977 USDT", "324399 USDT", "64880 USDT"])
def test_a_trade_with_no_suspicious_mark_is_never_said_to_be_far(price: str) -> None:
    """BTC 成交价是 12977、324399、64880 USDT 时，都没到 5 倍的界线。
    这笔买卖上没有可疑标记，回话里也没有「离市场价远」的话。
    """
    said, _ = btc_said(price)

    _, marked = sent_one(said)
    assert all(mark.kind is not MarkKind.SUSPICIOUS for mark in marked.marks.marks)
    assert FAR not in said.reply
