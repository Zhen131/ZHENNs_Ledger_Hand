"""这个文件测账本收有空格的买卖卡之后，助手怎么发卡。大多数测试对应例子表里的一行。
现在助手只追问是哪个资产、买还是卖，和账本定不了的含糊钱词。
别的缺口都变成卡：缺的格留空，不填 0。
说的本身不对的格（例如成交价 0）也留空，标记里写明用户说了什么。
三个数对不上或离市场价很远的，数照发，打可疑标记。
账本多半用演示账本（收卡），个别行自己造账本。
「现在」是 2026-11-24 23:55（布达佩斯）；成交价和市场价差 5 倍算远。
用的是假模型，每条测试里写明它读出的表。话和数字都是编的。
"""

from __future__ import annotations

import io
import json
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.card_record import Doubt
from ledger_hand.core.ledger_records import AssetKind, Pricing, TradeFilter
from ledger_hand.core.marks import (
    REASON_MOST,
    Field,
    FieldMark,
    MarkKind,
    TradeMarks,
    reason_length,
)
from ledger_hand.core.price_check import PriceVerdict
from ledger_hand.core.proposals import CheckOutcome
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.assistant_record import entry_for
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.record_words import price_check_words
from ledger_hand.flows.recorded import MarkedTrade, RecordEnding
from ledger_hand.flows.standing import DemoOutcome, demo_save
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from scripts import try_assistant
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.flows.scripted_flow import copied, row, screened, table
from tests.flows.vague_money_books import JIA_ASSETS, JIA_TRADES, FailingTrades, asset, bought

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
EMPTY = "with empty fields"
NOT_GUESSED = "does not guess which is wrong"
FAR = "far from the market price"
NOT_COMPARED = "not compared with the market price"
_BUDAPEST = ZoneInfo(INVENTED_ZONE)


def cards() -> FakeLedger:
    """这个函数造一本收有空格的卡的演示账本，和现在的真账本一样。"""
    return demo_ledger().taking_cards()


def talk(
    *said: str,
    rows: list[dict[str, str]],
    ledger: FakeLedger | None = None,
    answers: tuple[Step, ...] = (),
) -> tuple[list[Said], FakeLedger]:
    """这个函数在同一个聊天里依次说 `said` 的每一句，模型读出 `rows`，交回每一句的结果和账本。"""
    ledger = ledger if ledger is not None else cards()
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[0][:6]))],
        extraction=[table(*rows)],
        answers=answers,
    )
    state = AssistantChat()
    seen: list[Said] = []
    for words in said:
        result = say(
            state,
            words,
            model=model,
            ledger=ledger,
            now=INVENTED_NOW,
            zone=INVENTED_ZONE,
            max_steps=6,
        )
        seen.append(result)
        state = result.state
    return seen, ledger


def one(words: str, cells: dict[str, str], ledger: FakeLedger | None = None) -> Said:
    (said,), _ = talk(words, rows=[row(**cells)], ledger=ledger)
    return said


def card(said: Said) -> tuple[TradeCard, MarkedTrade]:
    """这个函数交回发出的那一张卡和它的标记；卡留在账本里等着。"""
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT, said.reply
    (sent,) = recorded.trades
    (marked,) = recorded.marked
    return sent, marked


def kinds(marks: TradeMarks) -> dict[Field, MarkKind]:
    return {mark.field: mark.kind for mark in marks.marks}


def mark_on(marks: TradeMarks, field: Field) -> FieldMark:
    found = marks.on(field)
    assert found is not None, marks
    return found


def wire(sent: TradeCard) -> dict[str, tuple[str, str | None]]:
    """这个函数按格列出一张卡发出时带的标记。"""
    return {mark.field: (mark.kind, mark.reason) for mark in sent.marks}


def asked(said: Said, ledger: FakeLedger, label: str) -> None:
    """这个函数检查：有一个关于 `label` 的追问在等着，什么都没发。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING, said.reply
    assert label in said.reply, said.reply
    assert said.sent is None
    assert "propose_add" not in ledger.calls


ETH = {"side": "buy", "coin": "ETH", "quantity": "0.1个ETH", "time": "今天上午10点"}


# --- 第 1 行：第四句话，完整的 --------------------------------------------------------


def test_row_01_the_950_card_is_whole_and_its_marks_reach_the_ledger() -> None:
    """用户说花了 950U 买 0.01 个 BTC、手续费 0，模型读出成交价 950。这张卡是完整的。
    成交价离市场价很远，打可疑标记；成交金额是程序算的，打「算出来」的标记，两个标记一起发给账本。
    检查结果是可以保存，没有空格，回复说离市场价很远，没说有空格。
    """
    said = one(
        "今天上午11点在币安0.01个BTC 花了950U，手续费0",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.01个BTC",
            "price": "950U",
            "fee": "0",
            "time": "今天上午11点",
            "platform": "币安",
        },
    )

    sent, marked = card(said)
    assert sent.complete
    assert kinds(marked.marks) == {
        Field.PRICE: MarkKind.SUSPICIOUS,
        Field.TOTAL_VALUE: MarkKind.COMPUTED,
    }
    assert wire(sent)["price"][0] == "suspicious"
    assert wire(sent)["totalValue"][0] == "computed"
    assert said.recorded is not None
    (check,) = said.recorded.checks
    assert check.ready is True and check.missing == ()
    assert FAR in said.reply and EMPTY not in said.reply


def test_row_01_the_ledger_keeps_the_marks_as_they_came() -> None:
    """同一句话。账本收到这张卡后，留着的标记就是发出去的两个：
    成交价可疑，成交金额是算出来的。
    """
    (said,), ledger = talk(
        "今天上午11点在币安0.01个BTC 花了950U，手续费0",
        rows=[
            row(
                side="buy",
                coin="BTC",
                quantity="0.01个BTC",
                price="950U",
                fee="0",
                time="今天上午11点",
            )
        ],
    )

    assert said.sent is not None
    kept = ledger.marks_of(said.sent.proposals[0])
    assert {(mark.field, mark.kind) for mark in kept} == {
        ("price", "suspicious"),
        ("totalValue", "computed"),
    }


# --- 第 2 到 8 行：没说的格 -------------------------------------------------------------


def test_row_02_no_fee_said_is_a_card_with_the_fee_and_its_money_empty() -> None:
    """用户买了 0.1 个 ETH、成交价 2600 USDT，没说手续费。卡发出去，手续费和手续费的钱两格留空。
    检查结果是还不能保存，回复说第 1 笔带空格发出，空的是这两格。手续费这一格没有打标记。
    """
    said = one("今天上午10点买了0.1个ETH，价格2600 USDT", ETH | {"price": "2600 USDT"})

    sent, marked = card(said)
    assert sent.fee is None and sent.fee_asset is None
    assert sent.missing == ("fee", "feeAssetId")
    assert Field.FEE in marked.marks.empty and Field.FEE_ASSET_ID in marked.marks.empty
    assert said.recorded is not None
    (check,) = said.recorded.checks
    assert check.ready is False and check.missing == ("fee", "feeAssetId")
    assert "Trade 1 was sent with empty fields: the fee and the fee's money." in said.reply
    assert "fee" not in [mark.field for mark in sent.marks]


def test_row_03_a_fee_with_no_money_said_leaves_only_its_money_empty() -> None:
    """用户说手续费 0.5，没说用什么钱付。手续费记 0.5，只有手续费的钱这一格留空，回复提到有空格。"""
    said = one(
        "今天上午10点买了0.1个ETH，价格2600 USDT，手续费0.5",
        ETH | {"price": "2600 USDT", "fee": "0.5"},
    )

    sent, _ = card(said)
    assert sent.fee == Decimal("0.5")
    assert sent.missing == ("feeAssetId",)
    assert EMPTY in said.reply


def test_row_04_no_time_at_all_sends_no_day_no_time_and_no_zone() -> None:
    """用户一点时间都没说。卡里没有日子、没有时间、没有时区，只有「日子」这一格算空格。
    时间和时区没有标记，回复提到有空格。
    """
    cells = {
        "side": "buy",
        "coin": "ETH",
        "quantity": "0.1个ETH",
        "price": "2600 USDT",
        "fee": "0",
    }
    said = one("买了0.1个ETH，价格2600 USDT，手续费0", cells)

    sent, marked = card(said)
    assert sent.occurred is None and sent.zone is None and not sent.date_only
    assert sent.missing == ("occurredDate",)
    assert not {"occurredTime", "occurredTimeZone"} & set(wire(sent))
    assert Field.OCCURRED_DATE in marked.marks.empty
    assert EMPTY in said.reply


def test_row_05_a_day_alone_is_whole_and_sends_the_day() -> None:
    """用户只说「11月20号」。卡是完整的，只发日子 2026-11-20，不算有空格。"""
    said = one(
        "11月20号买了0.1个ETH，价格2600 USDT，手续费0",
        ETH | {"time": "11月20号", "price": "2600 USDT", "fee": "0"},
    )

    sent, _ = card(said)
    assert sent.complete and sent.date_only
    assert sent.day == date(2026, 11, 20)
    assert EMPTY not in said.reply


def test_row_06_25u_said_as_the_quantity_is_taken_as_the_total_and_assumed() -> None:
    """用户说「用25U买了点ETH」，模型把 25U 读成数量。
    程序当它是成交金额 25 USDT，打「程序推的」标记。
    标记的原因里提到 25U。数量和成交价留空，回复提到有空格，这笔没有被列为不发。
    """
    said = one(
        "今天上午10点用25U买了点ETH，手续费0",
        {"side": "buy", "coin": "ETH", "quantity": "25U", "fee": "0", "time": "今天上午10点"},
    )

    sent, marked = card(said)
    assert (sent.quantity, sent.price, sent.total, sent.quote) == (None, None, Decimal(25), "USDT")
    total = mark_on(marked.marks, Field.TOTAL_VALUE)
    assert total.kind is MarkKind.INFERRED
    assert total.reason is not None and "25U" in total.reason
    assert sent.missing == ("quantity", "price")
    assert EMPTY in said.reply
    assert said.recorded is not None and said.recorded.left_out == ()


def test_row_06b_25_read_as_the_total_is_sent_unmarked() -> None:
    """模型直接把 25 USDT 读成成交金额。卡里成交金额是 25、数量和成交价留空，成交金额上没有标记。"""
    said = one(
        "今天上午10点用25 USDT买了点ETH，手续费0",
        {"side": "buy", "coin": "ETH", "total": "25 USDT", "fee": "0", "time": "今天上午10点"},
    )

    sent, marked = card(said)
    assert (sent.quantity, sent.price, sent.total) == (None, None, Decimal(25))
    assert marked.marks.on(Field.TOTAL_VALUE) is None
    assert EMPTY in said.reply


def test_row_07_no_price_and_no_total_leaves_both_empty() -> None:
    """用户买了 0.1 个 ETH、手续费 0，没说成交价也没说成交金额。成交价和成交金额留空，
    用的钱和手续费的钱也留空。成交价和市场价没法比，回复提到有空格。
    """
    said = one("今天上午10点买了0.1个ETH，手续费0", ETH | {"fee": "0"})

    sent, marked = card(said)
    assert (sent.price, sent.total) == (None, None)
    # 钱的词也没说，所以用的钱也是空的。
    assert sent.missing == ("price", "totalValue", "quoteAssetId", "feeAssetId")
    assert marked.price.verdict is PriceVerdict.NO_PRICE
    assert EMPTY in said.reply


def test_row_08_no_quantity_leaves_it_and_the_total_empty() -> None:
    """用户说成交价 2600 USDT，没说数量。数量和成交金额留空，成交价 2600 照发，回复提到有空格。"""
    cells = {"side": "buy", "coin": "ETH", "price": "2600 USDT", "fee": "0", "time": "今天上午10点"}
    said = one("今天上午10点买了ETH，价格2600 USDT，手续费0", cells)

    sent, _ = card(said)
    assert (sent.quantity, sent.total, sent.price) == (None, None, Decimal(2600))
    assert EMPTY in said.reply


# --- 第 9 行：三个数对不上 -------------------------------------------------


SOL_200 = {
    "side": "buy",
    "coin": "SOL",
    "quantity": "0.094326个SOL",
    "price": "212.03 USDT",
    "total": "200 USDT",
    "fee": "0",
    "time": "今天上午8:25",
}


def test_row_09_three_figures_that_disagree_are_sent_as_said_all_three_suspicious() -> None:
    """用户说花了 200 USDT 买 0.094326 个 SOL、均价 212.03，三个数对不上。
    三个数照用户说的发出，数量、成交价、成交金额都打可疑标记。
    成交金额的原因提到 200 USDT。回复说程序不替用户断定哪个错，也没有追问。
    """
    said = one("今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0", SOL_200)

    sent, marked = card(said)
    assert (sent.quantity, sent.price, sent.total) == (
        Decimal("0.094326"),
        Decimal("212.03"),
        Decimal("200"),
    )
    for field in (Field.QUANTITY, Field.PRICE, Field.TOTAL_VALUE):
        assert mark_on(marked.marks, field).kind is MarkKind.SUSPICIOUS
    total = mark_on(marked.marks, Field.TOTAL_VALUE)
    assert total.reason is not None and "200 USDT" in total.reason
    assert Doubt.of(total.reason) is Doubt.DISAGREE
    assert NOT_GUESSED in said.reply
    assert "0.094326" in said.reply and "212.03" in said.reply and "200" in said.reply
    assert "which-cell" not in said.reply and "Which" not in said.reply


# --- 第 10 到 13 行和 15c：仍然要追问的 -----------------------------------------------


def test_row_10_an_asset_not_said_is_asked() -> None:
    """用户说「买了点那个币，花了30 USDT」，没说是哪个资产。应该追问资产，什么都没发。"""
    (said,), ledger = talk(
        "今天买了点那个币，花了30 USDT",
        rows=[row(side="buy", total="30 USDT", time="今天")],
    )

    asked(said, ledger, "asset")


def test_row_11_buy_or_sell_not_said_is_asked() -> None:
    """用户说 0.1 个 ETH、成交价 2600 USDT，没说买还是卖。应该追问买还是卖，什么都没发。"""
    (said,), ledger = talk(
        "今天上午10点0.1个ETH，价格2600 USDT，手续费0",
        rows=[
            row(coin="ETH", quantity="0.1个ETH", price="2600 USDT", fee="0", time="今天上午10点")
        ],
    )

    asked(said, ledger, "buy")


DOT_30 = {
    "side": "buy",
    "coin": "DOT",
    "total": "30美金",
    "price": "5",
    "fee": "0",
    "time": "今天上午10点",
}


def test_row_12_a_vague_money_for_an_asset_with_no_trade_is_asked() -> None:
    """用户说花了 30 美金买 DOT。「美金」含糊，账本里 DOT 没有买卖，没法定。
    应该追问用哪种钱定价。
    """
    (said,), ledger = talk("今天上午10点花了30美金买了DOT，均价5，手续费0", rows=[row(**DOT_30)])

    asked(said, ledger, "pricing currency")


def test_row_13_answered_us_dollars_it_is_sent_in_usd_with_no_guess() -> None:
    """上一条追问之后用户答「美元」。卡发出，用的钱和手续费的钱都是 USD，用的钱这一格没有标记。"""
    (first, second), ledger = talk(
        "今天上午10点花了30美金买了DOT，均价5，手续费0",
        "美元",
        rows=[row(**DOT_30)],
        answers=(copied("美元"),),
    )

    assert first.sent is None
    sent, marked = card(second)
    assert sent.quote == "USD" and sent.fee_asset == "USD"
    assert marked.marks.on(Field.QUOTE_ASSET_ID) is None


# --- 第 14、15 行：钱没说，或定不了 ------------------------------------------


def test_row_14_no_word_for_money_leaves_both_moneys_empty_and_the_price_not_compared() -> None:
    """用户说成交价 2600，没说钱。用的钱和手续费的钱留空，手续费 0 照发，两格没有标记。
    不知道用什么钱，成交价就不和市场价比，回复也这样说。
    """
    said = one("今天上午10点买了0.1个ETH，价格2600，手续费0", ETH | {"price": "2600", "fee": "0"})

    sent, marked = card(said)
    assert (sent.quote, sent.fee_asset) == (None, None)
    assert sent.fee == Decimal(0)
    assert marked.marks.on(Field.QUOTE_ASSET_ID) is None
    assert marked.marks.on(Field.FEE_ASSET_ID) is None
    assert marked.price.verdict is PriceVerdict.NO_MONEY
    assert EMPTY in said.reply and NOT_COMPARED in said.reply


def eth_ledger(*extra: tuple[str, object]) -> FakeLedger:
    """这个函数造一本账：ETH 在 2026-08-03 既用 USDT 也用美元买过，ETH 的市场价是 2701 USDT。"""
    trades = (
        *JIA_TRADES,
        ("t-eth-usd", bought("ETH", "USD", (2026, 8, 3, 15, 0))),
        *extra,
    )
    return FakeLedger(
        assets=JIA_ASSETS, trades=trades, prices={("ETH", "USDT"): Decimal(2701)}
    ).taking_cards()


ETH_30_DAO = {
    "side": "buy",
    "coin": "ETH",
    "total": "30刀",
    "price": "240",
    "fee": "0",
    "time": "今天10点",
}


def test_row_15_dao_on_a_day_that_used_both_moneys_is_empty_and_suspicious() -> None:
    """用户说花了 30「刀」买 ETH、均价 240。账本里 ETH 最近那天既用过 USDT 也用过 USD，定不了。
    用的钱留空，打可疑标记，原因说两种都用过。数量照算是 0.125，成交价不和市场价比。
    """
    said = one("今天10点花了30刀买了ETH，均价240，手续费0", ETH_30_DAO, eth_ledger())

    sent, marked = card(said)
    assert (sent.quote, sent.fee_asset) == (None, None)
    quote = mark_on(marked.marks, Field.QUOTE_ASSET_ID)
    assert quote.kind is MarkKind.SUSPICIOUS
    assert quote.reason is not None and "used both" in quote.reason
    assert Doubt.of(quote.reason) is Doubt.MONEY_TWO_USED
    assert marked.marks.on(Field.PRICE) is None
    assert marked.price.verdict is PriceVerdict.NO_MONEY
    assert sent.quantity == Decimal("0.125")
    assert EMPTY in said.reply and NOT_COMPARED in said.reply


def test_row_15b_dao_when_eth_was_last_traded_in_cny_is_empty_and_says_cny() -> None:
    """同样说「刀」，但 ETH 最近一笔用的是 CNY。用的钱留空，标记的原因说最近一笔用了 CNY。"""
    cny = asset("CNY", AssetKind.CASH, Pricing.CAN_PRICE)
    trades = (*JIA_TRADES, ("t-eth-cny", bought("ETH", "CNY", (2026, 8, 9, 10, 0))))
    ledger = FakeLedger(assets=(*JIA_ASSETS, cny), trades=trades).taking_cards()
    said = one("今天10点花了30刀买了ETH，均价2400，手续费0", ETH_30_DAO | {"price": "2400"}, ledger)

    sent, marked = card(said)
    assert sent.quote is None
    quote = mark_on(marked.marks, Field.QUOTE_ASSET_ID)
    assert quote.reason is not None and "CNY" in quote.reason
    assert Doubt.of(quote.reason) is Doubt.MONEY_OTHER_USED
    assert EMPTY in said.reply


def test_row_15c_dao_when_the_ledger_cannot_be_asked_is_still_asked() -> None:
    """账本查不了买卖时，用户说「刀」，还是追问用哪种钱定价。"""
    ledger = FailingTrades(assets=JIA_ASSETS, trades=JIA_TRADES).taking_cards()
    (said,), _ = talk(
        "今天10点花了30刀买了ETH，均价240，手续费0", rows=[row(**ETH_30_DAO)], ledger=ledger
    )

    asked(said, ledger, "pricing currency")


def test_row_15d_a_fee_in_dao_follows_the_usdt_said_with_the_price() -> None:
    """成交价后面写了 USDT，手续费写 1 刀。手续费跟着成交价用 USDT，两格都是 USDT，没有标记。"""
    said = one(
        "今天10点买了0.1个ETH，均价2400 USDT，手续费1刀",
        ETH | {"time": "今天10点", "price": "2400 USDT", "fee": "1刀"},
        eth_ledger(),
    )

    sent, marked = card(said)
    assert (sent.quote, sent.fee_asset) == ("USDT", "USDT")
    assert marked.marks.on(Field.QUOTE_ASSET_ID) is None
    assert marked.marks.on(Field.FEE_ASSET_ID) is None


def test_row_15d_a_fee_in_dao_with_no_money_said_elsewhere_leaves_both_empty_and_suspicious() -> (
    None
):
    """成交价 2400 后面没写钱，成交价的钱只说了「刀」，手续费 1 刀。
    用的钱和手续费的钱都留空，都打可疑标记。
    """
    said = one(
        "今天10点买了0.1个ETH，均价2400，手续费1刀",
        ETH | {"time": "今天10点", "price": "2400", "price_currency": "刀", "fee": "1刀"},
        eth_ledger(),
    )

    sent, marked = card(said)
    assert (sent.quote, sent.fee_asset) == (None, None)
    for field in (Field.QUOTE_ASSET_ID, Field.FEE_ASSET_ID):
        assert mark_on(marked.marks, field).kind is MarkKind.SUSPICIOUS


# --- 第 22 到 26 行：说了，但说的本身不对 ------------------------------------------


def test_row_22_a_price_of_0_is_empty_and_suspicious_with_the_0() -> None:
    """用户说成交价 0 USDT。成交价和成交金额留空，成交价打可疑标记。
    原因是「你说成交价是 0，不大于 0」，发给账本的标记也一样。
    """
    said = one(
        "今天上午10点买了0.1个ETH，价格0 USDT，手续费0", ETH | {"price": "0 USDT", "fee": "0"}
    )

    sent, marked = card(said)
    assert (sent.price, sent.total) == (None, None)
    price = mark_on(marked.marks, Field.PRICE)
    assert price.kind is MarkKind.SUSPICIOUS
    assert price.reason == "you said the price was 0, which is not above zero"
    assert wire(sent)["price"] == ("suspicious", price.reason)
    assert EMPTY in said.reply


def test_row_23_a_day_after_today_is_empty_and_suspicious_and_no_time_is_sent() -> None:
    """用户说「明天上午10点」。日子留空，带一个标记，原因提到 2026-11-25 在今天之后。
    不发时间和时区。
    """
    said = one(
        "明天上午10点买了0.1个ETH，价格2600 USDT，手续费0",
        ETH | {"time": "明天上午10点", "price": "2600 USDT", "fee": "0"},
    )

    sent, marked = card(said)
    assert sent.occurred is None and sent.zone is None
    day = mark_on(marked.marks, Field.OCCURRED_DATE)
    assert day.reason is not None and "2026-11-25" in day.reason and "after today" in day.reason
    assert not {"occurredTime", "occurredTimeZone"} & set(wire(sent))
    assert EMPTY in said.reply


def test_row_24_a_fee_not_below_the_quantity_keeps_the_quantity_and_empties_the_fee() -> None:
    """买了 0.001 个 BTC，手续费 0.002 BTC，手续费比数量还大。数量照发，手续费留空。
    两格的标记原因里都有 0.001 和 0.002。
    """
    said = one(
        "今天上午10点买了0.001个BTC，价格60000 USDT，手续费0.002 BTC",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.001个BTC",
            "price": "60000 USDT",
            "fee": "0.002 BTC",
            "time": "今天上午10点",
        },
    )

    sent, marked = card(said)
    assert sent.quantity == Decimal("0.001") and sent.fee is None
    for field in (Field.QUANTITY, Field.FEE):
        reason = mark_on(marked.marks, field).reason
        assert reason is not None and "0.001" in reason and "0.002" in reason
    assert EMPTY in said.reply


def test_row_25_a_platform_too_long_is_not_sent_and_suspicious() -> None:
    """平台名有 200 个字，超过账本允许的长度。平台不发，打可疑标记，原因说太长，并带开头 5 个字。"""
    long = "一个特别长的平台名字" * 20
    said = one(
        f"今天上午10点在{long}买了0.1个ETH，价格2600 USDT，手续费0",
        ETH | {"price": "2600 USDT", "fee": "0", "platform": long},
    )

    sent, marked = card(said)
    assert sent.platform == ""
    platform = mark_on(marked.marks, Field.PLATFORM)
    assert platform.reason is not None and "longer than the ledger allows" in platform.reason
    assert long[:5] in platform.reason
    assert wire(sent)["platform"][0] == "suspicious"


def test_row_26_disagreeing_and_far_is_one_suspicious_price_mark_disagreement_first() -> None:
    """数对不上，成交价 21.2 又离市场价很远。成交价只有一个可疑标记，
    原因里先说「对不上」，再说「离市场价很远」，成交金额 200 照发。
    """
    cells = SOL_200 | {"price": "21.2 USDT"}
    said = one("今天上午8:25花了200 USDT买入了0.094326个SOL，均价21.2 USDT，手续费0", cells)

    sent, marked = card(said)
    price = mark_on(marked.marks, Field.PRICE)
    assert price.kind is MarkKind.SUSPICIOUS
    assert price.reason is not None
    assert price.reason.index(NOT_GUESSED) < price.reason.index(FAR)
    assert len([mark for mark in sent.marks if mark.field == "price"]) == 1
    assert sent.total == Decimal("200")
    assert NOT_GUESSED in said.reply and FAR in said.reply


# --- 第 27 行：以前的账本仍然每一格都问 ----------------------------------


def test_row_27_a_ledger_that_takes_no_card_is_asked_the_fee_and_sent_no_marks() -> None:
    """账本不收有空格的卡时，没说手续费，助手像以前一样追问手续费，什么都没发。"""
    ledger = demo_ledger()
    (said,), _ = talk(
        "今天上午10点买了0.1个ETH，价格2600 USDT",
        rows=[row(**(ETH | {"price": "2600 USDT"}))],
        ledger=ledger,
    )

    asked(said, ledger, "fee")


# --- 第 16 到 20 行：和以前一样 ----------------------------------------------------------------


def test_row_16_tesla_is_as_before_on_a_ledger_that_takes_cards_and_one_that_does_not() -> None:
    """用户说买了 2 股特斯拉。在收卡的账本和不收卡的账本上，回复和结局都一样。
    收卡的账本上这一句什么都没发出。"""
    words = "今天下午买了2股特斯拉，每股300美元，手续费1美元"
    cells = {"side": "buy", "coin": "特斯拉", "quantity": "2股", "price": "300美元",
             "fee": "1美元", "time": "今天下午"}  # fmt: skip
    before = one(words, cells, demo_ledger())
    now = one(words, cells)

    assert now.reply == before.reply
    assert now.sent is None
    assert now.recorded is not None and before.recorded is not None
    assert now.recorded.ending is before.recorded.ending


def test_row_17_two_trades_one_whole_and_one_with_no_fee_are_two_cards() -> None:
    """一句话里两笔买卖：BTC 那笔完整，ETH 那笔没说手续费。发出两张卡，
    第 1 张可以保存，第 2 张缺手续费和手续费的钱；回复只说第 2 笔带空格。
    """
    (said,), _ = talk(
        "今天上午10点买了0.01个BTC，价格60000 USDT，手续费0；还买了0.1个ETH，价格2600 USDT",
        rows=[
            row(side="buy", coin="BTC", quantity="0.01个BTC", price="60000 USDT", fee="0",
                time="今天上午10点"),
            row(**(ETH | {"price": "2600 USDT"})),
        ],
    )  # fmt: skip

    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT
    first, second = said.recorded.checks
    assert first.ready is True
    assert second.ready is False and second.missing == ("fee", "feeAssetId")
    assert "Trade 2 was sent with empty fields" in said.reply
    assert "Trade 1 was sent with empty fields" not in said.reply


SELL_5 = {
    "side": "sell",
    "coin": "BTC",
    "quantity": "5个BTC",
    "price": "60000 USDT",
    "time": "今天上午9点",
}


def test_row_18_selling_more_than_held_with_no_fee_carries_the_ledgers_own_words() -> None:
    """用户卖 5 个 BTC、成交价 60000 USDT，没说手续费，卖得比手里多。卡照发。
    检查的问题码是 `INSUFFICIENT_HOLDINGS`，回复提到有空格，并带上账本自己的说明。
    """
    said = one("今天上午9点卖了5个BTC，价格60000 USDT", SELL_5)

    sent, _ = card(said)
    assert said.recorded is not None
    (check,) = said.recorded.checks
    assert check.problem is not None and check.problem.code == "INSUFFICIENT_HOLDINGS"
    assert EMPTY in said.reply
    assert check.problem.message in said.reply


def test_row_19_selling_more_than_held_with_every_cell_is_turned_down_as_before() -> None:
    """同样卖 5 个 BTC，但手续费 0 都说全了。
    账本拒绝，结局是账本拒绝，检查结果是失败，和以前一样。
    """
    said = one("今天上午9点卖了5个BTC，价格60000 USDT，手续费0", SELL_5 | {"fee": "0"})

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.LEDGER_REFUSED
    (check,) = said.recorded.checks
    assert check.outcome is CheckOutcome.FAILED


# --- 账本查不完整时说的话 ----------------------------------


def test_a_sell_with_no_price_is_never_said_to_have_nothing_wrong() -> None:
    """卖 0.1 个 BTC，没说成交价。回复说成交价、成交金额、用的钱都空着，所以查不完整。
    够不够卖要等补全才能查，回复不会说「没有问题」。
    """
    said = one(
        "今天上午9点卖了0.1个BTC，手续费0",
        SELL_5 | {"quantity": "0.1个BTC", "price": "", "fee": "0"},
    )

    card(said)
    assert (
        "cannot check it in full while the price, the total and the money used are empty"
        in said.reply
    )
    assert "Whether you held enough to sell can be checked only once" in said.reply
    assert "no problem" not in said.reply.lower()


# --- 在演示账本里保存有空格的卡 -------------------------------------


def test_a_card_with_an_empty_cell_cannot_be_saved_and_the_book_stays() -> None:
    """买 ETH 没说手续费，卡发给演示账本。直接保存时失败，说明里提到 fee 和 feeAssetId 两格。
    账本里的买卖笔数没变。
    """
    (said,), ledger = talk(
        "今天上午10点买了0.1个ETH，价格2600 USDT", rows=[row(**(ETH | {"price": "2600 USDT"}))]
    )

    assert said.sent is not None
    before = len(ledger.list_trades(_ALL).trades)
    done = demo_save(ledger, said.sent.proposals[0])
    assert done.outcome is DemoOutcome.FAILED
    assert done.failure is not None and "fee, feeAssetId" in done.failure.message
    assert len(ledger.list_trades(_ALL).trades) == before


_ALL = TradeFilter()


# --- 每个会发卡的行，发给账本的东西 ------------------------------

SENT_ROWS = {
    "2 no fee": ("今天上午10点买了0.1个ETH，价格2600 USDT", ETH | {"price": "2600 USDT"}),
    "3 no fee money": (
        "今天上午10点买了0.1个ETH，价格2600 USDT，手续费0.5",
        ETH | {"price": "2600 USDT", "fee": "0.5"},
    ),
    "4 no time": (
        "买了0.1个ETH，价格2600 USDT，手续费0",
        {"side": "buy", "coin": "ETH", "quantity": "0.1个ETH", "price": "2600 USDT", "fee": "0"},
    ),
    "6 25U": (
        "今天上午10点用25U买了点ETH，手续费0",
        {"side": "buy", "coin": "ETH", "quantity": "25U", "fee": "0", "time": "今天上午10点"},
    ),
    "7 no price": ("今天上午10点买了0.1个ETH，手续费0", ETH | {"fee": "0"}),
    "9 disagree": (
        "今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0",
        SOL_200,
    ),
    "14 no money": (
        "今天上午10点买了0.1个ETH，价格2600，手续费0",
        ETH | {"price": "2600", "fee": "0"},
    ),
    "22 price 0": (
        "今天上午10点买了0.1个ETH，价格0 USDT，手续费0",
        ETH | {"price": "0 USDT", "fee": "0"},
    ),
    "23 tomorrow": (
        "明天上午10点买了0.1个ETH，价格2600 USDT，手续费0",
        ETH | {"time": "明天上午10点", "price": "2600 USDT", "fee": "0"},
    ),
    "24 fee not below": (
        "今天上午10点买了0.001个BTC，价格60000 USDT，手续费0.002 BTC",
        {"side": "buy", "coin": "BTC", "quantity": "0.001个BTC", "price": "60000 USDT",
         "fee": "0.002 BTC", "time": "今天上午10点"},
    ),
    "26 disagree and far": (
        "今天上午8:25花了200 USDT买入了0.094326个SOL，均价21.2 USDT，手续费0",
        SOL_200 | {"price": "21.2 USDT"},
    ),
}  # fmt: skip


@pytest.mark.parametrize(("words", "cells"), SENT_ROWS.values(), ids=SENT_ROWS.keys())
def test_what_the_ledger_is_handed_keeps_its_rules_and_no_empty_cell_is_0(
    words: str, cells: dict[str, str]
) -> None:
    """对 11 种会发卡的情形各跑一次。账本留着的卡和发出的一样，六个数和钱的格空着就是 `None`。
    每格最多一个标记。空格、时间、时区上的标记都是可疑，可疑的都有原因，不超过账本允许的长度。
    每个标记只有三项：格、种类、原因。那六格都不是空串。
    """
    (said,), ledger = talk(words, rows=[row(**cells)])

    sent, _ = card(said)
    assert said.sent is not None
    kept = ledger.card_of(said.sent.proposals[0])
    assert kept == sent
    for name, value in {
        "quantity": sent.quantity, "price": sent.price, "totalValue": sent.total,
        "quoteAssetId": sent.quote, "fee": sent.fee, "feeAssetId": sent.fee_asset,
    }.items():  # fmt: skip
        if name in sent.missing:
            assert value is None
        assert value != ""
    fields = [one.field for one in sent.marks]
    assert len(fields) == len(set(fields))
    for one in sent.marks:
        assert one.kind in {"computed", "inferred", "suspicious"}
        if one.field in sent.missing or one.field in {"occurredTime", "occurredTimeZone"}:
            assert one.kind == "suspicious"
        if one.kind == "suspicious":
            assert one.reason is not None and one.reason.strip()
            # 只有程序自己会说的几种原因：离市场价很远，或某种 `Doubt`。
            assert FAR in one.reason or Doubt.of(one.reason) is not None, one.reason
        if one.reason is not None:
            assert reason_length(one.reason) <= REASON_MOST
        assert set(one.as_dict()) == {"field", "kind", "reason"}


# --- 这台机器上留的记录，第 2 行和第 9 行 --------------------------------------------


def test_the_record_keeps_a_cards_empty_cells_as_null_and_names_them() -> None:
    """买 ETH 没说手续费，发卡后留下的记录里，手续费和手续费的钱是空值，
    并列出空的两格 fee 和 feeAssetId。记录转成文字再读回来，和原来一样。
    """
    words = "今天上午10点买了0.1个ETH，价格2600 USDT"
    said = one(words, ETH | {"price": "2600 USDT"})

    entry = entry_for(said, words=words, at=INVENTED_NOW, model="invented-model")

    (trade,) = entry["trades"]
    assert (trade["fee"], trade["fee_asset"]) == (None, None)
    (kept,) = entry["marks"]
    assert kept["empty"] == ["fee", "feeAssetId"]
    assert json.loads(json.dumps(entry)) == entry


def test_the_record_keeps_the_three_suspicious_marks_of_figures_that_disagree() -> None:
    """三个数对不上的那笔，记录里成交金额是 200、数量是 0.094326，没有空格。
    数量、成交价、成交金额三格各有一个可疑标记。
    """
    words = "今天上午8:25花了200 USDT买入了0.094326个SOL，均价212.03 USDT，手续费0"
    said = one(words, SOL_200)

    entry = entry_for(said, words=words, at=INVENTED_NOW, model="invented-model")

    (trade,) = entry["trades"]
    assert trade["total"] == "200" and trade["quantity"] == "0.094326"
    (kept,) = entry["marks"]
    assert kept["empty"] == []
    assert {(one["field"], one["kind"]) for one in kept["marks"]} == {
        ("quantity", "suspicious"),
        ("price", "suspicious"),
        ("totalValue", "suspicious"),
    }


# --- 试跑脚本 -------------------------------------------------------------------------


def test_the_try_out_script_prints_none_for_an_empty_cell_and_one_line_more() -> None:
    """用试跑脚本跑「买 ETH 没说手续费」。脚本正常结束，空的手续费印成 none。
    多印一行说空的是哪两格，账本还不能保存。
    还印一行说成交价的钱说了、手续费的钱空着。
    """
    words = "今天上午10点买了0.1个ETH，价格2600 USDT"
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", "ETH"))],
        extraction=[table(row(**(ETH | {"price": "2600 USDT"})))],
    )
    out = io.StringIO()

    status = try_assistant.main([words], out=out, model=model, max_steps=6)

    printed = out.getvalue()
    assert status == 0
    assert "buy 0.1 ETH at 2600 USDT, total 260 USDT, fee none," in printed
    assert "    empty: the fee and the fee's money; the ledger: cannot be saved yet" in printed
    assert "money: price said, fee empty" in printed


def test_one_empty_cell_the_ledger_would_check_is_said_with_is() -> None:
    """用户说「明天上午10点」，日子留空。
    回复说「查不完整，因为日子是空的」，空的是一格，所以用单数。
    """
    said = one(
        "明天上午10点买了0.1个ETH，价格2600 USDT，手续费0",
        ETH | {"time": "明天上午10点", "price": "2600 USDT", "fee": "0"},
    )

    assert "cannot check it in full while the day is empty" in said.reply


def test_a_price_left_empty_is_said_as_not_compared_for_that_reason() -> None:
    """没说成交价。成交价和市场价没比，原因说成「成交价留空」，回复里不用「没比」那句通用的话。"""
    said = one("今天上午10点买了0.1个ETH，手续费0", ETH | {"fee": "0"})

    _, marked = card(said)
    assert price_check_words(marked.price) == "not compared: the price is left empty"
    assert NOT_COMPARED not in said.reply
