"""这个文件测一笔买卖用一种钱付，账本给这个资产定价却用另一种钱时，助手怎么送。
测试按定规矩时示例表的行编号 E1 到 E25，有的行多试几种说法；账本用 `paid_apart_books` 造。
E1 和 E3 另对带欧元的演示账本再说一遍。
规矩：成交金额的钱和资产定价的钱不同，而且这一对不是 USDT 和美元。
这种买卖，就按成交金额的钱送出。
这时成交价是成交金额除以数量，汇率按用户用定价币种说的成交价算。
规矩管不到的情形，照原来的做法。
假模型代替真模型；句子、回话和数字都是编的。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from decimal import Decimal

from ledger_hand.core.cost_rate import rate_of
from ledger_hand.core.marks import MarkKind
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import LeftOut, RecordEnding
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows import paid_apart_books as books
from tests.flows.scripted_flow import copied, row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
NO_FX_FEE = "without any FX fee"
GUESS = "This is a guess"
NO_REFERENCE = "was not compared with one"

KO = {"side": "buy", "coin": "KO", "quantity": "2股", "time": "今天15:30"}
E1 = "今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元"
E1_ROW = KO | {"price": "69.5美元", "total": "128欧元", "fee": "0.19欧元"}
E3 = "今天15:30花了128欧元买了2股KO，一股69.5美金，换汇费0.19欧元"
E3_ROW = KO | {"price": "69.5美金", "total": "128欧元", "fee": "0.19欧元"}
E16 = "今天15:30花了128欧元买了2股KO，换汇费0.19欧元"
E16_ROW = KO | {"total": "128欧元", "fee": "0.19欧元"}
E17 = "今天15:30花了128欧元买了2股KO，一股64欧元，也就是69.5美元，换汇费0.19欧"
PEP = {"side": "buy", "coin": "PEP", "quantity": "1股", "total": "160美元", "fee": "0"}


def talk(
    *said: str,
    rows: Sequence[dict[str, str]],
    ledger: FakeLedger,
    answers: Sequence[str] = (),
) -> list[Said]:
    """这个函数在同一个聊天里依次说 `said` 里的每一句，返回每一句的结果。
    假模型照 `rows` 抄成买卖；用户的回答由 `answers` 给，模型照抄。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[0][:6]))],
        extraction=[table(*(row(**cells) for cells in rows))],
        answers=list(answers),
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
    return seen


def one(said: str, cells: dict[str, str], ledger: FakeLedger) -> Said:
    """这个函数对账本说一句话，假模型照 `cells` 抄成一笔，返回这一句的结果。"""
    (result,) = talk(said, rows=[cells], ledger=ledger)
    return result


def sent(said: Said) -> tuple[TradeCard, ...]:
    """这个函数确认这次送出了买卖，返回送出的卡。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    return said.recorded.trades


def turned_down_whole(said: Said) -> tuple[TradeCard, ...]:
    """这个函数确认送出的卡被账本整张退回，错误码是 `TOTAL_VALUE_MISMATCH`，返回那些卡。
    这个错误码说三个数对不上，账本的话里也可能接着别的毛病，例如钱对不上。
    """
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.LEDGER_REFUSED, said.reply
    assert [check.code for check in recorded.checks] == ["TOTAL_VALUE_MISMATCH"]
    return recorded.trades


def mark_on(card: TradeCard, field: str) -> tuple[str, str | None] | None:
    """这个函数取卡上 `field` 这一格的标记种类和理由；没有标记就返回空。"""
    found = [(mark.kind, mark.reason) for mark in card.marks if mark.field == field]
    return found[0] if found else None


def asked(said: Said, label: str) -> None:
    """这个函数确认助手没有送出，而是追问，回话以 `label` 开头。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.ASKING, said.reply
    assert said.reply.startswith(label), said.reply
    assert said.sent is None


def nothing_paid_apart(said: Said) -> None:
    """这个函数确认没有按这条规矩送：任何一笔都没有汇率，回话里也没有换汇费的话。"""
    assert said.recorded is not None
    assert all(card.cost_rate is None for card in said.recorded.trades)
    assert all(marked.rate is None for marked in said.recorded.marked)
    assert NO_FX_FEE not in said.reply


def like_e1(card: TradeCard, fee: str = "0.19") -> None:
    """这个函数确认这张卡和 E1 说的一样：用 EUR 买 2 股 KO，成交价 64，成交金额 128。
    手续费是 `fee`，汇率是 1.0859375，成交价和汇率都标算出来的，成交金额没有标记。
    """
    assert (card.asset, card.quote, card.fee_asset) == ("KO", "EUR", "EUR")
    assert (card.quantity, card.price, card.total) == (Decimal(2), Decimal(64), Decimal(128))
    assert card.fee == Decimal(fee)
    assert card.cost_rate == Decimal("1.0859375")
    assert mark_on(card, "price") == (
        MarkKind.COMPUTED.value,
        "worked out as total ÷ quantity, in EUR",
    )
    kind, reason = mark_on(card, "costRate") or ("", "")
    assert kind == MarkKind.COMPUTED.value
    assert reason is not None and "69.5 USD" in reason
    assert mark_on(card, "totalValue") is None


# --- E1 到 E3：送出，汇率算出来 ----------------------------------------------


def test_e1_euros_for_shares_priced_in_dollars_are_sent_with_the_rate() -> None:
    """花 128 欧元买 2 股 KO，一股 69.5 美元，换汇费 0.19 欧元，应该按欧元送出。
    成交价 64，汇率 1.0859375；回话说欧元那笔钱只算买股票的钱、不含换汇费，没有「这是假定」。
    汇率的参照是 AAPL 那笔欧元买卖的 1.0859，差不多，所以不说离参照远。
    """
    said = one(E1, E1_ROW, books.jia())

    (card,) = sent(said)
    like_e1(card)
    assert NO_FX_FEE in said.reply
    assert GUESS not in said.reply
    # 参照的是 AAPL 那笔欧元买卖的 1.0859，差不到 10%。
    assert NO_REFERENCE not in said.reply and "is far from" not in said.reply
    assert said.recorded is not None
    (marked,) = said.recorded.marked
    assert marked.rate is not None and marked.rate.reference is not None
    assert (marked.rate.reference.rate, marked.rate.reference.asset) == (Decimal("1.0859"), "AAPL")


def test_e2_a_price_that_does_not_divide_evenly_is_rounded_and_the_rate_is_one_point_086() -> None:
    """花 100 欧元买 3 股 KO，一股 36.2 美元，手续费 0。成交价除不尽。
    成交价应该是 33.33333333，数量乘成交价和 100 相差不超过 0.01；汇率是 1.086。
    """
    said = one(
        "今天15:30花了100欧元买了3股KO，一股36.2美元，手续费0",
        KO | {"quantity": "3股", "price": "36.2美元", "total": "100欧元", "fee": "0"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.price, card.total, card.quote) == (Decimal("33.33333333"), Decimal(100), "EUR")
    assert abs(card.quantity * card.price - card.total) <= Decimal("0.01")  # type: ignore[operator]
    assert (card.fee, card.fee_asset) == (Decimal(0), "EUR")
    assert card.cost_rate == Decimal("1.086")


def test_e3_meijin_for_the_share_price_is_dollars_from_kos_last_trade_marked_assumed() -> None:
    """E1 的话里把「美元」换成「美金」时，汇率仍是 1.0859375。
    汇率标程序假定，理由写着依据 KO 上一笔买卖 `t-ko` 和 69.5 USD；回话说「这是假定」和不含换汇费。
    """
    said = one(E3, E3_ROW, books.jia())

    (card,) = sent(said)
    assert card.cost_rate == Decimal("1.0859375")
    kind, reason = mark_on(card, "costRate") or ("", "")
    assert kind == MarkKind.INFERRED.value
    assert reason is not None and "t-ko" in reason and "69.5 USD" in reason
    assert GUESS in said.reply and NO_FX_FEE in said.reply


def test_e1_on_the_demo_ledger_with_a_euro() -> None:
    """同样的 E1，对带欧元的演示账本说，送出的卡也一样。
    演示账本里没有用欧元付的买卖，所以回话说汇率没有拿来和什么对照。
    """
    said = one(E1, E1_ROW, demo_ledger_with_euro().taking_cards())

    (card,) = sent(said)
    like_e1(card)
    assert NO_FX_FEE in said.reply and GUESS not in said.reply
    # 演示账本里没有用欧元付的买卖，汇率没有可对照的。
    assert NO_REFERENCE in said.reply


def test_e3_on_the_demo_ledger_with_a_euro() -> None:
    """同样的 E3（说「美金」），对带欧元的演示账本说，汇率是 1.0859375，标程序假定。
    回话说「这是假定」、不含换汇费，也说汇率没有拿来和什么对照。
    """
    said = one(E3, E3_ROW, demo_ledger_with_euro().taking_cards())

    (card,) = sent(said)
    assert card.cost_rate == Decimal("1.0859375")
    assert (mark_on(card, "costRate") or ("",))[0] == MarkKind.INFERRED.value
    assert GUESS in said.reply and NO_FX_FEE in said.reply and NO_REFERENCE in said.reply


# --- E4 到 E9：规矩管不到的情形 ----------------------------------------------------------------


E4 = "今天15:30花了210欧元买了1股AAPL，一股230美金，换汇费0.3欧元"
E4_ROW = {
    "side": "buy",
    "coin": "AAPL",
    "quantity": "1股",
    "price": "230美金",
    "total": "210欧元",
    "fee": "0.3欧元",
    "time": "今天15:30",
}


def test_e4_meijin_after_a_euro_trade_is_the_shares_own_dollars_as_a_guess() -> None:
    """花 210 欧元买 1 股 AAPL，一股 230 美金，换汇费 0.3 欧元，而 AAPL 上一笔用的是欧元。
    「美金」按 AAPL 在账本里的自有币种 USD 算，汇率是 1×230÷210，标程序假定。
    理由写着自有币种是 USD、上一笔用了 EUR；回话有「这是假定」和自有币种的说明。
    """
    # AAPL 上一笔用的是 EUR，不是 USDT 也不是 USD，所以「美金」算成它的自有币种 USD。
    ledger = books.jia()
    said = one(E4, E4_ROW, ledger)

    (card,) = sent(said)
    assert (card.asset, card.quote) == ("AAPL", "EUR")
    assert card.cost_rate == rate_of(Decimal(1), Decimal(230), Decimal(210))
    assert card.total == Decimal(210)
    kind, reason = mark_on(card, "costRate") or ("", "")
    assert kind == MarkKind.INFERRED.value
    assert reason is not None and "AAPL's own currency in the ledger, USD" in reason
    assert "used EUR" in reason
    assert GUESS in said.reply and "own currency" in said.reply


def test_e4_with_the_share_priced_in_yuan_meijin_is_asked_as_before() -> None:
    """同样的 E4，而 AAPL 的自有币种是 CNY 时，「美金」不能算成美元，应该追问标价币种。
    没有按这条规矩送，任何一笔都没有汇率。
    """
    # 旧的 E4 断言的是：上一笔用欧元时，没有别的依据，「美金」不当成美元。
    # 这里 AAPL 的自有币种是 CNY，所以照旧追问。
    assets = tuple(
        dataclasses.replace(one, price_currency="CNY") if one.code == "AAPL" else one
        for one in books.JIA_ASSETS
    )
    ledger = FakeLedger(assets=assets, trades=books.JIA_TRADES, prices=books.JIA_PRICES)
    said = one(E4, E4_ROW, ledger.taking_cards())

    asked(said, "[Trade 1 of 1: pricing currency]")
    nothing_paid_apart(said)


def test_e5_meijin_for_a_share_never_traded_is_asked_as_before() -> None:
    """PEP 在账本里没有买卖，用户说花 150 欧元买 1 股 PEP、一股 160 美金。
    应该追问标价币种，不送出，也没有按这条规矩送。
    """
    ledger = books.jia()
    said = one(
        "今天15:30花了150欧元买了1股PEP，一股160美金，手续费0",
        PEP | {"price": "160美金", "total": "150欧元", "time": "今天15:30"},
        ledger,
    )

    asked(said, "[Trade 1 of 1: pricing currency]")
    nothing_paid_apart(said)
    assert "propose_add" not in ledger.calls


def test_e6_no_euro_in_the_ledger_is_told_and_nothing_sent() -> None:
    """账本里没有欧元时，说 E1 的话应该什么也不送。
    回话说账本里还没有 EUR 这种钱。
    """
    said = one(E1, E1_ROW, books.yi())

    assert said.recorded is not None
    assert said.recorded.ending is RecordEnding.NOTHING_TO_SEND
    assert "the ledger has no currency EUR yet" in said.reply
    nothing_paid_apart(said)


def test_e7_a_euro_that_prices_nothing_is_told_and_nothing_sent() -> None:
    """账本里的欧元不能给买卖定价时，说 E1 的话应该什么也不送。
    这笔被记为「这种钱不能定价」，回话说账本不用 EUR 给买卖定价。
    """
    said = one(E1, E1_ROW, books.bing())

    assert said.recorded is not None
    (left,) = said.recorded.left_out
    assert left.why is LeftOut.QUOTE_CANNOT_PRICE
    assert "the ledger does not price trades in EUR" in said.reply
    nothing_paid_apart(said)


def test_e8_a_ledger_naming_no_money_ko_is_priced_in_leaves_it_as_before() -> None:
    """账本里没有资产写明 KO 用哪种钱定价时，说 E1 的话仍应该送出，但不按这条规矩。
    币种留空，成交金额 128、成交价 69.5 原样送出，成交金额带标记；任何一笔都没有汇率。
    """
    said = one(E1, E1_ROW, books.ding())

    (card,) = sent(said)
    # 照旧：两种钱分开说，没有选定币种，三个数都有疑问，原样送出。
    assert (card.quote, card.total, card.price) == (None, Decimal("128"), Decimal("69.5"))
    assert mark_on(card, "totalValue") is not None
    nothing_paid_apart(said)


def test_e9_a_share_price_in_usdt_is_never_taken_as_dollars() -> None:
    """用户说花 128 欧元买 2 股 KO、一股 69.5 USDT 时，USDT 不能当成美元。
    币种留空，成交金额 128、成交价 69.5 原样送出；任何一笔都没有汇率。
    """
    said = one(
        "今天15:30花了128欧元买了2股KO，一股69.5 USDT",
        KO | {"price": "69.5 USDT", "total": "128欧元"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.total, card.price) == (None, Decimal("128"), Decimal("69.5"))
    nothing_paid_apart(said)


# --- E10 到 E13b：卖出、币、不采用的那一对，和两道把关 ----------


def test_e10_a_sell_for_euros_is_sent_with_its_rate() -> None:
    """卖 2 股 KO，收到 130 欧元，一股 70 美元，应该按欧元送出。
    成交价 65，汇率 1.0769230769；汇率和参照差不多，回话里不说离参照远。
    """
    # 先有两份用欧元买的 KO（汇率 1.0859），这样才有得卖；那笔买入的汇率当参照。
    bought = books.bought("KO", "EUR", (2026, 11, 1, 16, 0), "60", rate="1.0859")
    trades = (*books.JIA_TRADES, ("t-ko-eur-1", bought), ("t-ko-eur-2", bought))
    said = one(
        "今天15:30卖了2股KO，收到130欧元，一股70美元，手续费0",
        KO | {"side": "sell", "price": "70美元", "total": "130欧元", "fee": "0"},
        books.jia(trades),
    )

    (card,) = sent(said)
    assert (card.quote, card.price, card.total) == ("EUR", Decimal(65), Decimal(130))
    assert card.cost_rate == Decimal("1.0769230769")
    assert "is far from" not in said.reply


def test_e11_a_coin_bought_for_euros_with_no_earlier_such_trade_says_it_was_not_compared() -> None:
    """花 95 欧元买 0.001 个 BTC，成交价 98000 USDT；账本里没有用欧元付的 USDT 定价资产的买卖。
    AAPL 那笔欧元买卖用美元定价，不算。应该按欧元送出：成交价 95000，成交金额 95。
    汇率 1.0315789474；回话说汇率没有拿来和什么对照，也说不含换汇费。
    """
    said = one(
        "今天上午10点花了95欧元买了0.001个BTC，价格98000 USDT，手续费0",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.001个BTC",
            "price": "98000 USDT",
            "total": "95欧元",
            "fee": "0",
            "time": "今天上午10点",
        },
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.price, card.total) == ("EUR", Decimal(95000), Decimal(95))
    assert card.cost_rate == Decimal("1.0315789474")
    assert NO_REFERENCE in said.reply and NO_FX_FEE in said.reply


def test_e12_dollars_for_a_coin_priced_in_usdt_go_on_as_before() -> None:
    """花 100 美元买 0.001 个 BTC，而 BTC 用 USDT 定价，这一对不采用这条规矩。
    币种留空，成交金额 100 原样送出；任何一笔都没有汇率。
    """
    said = one(
        "今天上午10点花了100美元买了0.001个BTC，价格98000 USDT，手续费0",
        {
            "side": "buy",
            "coin": "BTC",
            "quantity": "0.001个BTC",
            "price": "98000 USDT",
            "total": "100美元",
            "fee": "0",
            "time": "今天上午10点",
        },
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.total) == (None, Decimal("100"))
    nothing_paid_apart(said)


def test_e13_a_share_price_said_ten_times_too_low_marks_the_rate_suspicious_once() -> None:
    """一股说成 6.95 美元，比 KO 的市场价 70 低了十倍，汇率算出来是 0.10859375。
    汇率那一格只应该有 1 个标记，标可疑，理由里有 6.95 USD、70 USD 和参照汇率 1.0859。
    """
    said = one(
        "今天15:30花了128欧元买了2股KO，一股6.95美元，手续费0",
        KO | {"price": "6.95美元", "total": "128欧元", "fee": "0"},
        books.jia(),
    )

    (card,) = sent(said)
    assert card.cost_rate == Decimal("0.10859375")
    marks = [mark for mark in card.marks if mark.field == "costRate"]
    assert len(marks) == 1
    assert marks[0].kind == MarkKind.SUSPICIOUS.value
    reason = marks[0].reason or ""
    assert "6.95 USD" in reason and "70 USD" in reason and "1.0859" in reason


def test_e13b_a_total_said_ten_times_too_low_marks_the_rate_far_from_the_last_one() -> None:
    """成交金额说成 12.8 欧元，比该有的低了十倍，汇率算出来是 10.859375。
    汇率标可疑，理由里有 10.859375 和参照的 AAPL 那笔欧元买卖的汇率 1.0859，没有提市场价。
    """
    said = one(
        "今天15:30花了12.8欧元买了2股KO，一股69.5美元，手续费0",
        KO | {"price": "69.5美元", "total": "12.8欧元", "fee": "0"},
        books.jia(),
    )

    (card,) = sent(said)
    assert card.cost_rate == Decimal("10.859375")
    kind, reason = mark_on(card, "costRate") or ("", "")
    assert kind == MarkKind.SUSPICIOUS.value
    assert reason is not None and "10.859375" in reason and "1.0859" in reason
    assert "market price" not in reason


# --- E14 到 E17b：缺的东西要追问 -----------------------------------------------


def test_e14_no_quantity_is_asked_never_worked_out_and_then_sent() -> None:
    """用户没说数量时，应该追问数量，不自己算出来，草稿里数量仍是空的。
    用户答「2」之后，按 E1 的样子送出，手续费是 0。
    """
    ledger = books.jia()
    first, then = talk(
        "今天15:30花了128欧元买了KO，一股69.5美元，手续费0",
        "2",
        rows=[
            {
                "side": "buy",
                "coin": "KO",
                "price": "69.5美元",
                "total": "128欧元",
                "fee": "0",
                "time": "今天15:30",
            }
        ],
        ledger=ledger,
        answers=[copied("2")],
    )

    asked(first, "[Trade 1 of 1: quantity]")
    assert first.recorded is not None
    assert first.recorded.progress.trades[0].draft.quantity is None
    (card,) = sent(then)
    like_e1(card, fee="0")


def test_e15_a_total_with_no_money_is_asked_never_worked_out_then_kept_in_doubt() -> None:
    """用户说用欧元买、没说花了多少时，应该追问成交金额，不自己算出来。
    草稿里成交金额、记录和卡都还是空的。
    """
    first, then = talk(
        "今天15:30用欧元买了2股KO，一股69.5美元，手续费0",
        "128欧元",
        rows=[KO | {"price": "69.5美元", "price_currency": "欧元", "fee": "0"}],
        ledger=books.jia(),
        answers=[copied("128欧元")],
    )

    asked(first, "[Trade 1 of 1: total]")
    assert first.recorded is not None
    state = first.recorded.progress.trades[0]
    assert state.draft.total is None and state.record is None and state.card is None
    # 用户答「128欧元」之后，这笔不按这条规矩办，而是照旧：三个数都有疑问，原样送出。
    # 用欧元付又没有汇率，账本把整张卡退回。
    (card,) = turned_down_whole(then)
    assert card.total == Decimal("128") and card.cost_rate is None
    nothing_paid_apart(then)


def test_e16_no_share_price_asks_it_in_dollars_and_the_answer_sends_it() -> None:
    """用户没说一股多少钱时，应该追问用美元说的成交价。
    用户答「69.5」之后，按 E1 的样子送出。
    """
    first, then = talk(E16, "69.5", rows=[E16_ROW], ledger=books.jia())

    asked(first, "[Trade 1 of 1: price in USD]")
    assert "How much was one share in USD?" in first.reply
    (card,) = sent(then)
    like_e1(card)


def test_e16b_meijin_answered_is_asked_again_saying_what_was_said() -> None:
    """追问美元成交价时，用户答「69.5美金」，应该再追问一次，不送出。
    回话里引用用户说的「69.5美金」，并再问美元。
    """
    first, then = talk(E16, "69.5美金", rows=[E16_ROW], ledger=books.jia())

    asked(first, "[Trade 1 of 1: price in USD]")
    assert then.recorded is not None and then.recorded.ending is RecordEnding.ASKING
    assert "69.5美金" in then.reply and "in USD?" in then.reply
    assert then.sent is None


def test_e16c_usdt_answered_is_asked_again_never_taken_as_dollars() -> None:
    """追问美元成交价时，用户答「69.5 USDT」，不能当成美元，应该再追问一次，不送出。
    回话里引用用户说的「69.5 USDT」，并再问美元。
    """
    first, then = talk(E16, "69.5 USDT", rows=[E16_ROW], ledger=books.jia())

    asked(first, "[Trade 1 of 1: price in USD]")
    assert then.recorded is not None and then.recorded.ending is RecordEnding.ASKING
    assert "69.5 USDT" in then.reply and "in USD?" in then.reply
    assert then.sent is None


def test_e17a_the_dollar_price_in_the_price_cell_sends_it_the_euro_price_worked_out() -> None:
    """用户说「一股64欧元，也就是69.5美元」，模型把 69.5 美元抄进成交价那一格。
    这时应该按 E1 的样子送出，欧元成交价是算出来的 64。
    """
    said = one(E17, KO | {"price": "69.5美元", "total": "128欧元", "fee": "0.19欧"}, books.jia())

    (card,) = sent(said)
    like_e1(card)


def test_e17b_the_euro_price_in_the_price_cell_asks_the_dollar_price_never_sends_without() -> None:
    """同样的话，模型把 64 欧元抄进成交价那一格时，应该追问美元成交价，不送出。
    第一次没有送出任何一笔；用户答「69.5」之后，才送出 1 次，按 E1 的样子。
    """
    ledger = books.jia()
    first, then = talk(
        E17,
        "69.5",
        rows=[KO | {"price": "64欧元", "total": "128欧元", "fee": "0.19欧"}],
        ledger=ledger,
    )

    asked(first, "[Trade 1 of 1: price in USD]")
    assert first.recorded is not None and not first.recorded.trades
    assert ledger.calls.count("propose_add") == 1
    (card,) = sent(then)
    like_e1(card)


# --- E18 到 E25：手续费、不是欧元的字眼，和一句话里的两笔买卖 -------------


def test_e18_no_fee_said_is_left_empty_and_the_rate_worked_out_all_the_same() -> None:
    """用户没说手续费时，手续费和币种留空。
    成交价 64、汇率 1.0859375 照常算出，币种是 EUR。
    """
    said = one(
        "今天15:30花了128欧元买了2股KO，一股69.5美元",
        KO | {"price": "69.5美元", "total": "128欧元"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.fee, card.fee_asset) == (None, None)
    assert (card.quote, card.price, card.cost_rate) == ("EUR", Decimal(64), Decimal("1.0859375"))


def test_e19_an_fx_fee_in_dollars_stays_in_dollars() -> None:
    """换汇费说成 0.2 美元时，手续费保持 0.2、币种 USD，成交币种仍是 EUR。
    汇率仍是 1.0859375。
    """
    said = one(
        "今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.2美元",
        KO | {"price": "69.5美元", "total": "128欧元", "fee": "0.2美元"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.fee, card.fee_asset, card.quote) == (Decimal("0.2"), "USD", "EUR")
    assert card.cost_rate == Decimal("1.0859375")


def test_e20_ouyi_is_a_platform_never_a_euro() -> None:
    """用户说「在欧易买了 0.5 个 ETH」，「欧易」是平台，不是欧元。
    币种是 USDT，成交金额 1200，平台是欧易；任何一笔都没有汇率。
    """
    said = one(
        "今天上午10点在欧易买了0.5个ETH，价格2400 USDT，手续费0",
        {
            "side": "buy",
            "coin": "ETH",
            "quantity": "0.5个ETH",
            "price": "2400 USDT",
            "fee": "0",
            "platform": "欧易",
            "time": "今天上午10点",
        },
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.total, card.platform) == ("USDT", Decimal(1200), "欧易")
    nothing_paid_apart(said)


def test_e21_a_total_with_no_money_is_not_paid_in_the_fees_money() -> None:
    """成交金额只说「128」、没说钱，而换汇费是 0.19 欧元时，不能把欧元当成交金额的钱。
    币种按成交价写的美元算成 USD，成交金额 128；任何一笔都没有汇率。
    """
    said = one(
        "今天15:30花了128，买了2股KO，一股69.5美元，换汇费0.19欧元",
        KO | {"price": "69.5美元", "total": "128", "fee": "0.19欧元"},
        books.jia(),
    )

    (card,) = sent(said)
    # 照旧：按成交价写的美元标价，三个数都有疑问。
    assert (card.quote, card.total) == ("USD", Decimal("128"))
    nothing_paid_apart(said)


def test_e22_a_share_price_with_no_money_is_not_guessed_to_be_either() -> None:
    """一股只说「69.5」、没说钱时，不去判断它是美元还是别的钱。
    币种是 EUR，成交金额 128、成交价 69.5 原样送出，被账本整张退回；任何一笔都没有汇率。
    """
    said = one(
        "今天15:30花了128欧元买了2股KO，一股69.5，换汇费0.19欧元",
        KO | {"price": "69.5", "total": "128欧元", "fee": "0.19欧元"},
        books.jia(),
    )

    (card,) = turned_down_whole(said)
    assert (card.quote, card.total, card.price) == ("EUR", Decimal("128"), Decimal("69.5"))
    nothing_paid_apart(said)


def _two(first: dict[str, str], second: dict[str, str], said: str) -> tuple[TradeCard, ...]:
    """这个函数把一句话读成 `first`、`second` 两笔买卖，对 `jia` 账本说，返回送出的两张卡。"""
    (result,) = talk(said, rows=[first, second], ledger=books.jia())
    return sent(result)


def test_e23_a_euro_trade_then_a_dollar_trade_each_keep_their_own_money() -> None:
    """一句话里先说欧元买 KO，再说 160 美元买 1 股 PEP 时，两笔各用各的钱。
    第一笔按 E1 的样子，第二笔币种 USD、成交价 160、没有汇率。
    """
    euro, dollar = _two(
        E1_ROW,
        PEP | {"time": "今天15:30"},
        "今天15:30花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元；又花了160美元买了1股PEP，手续费0",
    )

    like_e1(euro)
    assert (dollar.quote, dollar.price, dollar.cost_rate) == ("USD", Decimal(160), None)


def test_e24_a_dollar_trade_then_a_euro_trade_each_keep_their_own_money() -> None:
    """同样两笔，顺序反过来：先 160 美元买 PEP，再欧元买 KO，两笔各用各的钱。
    PEP 币种 USD、成交价 160、没有汇率；KO 按 E1 的样子。
    """
    dollar, euro = _two(
        PEP | {"time": "今天15:30"},
        E1_ROW,
        "今天15:30花了160美元买了1股PEP，手续费0；又花了128欧元买了2股KO，一股69.5美元，换汇费0.19欧元",
    )

    like_e1(euro)
    assert (dollar.quote, dollar.price, dollar.cost_rate) == ("USD", Decimal(160), None)


def test_e25_yuan_for_a_share_priced_in_dollars_is_sent_the_same_way() -> None:
    """花 1000 人民币买 1 股 KO，一股 140 美元，也应该按付的钱送出。
    币种是 CNY，成交价 1000、成交金额 1000，汇率 0.14。
    回话说汇率没有拿来和什么对照，也说不含换汇费。
    """
    said = one(
        "今天15:30花了1000人民币买了1股KO，一股140美元，手续费0",
        KO | {"quantity": "1股", "price": "140美元", "total": "1000人民币", "fee": "0"},
        books.jia(),
    )

    (card,) = sent(said)
    assert (card.quote, card.price, card.total) == ("CNY", Decimal(1000), Decimal(1000))
    assert card.cost_rate == Decimal("0.14")
    assert NO_REFERENCE in said.reply and NO_FX_FEE in said.reply
