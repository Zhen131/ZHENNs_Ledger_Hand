"""Tests of when the fee's money goes on the card: said, or the trade's own, never another guess.

A vague word for the fee's money ("美金", "刀") is taken from the ledger's
last trade only as the trade's own money, once that is settled as USDT or
the US dollar; otherwise the card leaves the fee's money empty and
doubted, so that the ledger keeps it in step with the money the user picks
there (21B, part 6). One test a line of that table. The demo ledger with
a euro, as on the assistant page (MSFT last traded in USD, with no money
of its own named), and the book of ``test_own_money_examples`` for the
lines that need another asset. A scripted model stands in for every call;
every sentence and figure is invented.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

import pytest

from ledger_hand.core.card_record import Doubt
from ledger_hand.core.followup import AskCell, Cell
from ledger_hand.core.ledger_records import AssetKind
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows import recording
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro, demo_ledger_with_euro_rates
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import Step, scripted_record
from tests.flows import test_own_money_examples as own
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
SAID = "2026年11月24号10点在IBKR买了1股MSFT，"
MSFT = {
    "side": "buy",
    "coin": "MSFT",
    "quantity": "1股",
    "time": "2026年11月24号10点",
    "platform": "IBKR",
}
GUESSED_FEE = "the money you said for the fee may mean USDT or the US dollar, so it is taken in"
EMPTY = None


def talk(
    *words: str,
    cells: dict[str, str],
    ledger: FakeLedger,
    answers: Sequence[Step] = (),
    now: datetime = INVENTED_NOW,
    zone: str = INVENTED_ZONE,
) -> list[Said]:
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words[0][:6]))],
        extraction=[table(row(**cells))],
        answers=answers,
    )
    state = AssistantChat()
    seen = []
    for one in words:
        said = say(
            state,
            one,
            model=model,
            ledger=ledger,
            now=now,
            zone=zone,
            max_steps=6,
        )
        seen.append(said)
        state = said.state
    return seen


def card_of(said: Said) -> TradeCard:
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    (card,) = said.recorded.trades
    return card


def fee_money_mark(said: Said) -> tuple[MarkKind, str | None] | None:
    assert said.recorded is not None
    mark = said.recorded.marked[0].marks.on(Field.FEE_ASSET_ID)
    return None if mark is None else (mark.kind, mark.reason)


def left_for_the_user(said: Said, word: str) -> None:
    """The fee's money sent empty, doubted with the new reason, and no guess on it."""
    card = card_of(said)
    assert card.fee == Decimal(1) and card.fee_asset is None
    mark = fee_money_mark(said)
    assert mark is not None and mark[0] is MarkKind.SUSPICIOUS, mark
    assert Doubt.of(mark[1] or "") is Doubt.FEE_MONEY_OPEN
    assert f'you said "{word}" for the fee' in (mark[1] or "")
    sent = [one for one in card.marks if one.field == "feeAssetId"]
    assert [one.kind for one in sent] == ["suspicious"]
    assert GUESSED_FEE not in said.reply
    assert "the fee's money" in said.reply


# --- lines 1 to 9: unchanged -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "price", "fee", "quote", "fee_asset", "mark"),
    [
        (1, "410 USD", "1 USDT", "USD", "USDT", MarkKind.SUSPICIOUS),
        (2, "410美元", "1美元", "USD", "USD", None),
        (3, "410美元", "1", "USD", EMPTY, None),
        (6, "410美元", "0", "USD", "USD", None),
        (7, "410美金", "1美金", "USD", "USD", MarkKind.INFERRED),
        (8, "410美元", "1美金", "USD", "USD", None),
    ],
)
def test_lines_1_to_8_a_fee_s_money_said_or_the_trade_s_own_is_sent_as_before(
    line: int, price: str, fee: str, quote: str, fee_asset: str | None, mark: MarkKind | None
) -> None:
    (said,) = talk(
        f"{SAID}一股{price}，手续费{fee}",
        cells=MSFT | {"price": price, "fee": fee},
        ledger=demo_ledger_with_euro_rates(),
    )

    card = card_of(said)
    assert (card.quote, card.fee_asset) == (quote, fee_asset), line
    found = fee_money_mark(said)
    assert (found[0] if found is not None else None) is mark, (line, found)


@pytest.mark.parametrize(("line", "price", "quote"), [(4, "410美元", "USD"), (5, "410", EMPTY)])
def test_lines_4_and_5_no_fee_is_0_in_the_trade_s_money_as_before(
    line: int, price: str, quote: str | None
) -> None:
    (said,) = talk(
        f"{SAID}一股{price}，没有手续费",
        cells=MSFT | {"price": price},
        ledger=demo_ledger_with_euro_rates(),
    )

    card = card_of(said)
    assert (card.quote, card.fee, card.fee_asset) == (quote, Decimal(0), quote), line
    found = fee_money_mark(said)
    assert (found[0] if found is not None else None) is (MarkKind.INFERRED if quote else None)


def test_line_9_a_vague_fee_beside_usdt_said_is_usdt() -> None:
    (said,) = talk(
        "2026年11月24号10点在OKX买了0.1个BTC，一共6000 USDT，手续费1刀",
        cells={
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.1个BTC",
            "total": "6000 USDT",
            "fee": "1刀",
            "time": "2026年11月24号10点",
            "platform": "OKX",
        },
        ledger=demo_ledger_with_euro_rates(),
    )

    card = card_of(said)
    assert (card.quote, card.fee_asset) == ("USDT", "USDT")
    assert fee_money_mark(said) is None


# --- lines 10 to 13c: the fee's money is no longer guessed apart from the trade's --------------


def test_line_10_no_money_said_for_the_price_leaves_the_fee_s_money_to_the_user() -> None:
    ledger = demo_ledger_with_euro_rates()
    (said,) = talk(
        f"{SAID}一股410，手续费1美金", cells=MSFT | {"price": "410", "fee": "1美金"}, ledger=ledger
    )

    left_for_the_user(said, "美金")
    assert card_of(said).quote is None
    # Nothing is guessed, so the ledger's last MSFT trade is not looked up.
    assert "list_trades" not in ledger.calls


def test_line_11_paid_in_euros_leaves_the_fee_s_money_to_the_user() -> None:
    (said,) = talk(
        "2026年11月24号10点在IBKR花了410欧元买了1股MSFT，手续费1美金",
        cells=MSFT | {"total": "410欧元", "fee": "1美金"},
        ledger=demo_ledger_with_euro_rates(),
    )

    left_for_the_user(said, "美金")
    assert card_of(said).quote == "EUR"


def test_line_12_a_ledger_that_takes_no_cards_asks_the_money_used_then_guesses_the_fee_as_it() -> (
    None
):
    first, second = talk(
        f"{SAID}一股410，手续费1美金",
        "美元",
        cells=MSFT | {"price": "410", "fee": "1美金"},
        ledger=demo_ledger_with_euro(),
        answers=[copied("美元")],
    )

    assert first.reply.startswith("[Trade 1 of 1: pricing currency]"), first.reply
    card = card_of(second)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assert fee_money_mark(second) == (
        MarkKind.INFERRED,
        "assumed from the last MSFT trade in the ledger (t-10, 2026-11-12), which used USD",
    )
    assert f"{GUESSED_FEE} USD, the currency of the last MSFT trade in the ledger." in second.reply


def test_line_12_with_ko_the_fee_s_money_guessed_alone_is_ko_s_own_currency() -> None:
    first, second = talk(
        "今天15:30买了1股KO，一股70，手续费1美金",
        "美元",
        cells={"side": "buy", "coin": "KO", "quantity": "1股", "time": "今天15:30"}
        | {"price": "70", "fee": "1美金"},
        ledger=own.ledger(cards=False),
        answers=[copied("美元")],
        now=own.NOW,
        zone=own.ZONE,
    )

    assert first.reply.startswith("[Trade 1 of 1: pricing currency]"), first.reply
    assert (card_of(second).quote, card_of(second).fee_asset) == ("USD", "USD")
    assert (
        f"{GUESSED_FEE} USD, KO's own currency in the ledger (its last trade used EUR)."
        in second.reply
    )


def test_line_12_a_last_trade_in_another_money_than_the_one_answered_asks_the_fee_s() -> None:
    # The last TUS trade used USDT; the money used is answered as USD, so "美金" for the fee is
    # not taken as USDT: the fee's money is asked (21B, decision point 3).
    book = FakeLedger(
        assets=(*own.ASSETS, own._held("TUS", AssetKind.STOCK, None)),
        trades=(*own.TRADES, ("t-tus", own._bought("TUS", "USDT", (2026, 11, 20, 9, 0)))),
        prices={},
        takes_unfinished=False,
    )
    _, second = talk(
        "今天15:30买了1股TUS，一股70，手续费1美金",
        "美元",
        cells={"side": "buy", "coin": "TUS", "quantity": "1股", "time": "今天15:30"}
        | {"price": "70", "fee": "1美金"},
        ledger=book,
        answers=[copied("美元")],
        now=own.NOW,
        zone=own.ZONE,
    )

    assert second.recorded is not None and second.recorded.ending is RecordEnding.ASKING
    assert second.reply.startswith("[Trade 1 of 1: fee asset]"), second.reply
    assert second.sent is None


def test_line_13_the_record_page_asks_the_money_used_then_the_fee_s() -> None:
    words = f"{SAID}一股410，手续费1美金"
    model = RoutedModel(
        screen=[screened(("spot_trade", words[:6]))],
        extraction=[table(row(**(MSFT | {"price": "410", "fee": "1美金"})))],
        answers=[copied("美元")],
    )
    assets = table_of(demo_ledger_with_euro().list_assets())
    assert assets is not None

    first = recording.start(words, model, now=INVENTED_NOW, zone=INVENTED_ZONE, assets=assets)
    second = recording.answer(first, "美元", model)

    assert first.question is not None and isinstance(first.question.asked, AskCell)
    assert first.question.asked.cell is Cell.QUOTE
    assert second.question is not None and isinstance(second.question.asked, AskCell)
    assert second.question.asked.cell is Cell.FEE_COIN


def _own_book() -> FakeLedger:
    assets = (
        *own.ASSETS,
        own._held("ORCL", AssetKind.STOCK, None),
        own._held("TWO", AssetKind.STOCK, None),
    )
    trades = (
        *own.TRADES,
        ("t-two-a", own._bought("TWO", "USDT", (2026, 11, 20, 9, 0))),
        ("t-two-b", own._bought("TWO", "USD", (2026, 11, 20, 10, 0))),
    )
    return FakeLedger(assets=assets, trades=trades, prices={}, takes_unfinished=True)


@pytest.mark.parametrize(
    ("line", "coin", "price"),
    [
        ("13a, no trade of the asset", "ORCL", "410"),
        ("13b, KO last bought in EUR, itself in USD", "KO", "70"),
        ("13c, two moneys on the last day", "TWO", "410"),
    ],
)
def test_lines_13a_to_13c_the_fee_s_money_is_left_to_the_user_whatever_the_last_trade(
    line: str, coin: str, price: str
) -> None:
    said = own.talk(
        f"今天15:30买了1股{coin}，一股{price}，手续费1美金",
        {"side": "buy", "coin": coin, "quantity": "1股", "time": "今天15:30"}
        | {"price": price, "fee": "1美金"},
        _own_book(),
    )

    left_for_the_user(said, "美金")
    assert card_of(said).quote is None, line
