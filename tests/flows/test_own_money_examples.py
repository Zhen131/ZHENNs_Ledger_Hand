"""这个文件测用户说「美金」「刀」这类含糊的钱字时，助手怎么定币种。
资产上一笔买卖的钱不是 USDT 也不是美元时，含糊的字按资产在账本里的自有币种算。
自有币种得是 USDT 或美元，账本还要能用它标价；算出来的标程序假定，别的情况照旧。
每条 `test_b1` 到 `test_b14` 对应示例表里的一行，另有一条把各种搭配逐个走一遍。
假模型代替真模型；「现在」是 2026-11-27 18:00 布达佩斯时间；句子和数字都是编的。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.card_record import Doubt
from ledger_hand.core.ledger_records import (
    Asset,
    AssetKind,
    Pricing,
    TradeFacts,
    TradeFilter,
    TradeList,
)
from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.core.trade import Side
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import LedgerError, LedgerErrorKind, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table

ZONE = "Europe/Budapest"
_BUDAPEST = ZoneInfo(ZONE)
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=_BUDAPEST)
RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
GUESS = "This is a guess"
OWN = "own currency"
ASKS_QUOTE = "[Trade 1 of 1: pricing currency]"


def _money(code: str, pricing: Pricing = Pricing.CAN_PRICE) -> Asset:
    """这个函数造出一种现金资产，代码是 `code`；默认能给买卖标价。"""
    return Asset(
        id=f"asset-{code.lower()}", code=code, name=code, kind=AssetKind.CASH, pricing=pricing
    )


def _held(code: str, kind: AssetKind, own: str | None) -> Asset:
    """这个函数造出一个币或股票资产，不能给买卖标价，自有币种是 `own`（可以没有）。"""
    return Asset(
        id=f"asset-{code.lower()}",
        code=code,
        name=code,
        kind=kind,
        pricing=Pricing.CANNOT_PRICE,
        price_currency=own,
    )


def _bought(
    asset: str, quote: str, when: tuple[int, int, int, int, int], rate: str | None = None
) -> TradeFacts:
    """这个函数造出一笔买入：数量 1、成交价 60、成交金额 60、手续费 0，币种是 `quote`。
    `when` 是年月日时分，`rate` 是这笔的汇率（可以没有）。
    """
    return TradeFacts(
        occurred=datetime(*when, tzinfo=_BUDAPEST),
        side=Side.BUY,
        asset=asset,
        quantity=Decimal(1),
        price=Decimal(60),
        total=Decimal(60),
        quote=quote,
        fee=Decimal(0),
        fee_asset=quote,
        platform="",
        note="",
        raw_text=None,
        zone=ZONE,
        date_only=False,
        cost_rate=Decimal(rate) if rate is not None else None,
    )


ASSETS = (
    _money("USDT"),
    _money("USD"),
    _money("EUR"),
    _held("KO", AssetKind.STOCK, "USD"),
    _held("SOL", AssetKind.CRYPTO, "USDT"),
    _held("INTC", AssetKind.STOCK, "USD"),
    _held("PEP", AssetKind.STOCK, "USD"),
    _held("DOT", AssetKind.CRYPTO, "EUR"),
    _held("ADA", AssetKind.CRYPTO, None),
    _held("NVDA", AssetKind.STOCK, "USD"),
    _held("AAPL", AssetKind.STOCK, "USD"),
)
KO_EUR = ("t-ko", _bought("KO", "EUR", (2026, 11, 20, 16, 0), rate="1.08"))
TRADES = (
    KO_EUR,
    ("t-sol", _bought("SOL", "EUR", (2026, 11, 20, 10, 0), rate="1.05")),
    ("t-intc", _bought("INTC", "USD", (2026, 11, 20, 16, 0))),
    ("t-dot", _bought("DOT", "EUR", (2026, 11, 20, 10, 0))),
    ("t-ada", _bought("ADA", "EUR", (2026, 11, 20, 10, 0))),
    ("t-nvda-eur", _bought("NVDA", "EUR", (2026, 11, 20, 10, 0), rate="1.08")),
    ("t-nvda-usd", _bought("NVDA", "USD", (2026, 11, 20, 16, 0))),
    ("t-aapl", _bought("AAPL", "EUR", (2026, 11, 20, 16, 0), rate="1.08")),
)


def ledger(
    *, cards: bool = True, assets: Sequence[Asset] = ASSETS, trades: Sequence = TRADES
) -> FakeLedger:
    """这个函数造一本没有市场价的假账本；`cards` 为假时账本不收卡。"""
    return FakeLedger(assets=assets, trades=trades, prices={}, takes_unfinished=cards)


def talk(said: str, cells: dict[str, str], book: FakeLedger | None = None) -> Said:
    """这个函数对账本说一句话，假模型照 `cells` 抄成一笔买卖，返回这次的结果。"""
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[:6]))],
        extraction=[table(row(**cells))],
    )
    return say(
        AssistantChat(),
        said,
        model=model,
        ledger=book if book is not None else ledger(),
        now=NOW,
        zone=ZONE,
        max_steps=6,
    )


def sent(said: Said):
    """这个函数确认这次送出了 1 笔，返回那张卡。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    (card,) = said.recorded.trades
    return card


def mark_on(said: Said, field: Field):
    """这个函数取送出的那笔在 `field` 这一格上的标记；没有标记就返回空。"""
    assert said.recorded is not None
    return said.recorded.marked[0].marks.on(field)


def assumed_from_own(said: Said, field: Field, own: str, asset: str, last: str) -> None:
    """这个函数确认 `field` 格标了程序假定。
    理由写着 `asset` 的自有币种是 `own`，也写着它上一笔用的是 `last`、不是 USDT 或 USD。
    """
    mark = mark_on(said, field)
    assert mark is not None and mark.kind is MarkKind.INFERRED, mark
    assert f"{asset}'s own currency in the ledger, {own}" in (mark.reason or "")
    assert f"used {last}, not USDT or USD" in (mark.reason or "")


def asked_quote(said: Said) -> None:
    """这个函数确认助手没有送出，而是追问了标价币种。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING, said.reply
    assert said.reply.startswith(ASKS_QUOTE), said.reply
    assert said.sent is None


def money_left_empty_for(said: Said, doubt: Doubt) -> None:
    """这个函数确认已送出，但成交币种留空，并标了可疑，原因是 `doubt` 这一种。
    回话里没有「自有币种」那句话。
    """
    card = sent(said)
    assert card.quote is None
    mark = mark_on(said, Field.QUOTE_ASSET_ID)
    assert mark is not None and mark.kind is MarkKind.SUSPICIOUS
    assert Doubt.of(mark.reason or "") is doubt
    assert OWN not in said.reply


KO = {"side": "buy", "coin": "KO", "quantity": "3股", "time": "今天15:30"}


def test_b1_meijin_after_a_euro_trade_is_the_shares_own_dollars() -> None:
    """KO 上一笔用的是欧元，用户说买 3 股 KO、一股 70 美金。
    币种应该按 KO 的自有币种 USD 算，标程序假定，理由写着上一笔用了 EUR。
    回话里有「This is a guess」和「自有币种」两处说明。
    """
    said = talk("今天15:30买了3股KO，一股70美金，手续费0", KO | {"price": "70美金", "fee": "0"})

    card = sent(said)
    assert (card.quote, card.price) == ("USD", Decimal(70))
    assumed_from_own(said, Field.QUOTE_ASSET_ID, "USD", "KO", "EUR")
    assert GUESS in said.reply and OWN in said.reply
    assert "its last trade used EUR" in said.reply


def test_b2_paid_in_euros_the_price_said_in_meijin_is_the_shares_own_dollars() -> None:
    """花 210 欧元买 3 股 KO，一股 70 美金，换汇费 0.3 欧元。
    币种是 EUR、成交金额 210；美金按 KO 的自有币种 USD 算，汇率是 3×70÷210=1。
    汇率那一格标程序假定，回话里有自有币种和假定的说明。
    """
    said = talk(
        "今天15:30花了210欧元买了3股KO，一股70美金，换汇费0.3欧元",
        KO | {"price": "70美金", "total": "210欧元", "fee": "0.3欧元"},
    )

    card = sent(said)
    assert (card.quote, card.total, card.cost_rate) == ("EUR", Decimal(210), Decimal(1))
    rate = mark_on(said, Field.COST_RATE)
    assert rate is not None and rate.kind is MarkKind.INFERRED
    assert "KO's own currency in the ledger, USD" in (rate.reason or "")
    assert OWN in said.reply and GUESS in said.reply


def test_b3_a_coin_whose_own_currency_is_usdt() -> None:
    """SOL 上一笔用的是欧元，自有币种是 USDT，用户说买 10 个 SOL、成交价 150 刀。
    币种应该按 USDT 算，标程序假定，理由写着 SOL 的自有币种和上一笔用了 EUR。
    """
    said = talk(
        "今天10点买了10个SOL，价格150刀，手续费0",
        {"side": "buy", "coin": "SOL", "quantity": "10个SOL", "time": "今天10点"}
        | {"price": "150刀", "fee": "0"},
    )

    card = sent(said)
    assert card.quote == "USDT"
    assumed_from_own(said, Field.QUOTE_ASSET_ID, "USDT", "SOL", "EUR")


def test_b4_the_fee_follows_the_same_rule() -> None:
    """买 3 股 KO、一股 70 美金、手续费 1 刀。
    成交价币种和手续费币种都应该按 KO 的自有币种 USD 算，两格都标程序假定。
    回话里有一句说成交价和手续费都按 USD 算。
    """
    said = talk("今天15:30买了3股KO，一股70美金，手续费1刀", KO | {"price": "70美金", "fee": "1刀"})

    card = sent(said)
    assert (card.quote, card.fee_asset) == ("USD", "USD")
    assumed_from_own(said, Field.QUOTE_ASSET_ID, "USD", "KO", "EUR")
    assumed_from_own(said, Field.FEE_ASSET_ID, "USD", "KO", "EUR")
    assert "priced in USD and its fee is taken in USD, KO's own currency" in said.reply


def test_b5_a_last_trade_in_dollars_is_followed_as_before() -> None:
    """INTC 上一笔用的是美元，用户说买 3 股 INTC、一股 30 美金。
    币种应该照上一笔按 USD 算，标程序假定，理由写着上一笔是 `t-intc`、2026-11-20。
    回话里有「This is a guess」，没有「自有币种」。
    """
    said = talk(
        "今天15:30买了3股INTC，一股30美金，手续费0",
        {"side": "buy", "coin": "INTC", "quantity": "3股", "time": "今天15:30"}
        | {"price": "30美金", "fee": "0"},
    )

    card = sent(said)
    assert card.quote == "USD"
    mark = mark_on(said, Field.QUOTE_ASSET_ID)
    assert mark is not None and mark.kind is MarkKind.INFERRED
    assert (
        mark.reason
        == "assumed from the last INTC trade in the ledger (t-intc, 2026-11-20), which used USD"
    )
    assert OWN not in said.reply and GUESS in said.reply


def test_b6_a_share_never_traded_is_asked_as_before() -> None:
    """PEP 在账本里没有买卖，用户说买 1 股 PEP、一股 150 美金。
    应该像以前一样追问标价币种，不送出。
    """
    said = talk(
        "今天15:30买了1股PEP，一股150美金，手续费0",
        {"side": "buy", "coin": "PEP", "quantity": "1股", "time": "今天15:30"}
        | {"price": "150美金", "fee": "0"},
    )

    asked_quote(said)


def test_b7_an_own_currency_in_euros_is_not_taken() -> None:
    """DOT 的自有币种是欧元，不是 USDT 或美元，用户说买 2 个 DOT、成交价 5 美金。
    不采用自有币种：成交币种留空，标可疑，原因是上一笔用了别的钱。
    """
    said = talk(
        "今天10点买了2个DOT，价格5美金，手续费0",
        {"side": "buy", "coin": "DOT", "quantity": "2个DOT", "time": "今天10点"}
        | {"price": "5美金", "fee": "0"},
    )

    money_left_empty_for(said, Doubt.MONEY_OTHER_USED)


def test_b8_no_own_currency_named_is_as_before() -> None:
    """ADA 没有写自有币种，用户说买 100 个 ADA、成交价 0.5 刀。
    照以前办：成交币种留空，标可疑，原因是上一笔用了别的钱。
    """
    said = talk(
        "今天10点买了100个ADA，价格0.5刀，手续费0",
        {"side": "buy", "coin": "ADA", "quantity": "100个ADA", "time": "今天10点"}
        | {"price": "0.5刀", "fee": "0"},
    )

    money_left_empty_for(said, Doubt.MONEY_OTHER_USED)


def test_b9_two_moneys_on_the_last_day_is_as_before() -> None:
    """NVDA 最近买卖的那一天，既用过欧元也用过美元，用户说买 1 股 NVDA、一股 180 美金。
    照以前办：成交币种留空，标可疑，原因是那一天用了两种钱。
    """
    said = talk(
        "今天15:30买了1股NVDA，一股180美金，手续费0",
        {"side": "buy", "coin": "NVDA", "quantity": "1股", "time": "今天15:30"}
        | {"price": "180美金", "fee": "0"},
    )

    money_left_empty_for(said, Doubt.MONEY_TWO_USED)


def test_b10_dollars_said_are_no_guess() -> None:
    """用户明说「70美元」时，币种就是 USD，不是假定：币种格没有标记。
    回话里既没有「This is a guess」，也没有「自有币种」。
    """
    said = talk("今天15:30买了3股KO，一股70美元，手续费0", KO | {"price": "70美元", "fee": "0"})

    card = sent(said)
    assert card.quote == "USD"
    assert mark_on(said, Field.QUOTE_ASSET_ID) is None
    assert OWN not in said.reply and GUESS not in said.reply


def test_b11_usdt_said_stays_usdt() -> None:
    """用户明说「70 USDT」时，币种仍是 USDT，币种格没有标记。
    回话里既没有「This is a guess」，也没有「自有币种」。
    """
    said = talk("今天15:30买了3股KO，一股70 USDT，手续费0", KO | {"price": "70 USDT", "fee": "0"})

    # 照用户说的按 USDT 提议。账本自己可能会退回这笔，这里不管。
    assert said.recorded is not None
    (card,) = said.recorded.trades
    assert card.quote == "USDT"
    assert mark_on(said, Field.QUOTE_ASSET_ID) is None
    assert OWN not in said.reply and GUESS not in said.reply


def test_b12_a_ledger_that_takes_no_cards_is_guessed_the_same() -> None:
    """账本不收卡时，同样的 KO 买入（一股 70 美金）也按自有币种 USD 算，标程序假定。
    送出走的是送买卖的提议（`propose_add`），回话里有「自有币种」的说明。
    """
    book = ledger(cards=False)
    said = talk(
        "今天15:30买了3股KO，一股70美金，手续费0", KO | {"price": "70美金", "fee": "0"}, book
    )

    card = sent(said)
    assert card.quote == "USD"
    assumed_from_own(said, Field.QUOTE_ASSET_ID, "USD", "KO", "EUR")
    assert "propose_add" in book.calls and OWN in said.reply


def test_b13_an_own_currency_the_ledger_cannot_price_in_is_not_taken() -> None:
    """账本里 USD 不能给买卖标价时，KO 的自有币种 USD 不采用。
    成交币种留空，标可疑，原因是上一笔用了别的钱；币种也没有被定成 USDT。
    """
    assets = tuple(
        dataclasses.replace(one, pricing=Pricing.CANNOT_PRICE) if one.code == "USD" else one
        for one in ASSETS
    )
    said = talk(
        "今天15:30买了3股KO，一股70美金，手续费0",
        KO | {"price": "70美金", "fee": "0"},
        ledger(assets=assets),
    )

    money_left_empty_for(said, Doubt.MONEY_OTHER_USED)
    assert sent(said).quote != "USDT"


def test_b14_the_old_e4_sentence() -> None:
    """花 210 欧元买 1 股 AAPL，一股 230 美金，换汇费 0.3 欧元。
    币种是 EUR、成交金额 210；汇率那一格标程序假定，理由写着 AAPL 的自有币种是 USD。
    """
    said = talk(
        "今天15:30花了210欧元买了1股AAPL，一股230美金，换汇费0.3欧元",
        {"side": "buy", "coin": "AAPL", "quantity": "1股", "time": "今天15:30"}
        | {"price": "230美金", "total": "210欧元", "fee": "0.3欧元"},
    )

    card = sent(said)
    assert (card.quote, card.total) == ("EUR", Decimal(210))
    rate = mark_on(said, Field.COST_RATE)
    assert rate is not None and rate.kind is MarkKind.INFERRED
    assert "AAPL's own currency in the ledger, USD" in (rate.reason or "")


# --- 上一笔用的钱和资产自有币种的每一种搭配 ----------------------------


class _FailingTrades(FakeLedger):
    """这个类是一本假账本：查买卖时一律报错，说够不着。"""

    def list_trades(self, conditions: TradeFilter) -> TradeList:
        raise LedgerError(LedgerErrorKind.UNREACHABLE, "UNREACHABLE", "not reached")


LASTS = ("USDT", "USD", "EUR", "none", "two", "failed")
OWNS = ("USDT", "USD", "EUR", None, "USD not pricing")


def _book(last: str, own: str | None) -> FakeLedger:
    """这个函数造一本账本：资产 XYZ 的自有币种是 `own`，上一笔买卖的情形是 `last`。
    `last` 可以是某种币种、没有买卖、同一天用了两种，或查买卖时报错。
    """
    code = own.split()[0] if own is not None else None
    assets: list[Asset] = [
        _money("USDT"),
        _money("USD", Pricing.CANNOT_PRICE if own == "USD not pricing" else Pricing.CAN_PRICE),
        _money("EUR"),
        _held("XYZ", AssetKind.CRYPTO, code),
    ]
    trades: list[tuple[str, TradeFacts]] = []
    if last in ("USDT", "USD", "EUR"):
        trades.append(("t-xyz", _bought("XYZ", last, (2026, 11, 20, 10, 0))))
    elif last == "two":
        trades.append(("t-xyz-a", _bought("XYZ", "USDT", (2026, 11, 20, 9, 0))))
        trades.append(("t-xyz-b", _bought("XYZ", "USD", (2026, 11, 20, 10, 0))))
    if last == "failed":
        return _FailingTrades(assets=assets, trades=(), prices={}, takes_unfinished=True)
    return FakeLedger(assets=assets, trades=trades, prices={}, takes_unfinished=True)


def _expected(last: str, own: str | None) -> str | None:
    """这个函数按规矩给出「刀」该定成的币种；返回空，就是什么也不定。"""
    if last in ("USDT", "USD"):
        return last if not (last == "USD" and own == "USD not pricing") else None
    if last == "EUR" and own in ("USDT", "USD"):
        return own
    return None


@pytest.mark.parametrize("own", OWNS)
@pytest.mark.parametrize("last", LASTS)
def test_only_a_last_trade_in_another_money_looks_at_the_assets_own(
    last: str, own: str | None
) -> None:
    """XYZ 上一笔的情形（6 种）和它的自有币种（5 种），每种搭配各说一句「价格5刀」。
    上一笔用的是 USDT 或 USD，或上一笔是 EUR 而自有币种是 USDT 或 USD，才定出币种。
    其余都不定；USD 在账本里不能标价时，不管上一笔是 USD 还是 EUR，都不定成 USD。
    """
    said = talk(
        "今天10点买了1个XYZ，价格5刀，手续费0",
        {"side": "buy", "coin": "XYZ", "quantity": "1个XYZ", "time": "今天10点"}
        | {"price": "5刀", "fee": "0"},
        _book(last, own),
    )

    expected = _expected(last, own)
    assert said.recorded is not None
    trades = said.recorded.progress.trades
    record = trades[0].record if trades and trades[0].record is not None else None
    record = record if record is not None else (trades[0].card if trades else None)
    source = record.inferred_from if record is not None else None
    if expected is None:
        assert source is None, (last, own, said.reply)
        assert OWN not in said.reply
        return
    assert source is not None, (last, own, said.reply)
    assert source.guessed == expected
    assert record is not None and record.quote == expected
    assert (source.own_money is not None) == (last == "EUR")
    # USDT 和美元永远不互相代替。
    assert expected in ("USDT", "USD")
    if last in ("USDT", "USD"):
        assert expected == last
