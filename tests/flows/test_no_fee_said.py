"""Tests of a fee said to be none ("没有手续费"): sent as 0 in the trade's money, and marked.

When the ledger takes cards, a fee the user said there was none of is
taken as 0, its money is the money the trade is paid in, and both cells
are marked assumed with the user's words quoted. Only the whole of the
last clause counts (one joining word taken off), or what the model copied
into that trade's fee; "都没有手续费" counts for every trade. Anything
alike that is not that is sent as before, its fee empty. A ledger that
takes no cards asks for the fee, as before.

The demo ledger with a euro, as on the assistant page, unless a test makes
its own; a scripted model stands in, its table written out in each test.
Every sentence and figure is invented.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ledger_hand.core.marks import Field, MarkKind, TradeMarks
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.extraction.answer_phrase import (
    AllTrades,
    fees_none_for,
    last_clause,
    said_right_after,
    says_no_fee,
)
from ledger_hand.extraction.picture_reading import PictureRead
from ledger_hand.extraction.prompts.read import READ_PROMPT
from ledger_hand.flows.conversation import (
    AssistantChat,
    Said,
    ScreenshotText,
    say,
    say_from_reading,
)
from ledger_hand.flows.recorded import MarkedTrade, RecordEnding
from ledger_hand.flows.standing import DemoOutcome, demo_save
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro, demo_ledger_with_euro_rates
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table
from tests.flows.vague_money_books import JIA_ASSETS, wu

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
MSFT = "2026年11月24号15点30分在IBKR买了1.5股MSFT，412.5美元一股，"
MSFT_ROW = row(
    side="buy",
    coin="MSFT",
    quantity="1.5股",
    price="412.5美元",
    time="2026年11月24号15点30分",
    platform="IBKR",
)
EN = "Bought 1.5 MSFT shares on IBKR on Nov 24 2026 at 15:30, 412.5 USD each, "
EN_ROW = row(
    side="buy",
    coin="MSFT",
    quantity="1.5",
    price="412.5 USD",
    time="Nov 24 2026 at 15:30",
    platform="IBKR",
)
TWO = "2026年11月20号在OKX买了0.01个BTC，价格95000 USDT，"
BTC_ROW = row(
    side="buy",
    coin="BTC",
    quantity="0.01个BTC",
    price="95000 USDT",
    time="2026年11月20号",
    platform="OKX",
)
ETH_ROW = row(
    side="buy",
    coin="ETH",
    quantity="0.5个ETH",
    price="2650 USDT",
    time="2026年11月20号",
    platform="OKX",
)
SOL_ROW = row(
    side="buy",
    coin="SOL",
    quantity="1个SOL",
    price="200 USDT",
    time="2026年11月20号",
    platform="OKX",
)
SELL = "今天上午9点在OKX卖了0.1个ETH，价格2600 USDT，没有手续费"
SELL_ROW = row(
    side="sell",
    coin="ETH",
    quantity="0.1个ETH",
    price="2600 USDT",
    time="今天上午9点",
    platform="OKX",
)


def said_with(
    words: str, rows: list[dict[str, str]], ledger: FakeLedger | None = None
) -> tuple[Said, FakeLedger]:
    ledger = ledger if ledger is not None else demo_ledger_with_euro_rates()
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", words[:6]))], extraction=[table(*rows)]
    )
    said = say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )
    return said, ledger


def sent(said: Said) -> list[tuple[TradeCard, MarkedTrade]]:
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT, said.reply
    return list(zip(recorded.trades, recorded.marked, strict=True))


def fee_marks(marks: TradeMarks) -> dict[Field, tuple[MarkKind, str | None]]:
    return {
        mark.field: (mark.kind, mark.reason)
        for mark in marks.marks
        if mark.field in (Field.FEE, Field.FEE_ASSET_ID)
    }


def taken_as_none(card: TradeCard, marked: MarkedTrade, words: str, money: str) -> None:
    """The card's fee is 0 in ``money``, whole, both cells assumed with ``words`` quoted."""
    assert card.fee == Decimal(0) and card.fee_asset == money
    assert card.complete and card.missing == ()
    marks = fee_marks(marked.marks)
    assert marks[Field.FEE] == (MarkKind.INFERRED, f'you said "{words}", so the fee is taken as 0')
    assert marks[Field.FEE_ASSET_ID] == (
        MarkKind.INFERRED,
        f'a fee of 0 is taken in the money this trade is paid in, {money}; you said "{words}"',
    )
    sent_marks = {mark.field: mark.kind for mark in card.marks}
    assert sent_marks["fee"] == "inferred" and sent_marks["feeAssetId"] == "inferred"


def left_empty(card: TradeCard, marked: MarkedTrade) -> None:
    assert card.fee is None and card.fee_asset is None
    assert card.missing[-2:] == ("fee", "feeAssetId")
    assert fee_marks(marked.marks) == {}


# --- which words count ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "words",
    [
        "没有手续费",
        "免手续费",
        "无手续费",
        "零手续费",
        "0手续费",
        "０手续费",
        "no fee",
        "No fee.",
        "手续费:没有",
        "手续费：没有",
        "手续费 没有",
        "手续费没有",
        "手续费为无",
        "另外手续费没有",
        "然后没有手续费",
        "而且免手续费",
        "最后无手续费",
        "fee: none",
        "and no fee",
        "then no fee",
        "手续费0",
    ],
)
def test_the_fee_named_as_none_whole_says_no_fee(words: str) -> None:
    assert says_no_fee(words)


@pytest.mark.parametrize(
    "words",
    [
        "没有",
        "无",
        "免费",
        "none",
        "不知道手续费是没有",
        "我觉得手续费没有",
        "IBKR手续费没有",
        "没有手续费？",
        "no fee?",
        "然后没有手续费？",
        "手续费另算",
        "没有手续费发票",
        "手续费没说",
        "不知道有没有手续费",
        "还有没有手续费",
        "然后有没有手续费",
        "都没有手续费",
        "",
    ],
)
def test_anything_else_does_not_say_no_fee(words: str) -> None:
    assert not says_no_fee(words)


def test_every_one_said_before_the_fee_named_as_none_says_none_for_all() -> None:
    for words in ("都没有手续费", "全都没有手续费", "全部无手续费", "然后都没有手续费"):
        assert fees_none_for(words) is AllTrades.EVERY, words
    for words in ("没有手续费", "前两笔都没有手续费", "都没有", "都没有手续费？", "都有手续费"):
        assert fees_none_for(words) is None, words


def test_the_last_clause_is_the_last_one_not_blank_and_none_for_a_question() -> None:
    assert last_clause(MSFT + "没有手续费") == "没有手续费"
    assert last_clause(MSFT + "然后没有手续费。") == "然后没有手续费"
    assert last_clause("…, 412.5 USD each, no fee \n") == "no fee"
    assert last_clause(MSFT + "没有手续费？") is None
    assert last_clause("有手续费吗？没有") == "没有"
    assert last_clause("，。") is None


# --- one trade: the fee said none --------------------------------------------------------------


@pytest.mark.parametrize(
    "tail",
    [
        "没有手续费",
        "免手续费",
        "无手续费",
        "手续费：没有",
        "手续费没有",
        "手续费为无",
        "零手续费",
        "0手续费",
        "然后没有手续费",
        "而且免手续费",
        "最后无手续费",
        "都没有手续费",
    ],
)
def test_one_trade_with_the_fee_said_none_and_left_empty_by_the_model_is_sent_whole(
    tail: str,
) -> None:
    said, ledger = said_with(MSFT + tail, [MSFT_ROW])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, tail, "USD")
    assert said.recorded is not None
    (check,) = said.recorded.checks
    assert check.ready is True and check.missing == ()
    assert "with empty fields" not in said.reply
    assert check.proposal_id is not None
    assert demo_save(ledger, check.proposal_id).outcome is DemoOutcome.DONE


@pytest.mark.parametrize(
    ("tail", "copied"),
    [("没有手续费", "没有手续费"), ("零手续费", "零手续费"), ("0手续费", "0手续费")],
)
def test_the_fee_said_none_and_copied_by_the_model_is_sent_as_0(tail: str, copied: str) -> None:
    said, _ = said_with(MSFT + tail, [MSFT_ROW | {"fee": copied}])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, copied, "USD")


@pytest.mark.parametrize("tail", ["手续费0", "0手续费"])
def test_a_fee_the_model_copied_as_0_is_0_as_before_with_no_new_mark(tail: str) -> None:
    said, _ = said_with(MSFT + tail, [MSFT_ROW | {"fee": "0"}])

    ((card, marked),) = sent(said)
    assert card.fee == Decimal(0) and card.fee_asset == "USD"
    assert fee_marks(marked.marks) == {}


@pytest.mark.parametrize(
    ("tail", "copied"),
    [("no fee", "no fee"), ("no fee", ""), ("fee: none", "fee: none"), ("fee: none", "")],
)
def test_no_fee_in_english_copied_or_left_empty_is_sent_as_0(tail: str, copied: str) -> None:
    said, _ = said_with(EN + tail, [EN_ROW | {"fee": copied}])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, tail, "USD")


@pytest.mark.parametrize("tail", ["没有手续费？", "然后没有手续费？"])
def test_a_question_about_the_fee_leaves_it_empty(tail: str) -> None:
    said, _ = said_with(MSFT + tail, [MSFT_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)
    assert "with empty fields: the fee and the fee's money" in said.reply


# --- the fee not said, or words alike that are not "no fee" --------------------------------------


def test_a_fee_not_said_at_all_is_sent_empty_as_before() -> None:
    words = "2026年11月19号16点在Binance买了1个ETH，成交价2650 USDT"
    said, _ = said_with(
        words,
        [
            row(
                side="buy",
                coin="ETH",
                quantity="1个ETH",
                price="2650 USDT",
                time="2026年11月19号16点",
                platform="Binance",
            )
        ],
    )

    ((card, marked),) = sent(said)
    left_empty(card, marked)
    assert "Trade 1 was sent with empty fields: the fee and the fee's money." in said.reply


@pytest.mark.parametrize(
    "words",
    [
        MSFT + "手续费另算",
        MSFT + "没有手续费发票",
        MSFT + "没有收到手续费发票",
        MSFT + "手续费没说",
        MSFT + "不知道有没有手续费",
        MSFT + "有手续费吗？没有",
        MSFT + "还有没有手续费",
        MSFT + "然后有没有手续费",
        MSFT + "然后不知道有没有手续费",
        MSFT + "前两笔都没有手续费",
        MSFT + "没有手续费？",
        MSFT + "不知道手续费是没有",
        "2026年11月24号15点30分在IBKR免手续费买了1.5股MSFT，412.5美元一股",
    ],
)
def test_words_alike_that_do_not_say_no_fee_leave_it_empty(words: str) -> None:
    said, _ = said_with(words, [MSFT_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


def test_no_fee_said_before_the_last_clause_is_not_taken_for_the_trade() -> None:
    words = "从币安提了500U到OKX，没有手续费，然后在OKX买了0.1个ETH，价格2600 USDT"
    said, _ = said_with(
        words,
        [row(side="buy", coin="ETH", quantity="0.1个ETH", price="2600 USDT", platform="OKX")],
    )

    ((card, marked),) = sent(said)
    left_empty(card, marked)


def test_no_fee_in_english_asked_leaves_it_empty() -> None:
    said, _ = said_with(EN + "no fee?", [EN_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


def test_words_the_model_copied_that_are_not_a_number_nor_no_fee_are_not_taken() -> None:
    said, _ = said_with(MSFT + "手续费1块多", [MSFT_ROW | {"fee": "1块多"}])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


# --- several trades ------------------------------------------------------------------------------


def test_two_trades_and_a_lone_no_fee_left_empty_by_the_model_fill_in_nothing() -> None:
    words = TWO + "手续费0.5 USDT；又买了0.5个ETH，2650 USDT一个，没有手续费"
    said, _ = said_with(words, [BTC_ROW | {"fee": "0.5 USDT"}, ETH_ROW])

    (btc, btc_marks), (eth, eth_marks) = sent(said)
    assert btc.fee == Decimal("0.5") and btc.fee_asset == "USDT"
    left_empty(eth, eth_marks)
    assert fee_marks(btc_marks.marks) == {}


def test_two_trades_and_no_fee_copied_into_the_second_fill_in_the_second_alone() -> None:
    words = TWO + "手续费0.5 USDT；又买了0.5个ETH，2650 USDT一个，没有手续费"
    said, _ = said_with(words, [BTC_ROW | {"fee": "0.5 USDT"}, ETH_ROW | {"fee": "没有手续费"}])

    (btc, btc_marks), (eth, eth_marks) = sent(said)
    assert btc.fee == Decimal("0.5") and fee_marks(btc_marks.marks) == {}
    taken_as_none(eth, eth_marks, "没有手续费", "USDT")


def test_none_for_all_fills_in_every_empty_fee() -> None:
    words = TWO + "又买了0.5个ETH，2650 USDT一个，都没有手续费"
    said, _ = said_with(words, [BTC_ROW, ETH_ROW])

    for card, marked in sent(said):
        taken_as_none(card, marked, "都没有手续费", "USDT")


def test_none_for_all_fills_in_nothing_when_one_trade_has_a_fee_above_0() -> None:
    words = TWO + "手续费0.5 USDT，又买了0.5个ETH，2650 USDT一个，都没有手续费"
    said, _ = said_with(words, [BTC_ROW | {"fee": "0.5 USDT"}, ETH_ROW])

    (btc, _), (eth, eth_marks) = sent(said)
    assert btc.fee == Decimal("0.5")
    left_empty(eth, eth_marks)


def test_none_for_all_of_three_fills_in_all_three() -> None:
    words = TWO + "又买了0.5个ETH，2650 USDT一个，又买了1个SOL，200 USDT一个，全都没有手续费"
    said, _ = said_with(words, [BTC_ROW, ETH_ROW, SOL_ROW])

    trades = sent(said)
    assert len(trades) == 3
    for card, marked in trades:
        taken_as_none(card, marked, "全都没有手续费", "USDT")


def test_none_for_all_leaves_a_fee_already_0_as_it_was_and_fills_in_the_other() -> None:
    words = TWO + "手续费0，又买了0.5个ETH，2650 USDT一个，都没有手续费"
    said, _ = said_with(words, [BTC_ROW | {"fee": "0"}, ETH_ROW])

    (btc, btc_marks), (eth, eth_marks) = sent(said)
    assert btc.fee == Decimal(0) and fee_marks(btc_marks.marks) == {}
    taken_as_none(eth, eth_marks, "都没有手续费", "USDT")


# --- the money of the fee ------------------------------------------------------------------------


def test_a_guessed_money_is_said_for_the_price_alone_and_the_fee_takes_it() -> None:
    words = "2026年11月21号10点在IBKR买了1股KO，一股70美金，没有手续费"
    said, _ = said_with(
        words,
        [
            row(
                side="buy",
                coin="KO",
                quantity="1股",
                price="70美金",
                time="2026年11月21号10点",
                platform="IBKR",
            )
        ],
    )

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "没有手续费", "USD")
    quote = marked.marks.on(Field.QUOTE_ASSET_ID)
    assert quote is not None and quote.kind is MarkKind.INFERRED
    assert quote.reason == (
        "assumed from the last KO trade in the ledger (t-18, 2026-08-18), which used USD"
    )
    guessed = [line for line in said.reply.splitlines() if "may mean USDT or the US dollar" in line]
    assert guessed == [
        "Trade 1: the money you said may mean USDT or the US dollar, so it is priced in USD, the "
        "currency of the last KO trade in the ledger. This is a guess; check it before you "
        "confirm."
    ]


def test_with_the_money_used_empty_the_fee_is_0_with_no_money_and_only_the_fee_marked() -> None:
    words = "2026年11月21号10点在OKX买了1个SOL，一个70美金，没有手续费"
    said, _ = said_with(
        words,
        [
            row(
                side="buy",
                coin="SOL",
                quantity="1个SOL",
                price="70美金",
                time="2026年11月21号10点",
                platform="OKX",
            )
        ],
        wu().taking_cards(),
    )

    ((card, marked),) = sent(said)
    assert card.fee == Decimal(0) and card.fee_asset is None
    assert card.missing == ("quoteAssetId", "feeAssetId")
    assert fee_marks(marked.marks) == {
        Field.FEE: (MarkKind.INFERRED, 'you said "没有手续费", so the fee is taken as 0')
    }
    assert "with empty fields: the money used and the fee's money" in said.reply


# --- a sell ---------------------------------------------------------------------------------------


def test_a_sell_with_the_fee_said_none_is_sent_whole_when_enough_was_held() -> None:
    said, _ = said_with(SELL, [SELL_ROW])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "没有手续费", "USDT")


def test_a_sell_with_the_fee_said_none_is_turned_down_whole_when_none_was_held() -> None:
    said, _ = said_with(SELL, [SELL_ROW], FakeLedger(assets=JIA_ASSETS, trades=()).taking_cards())

    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.LEDGER_REFUSED
    (card,) = recorded.trades
    assert card.fee == Decimal(0) and card.complete


# --- a ledger that takes no cards, and a screenshot ----------------------------------------------


def test_a_ledger_that_takes_no_cards_asks_for_the_fee_as_before() -> None:
    ledger = demo_ledger_with_euro()
    model = RoutedModel(
        tools=[RECORD], screen=[screened(("spot_trade", "2026年11"))], extraction=[table(MSFT_ROW)]
    )
    first = say(
        AssistantChat(),
        MSFT + "没有手续费",
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )
    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert "[Trade 1 of 1: fee]" in first.reply

    second = say(
        first.state,
        "没有",
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert second.recorded is not None and second.recorded.ending is RecordEnding.SENT
    (facts,) = second.recorded.trades
    assert facts.fee == Decimal(0) and facts.fee_asset == "USD"
    assert fee_marks(second.recorded.marked[0].marks) == {}


def test_a_screenshot_read_with_no_fee_last_is_sent_as_the_same_words_typed() -> None:
    words = MSFT + "手续费：无"
    model = RoutedModel(screen=[screened(("spot_trade", words[:6]))], extraction=[table(MSFT_ROW)])
    reading = PictureRead(text=words, calls=(scripted_record(),), version=READ_PROMPT.name)

    said = say_from_reading(
        AssistantChat(),
        ScreenshotText(reading=reading, text=words, note=""),
        model=model,
        ledger=demo_ledger_with_euro_rates(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
    )
    typed, _ = said_with(words, [MSFT_ROW])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "手续费：无", "USD")
    assert said.reply == typed.reply
    assert sent(typed)[0][0] == card


# --- "no fee" said right after something else than the trade (the review of 2026-11-28) ----------

OKX = "2026年11月24号10点在OKX买了0.1个ETH，价格2600 USDT，"
OKX_ROW = row(
    side="buy",
    coin="ETH",
    quantity="0.1个ETH",
    price="2600 USDT",
    time="2026年11月24号10点",
    platform="OKX",
)


@pytest.mark.parametrize(
    "words",
    [
        OKX + "然后转到了冷钱包，没有手续费",
        OKX + "买完提到币安，没有手续费",
        OKX + "然后从币安提了500U到OKX，没有手续费",
        OKX + "转了0.1个ETH到冷钱包，没有手续费",
    ],
)
def test_no_fee_said_after_a_transfer_leaves_the_fee_of_the_trade_empty(words: str) -> None:
    said, _ = said_with(words, [OKX_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


KO_70 = "2026年11月21号10点在IBKR买了2股KO，70一股"
KO_70_ROW = row(
    side="buy",
    coin="KO",
    quantity="2股",
    price="70",
    time="2026年11月21号10点",
    platform="IBKR",
)


def test_no_fee_right_after_a_price_said_before_one_share_is_0() -> None:
    said, _ = said_with(KO_70 + "，没有手续费", [KO_70_ROW])

    ((card, marked),) = sent(said)
    assert card.price == Decimal(70) and card.fee == Decimal(0)
    assert fee_marks(marked.marks) == {
        Field.FEE: (MarkKind.INFERRED, 'you said "没有手续费", so the fee is taken as 0')
    }


def test_no_fee_after_a_price_said_before_one_share_and_a_transfer_leaves_it_empty() -> None:
    said, _ = said_with(KO_70 + "转到冷钱包，没有手续费", [KO_70_ROW])

    ((card, marked),) = sent(said)
    assert card.price == Decimal(70)
    left_empty(card, marked)


def test_no_fee_after_a_clause_with_none_of_the_trades_figures_leaves_it_empty() -> None:
    said, _ = said_with(MSFT + "在IBKR买的，没有手续费", [MSFT_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


def test_no_fee_said_alone_leaves_the_one_trade_the_model_gave_empty() -> None:
    said, _ = said_with("没有手续费", [MSFT_ROW])

    assert said.recorded is not None
    progress = said.recorded.progress
    assert progress.fees_said_none == ()
    assert all(trade.draft.fee is None for trade in progress.trades)


def test_a_price_with_a_decimal_point_is_not_cut_in_two() -> None:
    words = "2026年11月21号10点在IBKR买了1股KO，一股是69.75美金，没有手续费"
    ko = row(
        side="buy",
        coin="KO",
        quantity="1股",
        price="69.75美金",
        time="2026年11月21号10点",
        platform="IBKR",
    )
    said, _ = said_with(words, [ko])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "没有手续费", "USD")


def test_a_price_with_a_thousands_comma_is_not_cut_in_two() -> None:
    words = "2026年11月19号16点在Binance买了1个ETH，价格2,650 USDT，没有手续费"
    eth = row(
        side="buy",
        coin="ETH",
        quantity="1个ETH",
        price="2,650 USDT",
        time="2026年11月19号16点",
        platform="Binance",
    )
    said, _ = said_with(words, [eth])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "没有手续费", "USDT")


def test_none_for_all_said_after_a_transfer_leaves_both_empty() -> None:
    words = TWO + "又买了0.5个ETH，2650 USDT一个，然后都转到了冷钱包，都没有手续费"
    said, _ = said_with(words, [BTC_ROW, ETH_ROW])

    for card, marked in sent(said):
        left_empty(card, marked)


def test_said_right_after_looks_at_where_a_figure_is_first_written() -> None:
    assert said_right_after(OKX + "没有手续费", [Decimal("0.1"), Decimal(2600)])
    assert not said_right_after(
        OKX + "转了0.1个ETH到冷钱包，没有手续费", [Decimal("0.1"), Decimal(2600)]
    )
    assert not said_right_after("没有手续费", [Decimal(1)])
    assert said_right_after(EN + "no fee", [Decimal("1.5"), Decimal("412.5")])
    assert said_right_after("买了1个ETH，价格2,650 USDT，没有手续费", [Decimal(2650)])
    assert last_clause("买了1股KO，一股是69.75美金，没有手续费") == "没有手续费"
    assert last_clause("Bought 1.5 MSFT. No fee.") == "No fee"


# --- the clause before has to end with the trade's figure (the second review, 2026-11-28) -------

D = "2026年11月24号10点在OKX"


@pytest.mark.parametrize(
    ("words", "cells"),
    [
        (D + "买了0.1个ETH，价格2600 USDT转到冷钱包，没有手续费", OKX_ROW),
        (D + "以2600 USDT买了0.1个ETH转到冷钱包，没有手续费", OKX_ROW),
        (
            D + "买了ETH，价格2600 USDT，然后转了0.1个ETH到冷钱包，没有手续费",
            row(side="buy", coin="ETH", quantity="0.1个ETH", price="2600 USDT", platform="OKX"),
        ),
        (
            D + "买了0.1个ETH，然后把260 USDT提到币安，没有手续费",
            row(side="buy", coin="ETH", quantity="0.1个ETH", total="260 USDT", platform="OKX"),
        ),
        (D + "买了0.1个ETH，价格2600 USDT一个转到冷钱包，没有手续费", OKX_ROW),
        (MSFT[:-1] + "左右，没有手续费", MSFT_ROW),
        (D + "买了0.1个ETH，价格2600 USDT一个一个，没有手续费", OKX_ROW),
    ],
)
def test_no_fee_after_a_clause_that_does_not_end_with_the_figure_leaves_it_empty(
    words: str, cells: dict[str, str]
) -> None:
    said, _ = said_with(words, [cells])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


@pytest.mark.parametrize(
    ("words", "cells"),
    [
        (
            D + "花了260U买了0.1个ETH，没有手续费",
            row(
                side="buy",
                coin="ETH",
                quantity="0.1个ETH",
                total="260U",
                time="2026年11月24号10点",
                platform="OKX",
            ),
        ),
        (
            D + "买了0.1个ETH，花了260U，没有手续费",
            row(
                side="buy",
                coin="ETH",
                quantity="0.1个ETH",
                total="260U",
                time="2026年11月24号10点",
                platform="OKX",
            ),
        ),
    ],
)
def test_no_fee_after_the_quantity_or_the_total_is_0(words: str, cells: dict[str, str]) -> None:
    said, _ = said_with(words, [cells])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "没有手续费", "USDT")


def test_a_piece_after_the_price_still_ends_with_the_figure() -> None:
    figures = [Decimal("1.5"), Decimal("412.5")]
    units = ("MSFT", "股", "share", "shares")
    assert said_right_after(MSFT + "没有手续费", figures, units)
    assert said_right_after(EN + "no fee", figures, units)
    assert said_right_after("买了0.5个ETH，2650 USDT一个，都没有手续费", [Decimal(2650)], ("ETH",))
    assert not said_right_after(MSFT[:-1] + "左右，没有手续费", figures, units)
    assert not said_right_after("买了0.1个ETH，价格2600 USDT一个一个，没有手续费", [Decimal(2600)])


# --- the fee said to be 0, and the trades counted before "都" (2026-11-29) ------------------------


@pytest.mark.parametrize(
    "tail",
    [
        "手续费是零",
        "手续费为零",
        "手续费是0",
        "手续费为0",
        "手续费0",
        "0 手续费",
        "零 手续费",
        "0.0手续费",
        "手续费：0",
        "手续费 是 零",
        "然后手续费是零",
    ],
)
def test_the_fee_said_to_be_0_and_left_empty_by_the_model_is_sent_as_0(tail: str) -> None:
    said, _ = said_with(MSFT + tail, [MSFT_ROW])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, tail, "USD")
    assert "with empty fields" not in said.reply


@pytest.mark.parametrize("tail", ["fee is 0", "fee 0", "fee = 0", "fee was 0"])
def test_the_fee_said_to_be_0_in_english_is_sent_as_0(tail: str) -> None:
    said, _ = said_with(EN + tail, [EN_ROW])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, tail, "USD")


def test_the_fee_said_to_be_0_and_copied_whole_by_the_model_is_sent_as_0() -> None:
    said, _ = said_with(MSFT + "手续费是零", [MSFT_ROW | {"fee": "手续费是零"}])

    ((card, marked),) = sent(said)
    taken_as_none(card, marked, "手续费是零", "USD")


@pytest.mark.parametrize("words", ["手续费是零", "没有手续费"])
def test_copied_by_the_model_after_a_transfer_the_fee_said_none_is_0_as_it_was(
    words: str,
) -> None:
    """Pins what is, not what is wanted: what the model copies is not checked against the
    clause before, so a fee said after a transfer is taken. The root is in this program, which
    checks the clause before only for the passage's last clause, not for what the model
    copied; accepted on 2026-11-29, as "没有手续费" was taken so before."""
    passage = MSFT + "然后转到了冷钱包，" + words
    copied, _ = said_with(passage, [MSFT_ROW | {"fee": words}])
    left, _ = said_with(passage, [MSFT_ROW])

    ((card, marked),) = sent(copied)
    taken_as_none(card, marked, words, "USD")
    ((card, marked),) = sent(left)
    left_empty(card, marked)


def test_the_fee_said_to_be_0_and_copied_as_a_number_is_0_with_no_new_mark() -> None:
    """With "手续费0" copied as "0" it is the test of a fee the model copied as 0, above."""
    said, _ = said_with(MSFT + "手续费是零", [MSFT_ROW | {"fee": "零"}])

    ((card, marked),) = sent(said)
    assert card.fee == Decimal(0) and card.fee_asset == "USD"
    assert fee_marks(marked.marks) == {}


@pytest.mark.parametrize(
    "tail",
    [
        "手续费是0.5",
        "手续费是零点五",
        "手续费不是零",
        "手续费是零吗",
        "手续费是零？",
        "手续费好像是零",
        "手续费几乎是零",
        "手续费是0 USD",
        "好像没有手续费",
        "应该没手续费吧",
        "手续费好像没有",
    ],
)
def test_a_fee_not_plainly_said_to_be_0_is_left_empty(tail: str) -> None:
    said, _ = said_with(MSFT + tail, [MSFT_ROW])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


@pytest.mark.parametrize(
    ("words", "copied"),
    [
        (MSFT + "手续费应该是零", ""),
        (MSFT + "手续费应该是没有", ""),
        (MSFT + "手续费应为无", ""),
        (MSFT + "手续费改成没有", ""),
        (MSFT + "手续费改为无", ""),
        (EN + "fee should be none", ""),
        (EN + "fee should be zero", ""),
        (MSFT + "手续费应该是没有", "手续费应该是没有"),
        (MSFT + "手续费改为无", "手续费改为无"),
        (EN + "fee should be none", "fee should be none"),
    ],
)
def test_a_fee_said_as_a_correction_is_left_empty_copied_or_not(words: str, copied: str) -> None:
    """A passage states; "should be" corrects, and is read only in an answer (2026-11-29)."""
    cells = EN_ROW if words.startswith(EN) else MSFT_ROW
    said, _ = said_with(words, [cells | {"fee": copied}])

    ((card, marked),) = sent(said)
    left_empty(card, marked)


AT_TEN = "2026年11月24号10点"


@pytest.mark.parametrize(
    ("words", "cells"),
    [
        (AT_TEN + "转账0.1个ETH，在OKX买的，没有手续费", OKX_ROW | {"price": ""}),
        (AT_TEN + "给朋友转了0.1个ETH，在OKX买的，没有手续费", OKX_ROW | {"price": ""}),
        (AT_TEN + "从OKX提了0.1个ETH，OKX买的，没有手续费", OKX_ROW | {"price": ""}),
        (
            AT_TEN + "充了2600 USDT，在OKX买的，没有手续费",
            OKX_ROW | {"quantity": "", "price": "", "total": "2600 USDT"},
        ),
    ],
)
def test_no_fee_after_where_it_was_bought_said_after_a_transfer_fills_in_nothing(
    words: str, cells: dict[str, str]
) -> None:
    said, _ = said_with(words, [cells])

    assert said.recorded is not None
    progress = said.recorded.progress
    assert progress.fees_said_none == ()
    assert all(trade.draft.fee is None for trade in progress.trades)


TWO_BOUGHT = TWO + "又买了0.5个ETH，2650 USDT一个，"
THREE_BOUGHT = TWO_BOUGHT + "又买了1个SOL，200 USDT一个，"


@pytest.mark.parametrize(
    ("tail", "cells"),
    [
        ("两笔都没有手续费", [BTC_ROW, ETH_ROW]),
        ("2笔都没有手续费", [BTC_ROW, ETH_ROW]),
        ("这两笔都没有手续费", [BTC_ROW, ETH_ROW]),
        ("每笔都没有手续费", [BTC_ROW, ETH_ROW]),
        ("每一笔都没有手续费", [BTC_ROW, ETH_ROW]),
        ("两笔全都无手续费", [BTC_ROW, ETH_ROW]),
        ("三笔都没有手续费", [BTC_ROW, ETH_ROW, SOL_ROW]),
        ("每笔都没有手续费", [BTC_ROW, ETH_ROW, SOL_ROW]),
    ],
)
def test_the_trades_counted_as_they_were_cut_all_with_no_fee_are_each_0(
    tail: str, cells: list[dict[str, str]]
) -> None:
    passage = TWO_BOUGHT if len(cells) == 2 else THREE_BOUGHT
    said, _ = said_with(passage + tail, cells)

    trades = sent(said)
    assert len(trades) == len(cells)
    for card, marked in trades:
        taken_as_none(card, marked, tail, "USDT")


@pytest.mark.parametrize(
    ("words", "cells"),
    [
        (TWO_BOUGHT + "三笔都没有手续费", [BTC_ROW, ETH_ROW]),
        (THREE_BOUGHT + "两笔都没有手续费", [BTC_ROW, ETH_ROW, SOL_ROW]),
        (TWO_BOUGHT + "一笔都没有手续费", [BTC_ROW, ETH_ROW]),
        (TWO_BOUGHT + "前两笔都没有手续费", [BTC_ROW, ETH_ROW]),
        (TWO_BOUGHT + "两笔都没有手续费？", [BTC_ROW, ETH_ROW]),
        (
            TWO + "手续费0.5 USDT，又买了0.5个ETH，2650 USDT一个，两笔都没有手续费",
            [BTC_ROW | {"fee": "0.5 USDT"}, ETH_ROW],
        ),
        (TWO_BOUGHT + "然后都转到了冷钱包，两笔都没有手续费", [BTC_ROW, ETH_ROW]),
    ],
)
def test_trades_counted_otherwise_or_with_a_fee_said_fill_in_nothing(
    words: str, cells: list[dict[str, str]]
) -> None:
    said, _ = said_with(words, cells)

    assert said.recorded is not None
    progress = said.recorded.progress
    assert progress.fees_said_none == ()


def test_the_trades_counted_before_all_with_no_fee() -> None:
    for words in ("两笔都没有手续费", "这2笔都没有手续费", "然后三笔全都无手续费"):
        assert isinstance(fees_none_for(words), int), words
    assert fees_none_for("两笔都没有手续费") == 2
    for words in ("每笔都没有手续费", "这每一笔都没有手续费"):
        assert fees_none_for(words) is AllTrades.EVERY, words
    for words in ("一笔都没有手续费", "2.5笔都没有手续费", "这笔都没有手续费", "两都没有手续费"):
        assert fees_none_for(words) is None, words


# --- a fee said of a transfer the model took for the trade (accepted, 2026-11-29) ----------------

ETH_NO_PRICE = OKX_ROW | {"price": ""}


@pytest.mark.parametrize(
    ("said", "said_before", "cells"),
    [
        (
            OKX + "转账金额260 USDT，手续费是零",
            OKX + "转账金额260 USDT，没有手续费",
            [OKX_ROW | {"total": "260 USDT"}],
        ),
        (AT_TEN + "转账0.1个ETH，手续费是零", AT_TEN + "转账0.1个ETH，没有手续费", [ETH_NO_PRICE]),
        (
            TWO + "又从币安提了0.5个ETH，两笔都没有手续费",
            TWO + "又从币安提了0.5个ETH，都没有手续费",
            [BTC_ROW, ETH_ROW | {"price": ""}],
        ),
    ],
)
def test_a_fee_said_of_a_transfer_the_model_took_for_a_trade_is_0_as_said_the_old_way(
    said: str, said_before: str, cells: list[dict[str, str]]
) -> None:
    """Pins what is, not what is wanted. The model took a transfer for the trade: it copied the
    transfer's figure as the trade's (260), made a trade of a transfer, or cut a transfer into
    a second trade. So the clause before ends with a trade's own figure, and the fee is 0,
    marked assumed with the words quoted, as it was for "没有手续费" before 2026-11-29. The
    root is in the model; the prompt is not changed this round (accepted, 2026-11-29)."""
    for words in (said, said_before):
        recorded = said_with(words, cells)[0].recorded
        assert recorded is not None
        for trade, marked in zip(recorded.progress.trades, recorded.marked, strict=True):
            assert trade.draft.fee == Decimal(0), words
            quoted = fee_marks(marked.marks)[Field.FEE]
            assert quoted[0] is MarkKind.INFERRED and words.split("，")[-1] in str(quoted[1])
