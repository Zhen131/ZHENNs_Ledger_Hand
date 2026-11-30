"""这个文件测手续费用哪种钱怎么填上卡片，每条测试对应例表的一行。
手续费写明了钱就按写的，和成交价的钱不同时标可疑。
只写「1」时币种留空；写「0」或说没有手续费时，跟成交价的钱。
写含糊词（「美金」「刀」）而买卖的钱已定为 USDT 或美元，就跟它，有的标为推断。
买卖的钱没定为 USDT 或美元时（只写数字，或用欧元），手续费币种不跟它。
这时账本收没填完的卡，就把手续费币种留空、标为可疑。
不收，就先追问成交价币种，再定手续费币种（例如照 MSFT 上一笔推断），定不下来再追问。
用的是带欧元的演示账本和另一个文件里的账本，假模型，句子和数字都是编的。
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
    """这个函数让用户依次说几句话，返回每一句的回应；抽取结果的格子、账本、现在的时刻由调用方给。"""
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
    """这个函数检查回应已经发出一张卡，并返回这张卡。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    (card,) = said.recorded.trades
    return card


def fee_money_mark(said: Said) -> tuple[MarkKind, str | None] | None:
    """这个函数取出手续费币种那一格的标记，返回种类和理由，没有标记就返回 `None`。"""
    assert said.recorded is not None
    mark = said.recorded.marked[0].marks.on(Field.FEE_ASSET_ID)
    return None if mark is None else (mark.kind, mark.reason)


def left_for_the_user(said: Said, word: str) -> None:
    """这个函数检查手续费币种是留给用户的。
    卡上手续费是 1，币种为空，币种那一格只有一个可疑标记，理由写明用户说的词。
    回复里没有推断的说法，有一句提到手续费的钱。
    """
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


# --- 第 1 到 9 行：和以前一样 -----------------------------------------------------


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
    """买 1 股 MSFT，参数是例表的第 1、2、3、6、7、8 行，结果和以前一样。
    手续费 USDT 配成交价 USD 标可疑，同钱不标。
    手续费只写「1」时币种留空，写「0」时是 USD，两处都写「美金」时标为推断。
    """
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
    """用户说「没有手续费」，成交价写「410美元」或只写「410」。
    手续费应该是 0，币种跟买卖自己的钱。前一种标为推断，后一种没有钱，币种为空、不标。
    """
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
    """买 0.1 BTC，一共 6000 USDT，手续费写「1刀」。
    应该发出，成交价币种和手续费币种都是 USDT，手续费币种没有标记。
    """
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


# --- 第 10 到 13c 行：手续费的钱不再另外推断 -----------------------------------


def test_line_10_no_money_said_for_the_price_leaves_the_fee_s_money_to_the_user() -> None:
    """成交价只写「410」没写钱，手续费写「1美金」。
    手续费币种应该留给用户，成交价币种也为空，不去查账本里 MSFT 的上一笔。
    """
    ledger = demo_ledger_with_euro_rates()
    (said,) = talk(
        f"{SAID}一股410，手续费1美金", cells=MSFT | {"price": "410", "fee": "1美金"}, ledger=ledger
    )

    left_for_the_user(said, "美金")
    assert card_of(said).quote is None
    # 没有推断，所以不去查账本里 MSFT 的上一笔。
    assert "list_trades" not in ledger.calls


def test_line_11_paid_in_euros_leaves_the_fee_s_money_to_the_user() -> None:
    """花了 410 欧元买 1 股 MSFT，手续费写「1美金」。
    手续费币种应该留给用户，成交价币种是 EUR。
    """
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
    """账本不收没填完的卡，成交价只写「410」，手续费写「1美金」。
    应该先追问成交价币种。用户答「美元」后发出，成交价和手续费币种都是 USD。
    手续费币种标为推断，理由是照账本里 MSFT 上一笔（t-10，2026-11-12）的 USD。
    """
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
    """同样账本不收没填完的卡，买 KO，成交价只写「70」，手续费写「1美金」。
    先追问成交价币种，答「美元」后手续费币种也是 USD。
    回复说明这是 KO 在账本里自己的币种（它上一笔用的是 EUR）。
    """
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
    """TUS 在账本里上一笔用的是 USDT，用户答成交价币种是「美元」。
    手续费的「美金」不能当成 USDT，应该追问手续费用哪种钱，不发出。
    """
    # TUS 的上一笔用的是 USDT，而用户答的成交价币种是 USD。
    # 所以手续费的「美金」不当成 USDT，改为追问手续费用哪种钱。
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
    """Record 页的记录流程处理同样的话：成交价没写钱，手续费写「1美金」。
    应该先问成交价币种，答「美元」后接着问手续费币种。
    """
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
    """这个函数造一本带 ORCL 和 TWO 两个股票的账本：TWO 最近一天先用 USDT、后用 USD 买过。"""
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
    """三种账本情形：这个资产没有过买卖、KO 上一笔用 EUR 而它自己用 USD、
    最近一天里用了两种钱。成交价只写数字，手续费写「1美金」。
    三种都应该把手续费币种留给用户，成交价币种也为空。
    """
    said = own.talk(
        f"今天15:30买了1股{coin}，一股{price}，手续费1美金",
        {"side": "buy", "coin": coin, "quantity": "1股", "time": "今天15:30"}
        | {"price": price, "fee": "1美金"},
        _own_book(),
    )

    left_for_the_user(said, "美金")
    assert card_of(said).quote is None, line
