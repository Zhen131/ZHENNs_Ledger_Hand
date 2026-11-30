"""这个文件测助手拿买卖算出的汇率，和账本自己记的汇率对照，再把结果说出来。
多数测试说基准买卖：2026-11-20 花 100 欧元买 2 股 KO，一股 54 美元。
这笔的汇率是 2×54÷100，即 1 欧元换 1.08 美元；个别测试改了日子或成交价。
差距限度默认 10%，个别测试另设；最后一条只查交给模型的东西。
账本用 `paid_apart_books` 里的 `jia`，装上各测试给的汇率；模型是假的。
它存在是为了防对照的结论、标记和回话说错或漏说。数字、日子和编号都是编的。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from ledger_hand.assistant.tools import tool_specs
from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.ledger_rate import LedgerRateOutcome, RateRow
from ledger_hand.core.ledger_records import AssetKind
from ledger_hand.core.marks import REASON_MOST, MarkKind, reason_length
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.ledger_rates import looked_up
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import LedgerError, LedgerErrorKind, ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows import paid_apart_books as books
from tests.flows.scripted_flow import row, screened, table

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
SAID = "11月20日15:30花了100欧元买了2股KO，一股54美元，换汇费0"
CELLS = {
    "side": "buy",
    "coin": "KO",
    "quantity": "2股",
    "price": "54美元",
    "total": "100欧元",
    "fee": "0",
    "time": "11月20日15:30",
}
NO_DAY_SAID = "花了100欧元买了2股KO，一股54美元，换汇费0"
NO_DAY_CELLS = {name: value for name, value in CELLS.items() if name != "time"}
EUR, USD = "asset-eur", "asset-usd"
WITHOUT_AAPL = tuple(trade for trade in books.JIA_TRADES if trade[0] != books.AAPL_EUR[0])


def rate(
    base: str, quote: str, value: str, day: str, source: str = "manual", online: str | None = None
) -> RateRow:
    """这个函数造出账本里的一行汇率：1 个 base 换 value 个 quote，日子是 day。
    `source` 默认是手填；`online` 是网上来源的名字。
    """
    return RateRow(
        base_id=base,
        base_code=base.removeprefix("asset-").upper(),
        quote_id=quote,
        quote_code=quote.removeprefix("asset-").upper(),
        rate=value,
        rate_date=day,
        source=source,
        online_source=online,
    )


def with_rates(
    *rows: RateRow,
    trades: tuple[tuple[str, object], ...] = books.JIA_TRADES,
    failure: LedgerError | None = None,
) -> FakeLedger:
    """这个函数造出一本有汇率工具的假账本，装上给的汇率行。
    买卖默认是 `jia` 的；给了 `failure`，汇率工具就用这个错误回话。
    """
    ledger = FakeLedger(
        assets=books.JIA_ASSETS,
        trades=trades,  # type: ignore[arg-type]
        prices=books.JIA_PRICES,
        rate_failure=failure,
    )
    return ledger.taking_cards().listing_rates(rows)


def said_to(
    ledger: FakeLedger,
    *,
    words: str = SAID,
    cells: dict[str, str] | None = None,
    rate_gap: Decimal = Decimal(10),
) -> Said:
    """这个函数对这本账本说一句话，返回这次的结果。
    默认说基准买卖那句；假模型照 `cells` 抄成一笔；`rate_gap` 是差距限度。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", words[:6]))],
        extraction=[table(row(**(cells or CELLS)))],
        answers=[],
    )
    return say(
        AssistantChat(),
        words,
        model=model,
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
        rate_gap=rate_gap,
    )


def sent_one(said: Said) -> tuple[TradeCard, RateNote]:
    """这个函数确认这次送出了 1 笔，返回那张买卖卡和它的汇率说明。"""
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT, said.reply
    (card,) = recorded.trades
    (marked,) = recorded.marked
    assert marked.rate is not None
    return card, marked.rate


def rate_mark(card: TradeCard) -> tuple[str, str]:
    """这个函数取这张卡上汇率那一项（`costRate`）的标记种类和理由。"""
    (found,) = [(mark.kind, mark.reason) for mark in card.marks if mark.field == "costRate"]
    kind, reason = found
    assert reason is not None
    return kind, reason


def lines_with(said: Said, words: str) -> Sequence[str]:
    """这个函数取回话里含 `words` 的那几行。"""
    return [line for line in said.reply.splitlines() if words in line]


# 1
def test_the_same_rate_by_hand_on_the_day_is_not_marked_and_says_where_from() -> None:
    """账本里有成交那天手填的汇率 1 EUR = 1.08 USD，和这笔算出的 1.08 一样。
    结论应该是「已对照」，不算远，没有参照买卖；汇率这一项不标可疑。
    """
    card, note = sent_one(said_to(with_rates(rate(EUR, USD, "1.08", "2026-11-20"))))

    assert card.cost_rate == Decimal("1.08")
    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.COMPARED
    assert not note.ledger.far and note.reference is None
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


def test_the_reply_says_the_day_the_source_and_the_gap() -> None:
    """同样的情形下，回话里只有一行讲和账本汇率的对照。
    那一行写着日子 2026-11-20、手填、账本的 1.08、差 0.0%；回话里没有「没对照」那句。
    """
    said = said_to(with_rates(rate(EUR, USD, "1.08", "2026-11-20")))

    (line,) = lines_with(said, "compared with the ledger's exchange rate")
    assert "of 2026-11-20 (typed in by hand)" in line
    assert "1 EUR = 1.08 USD, which is 1.08 USD for 1 EUR" in line
    assert "They are 0.0% apart." in line
    assert "was not compared with one" not in said.reply


# 2
def test_a_row_the_other_way_round_is_said_as_stored_and_as_turned() -> None:
    """账本里存的是反着的汇率 1 USD = 0.925 EUR（2026-11-19，来源 frankfurter）。
    应该把它翻过来用，回话里既写存的样子，也写翻成 1 欧元换 1.0810810811 美元，差 0.1%。
    汇率这一项不标可疑。
    """
    online = rate(USD, EUR, "0.925", "2026-11-19", "online", "frankfurter")
    said = said_to(with_rates(online))
    card, note = sent_one(said)

    assert note.ledger is not None and note.ledger.picked is not None
    assert note.ledger.picked.inverted
    (line,) = lines_with(said, "compared with the ledger's exchange rate")
    assert "of 2026-11-19 (frankfurter): 1 USD = 0.925 EUR" in line
    assert "which is 1.0810810811 USD for 1 EUR" in line
    assert "They are 0.1% apart." in line
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


# 3
def test_a_far_rate_is_marked_its_reason_the_ledgers_rate_and_day_then_source() -> None:
    """账本的手填汇率是 1.30，和这笔的 1.08 差 16.9%，超过限度 10%。
    汇率这一项应该标可疑，理由里写账本的汇率、日子、来源；回话里写差多少和已标可疑。
    """
    said = said_to(with_rates(rate(EUR, USD, "1.30", "2026-11-20")))
    card, _ = sent_one(said)

    kind, reason = rate_mark(card)
    assert kind == MarkKind.SUSPICIOUS.value
    assert "far from the ledger's rate 1.3 USD for 1 EUR on 2026-11-20 (typed in by hand)" in (
        reason
    )
    (line,) = lines_with(said, "compared with the ledger's exchange rate")
    assert "They are 16.9% apart, more than 10%" in line
    assert "The rate is marked suspicious" in line


# 4
def test_about_eight_in_a_hundred_is_not_marked() -> None:
    """账本的手填汇率是 1.17，和这笔的 1.08 差不到 10%。应该不算远，也不标可疑。"""
    card, note = sent_one(said_to(with_rates(rate(EUR, USD, "1.17", "2026-11-20"))))

    assert note.ledger is not None and not note.ledger.far
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


# 5
def test_exactly_ten_in_a_hundred_is_not_marked_either_way_round() -> None:
    """差距正好是限度 10% 时，不标可疑。先试账本汇率 1.2 对这笔的 1.08。
    再把成交价改成 62.5 美元（这笔汇率 1.25），账本存的是反着的 1 USD = 0.88 EUR；
    这一种差距正好是 0.1（即 10%），也不标可疑。
    """
    card, _ = sent_one(said_to(with_rates(rate(EUR, USD, "1.2", "2026-11-20"))))
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value

    # 2 × 62.5 ÷ 100 = 1.25，而 1.25 × 0.88 正好是 1.1。
    cells = CELLS | {"price": "62.5美元"}
    words = SAID.replace("54美元", "62.5美元")
    said = said_to(with_rates(rate(USD, EUR, "0.88", "2026-11-20")), words=words, cells=cells)
    card, note = sent_one(said)
    assert card.cost_rate == Decimal("1.25")
    assert note.ledger is not None and note.ledger.gap == Decimal("0.1")
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


# 6
def test_no_row_falls_back_to_the_last_trade_and_says_the_ledger_has_none() -> None:
    """账本里没有汇率时，结论是「没有合适的」，改拿用欧元付、带汇率的美元定价买卖对照。
    参照的是其中最近的 `t-aapl-eur`；回话说账本到 2026-11-20 没有欧元对美元的汇率，
    并说这笔接近 2026-11-03 那笔欧元买卖的 1.0859。
    """
    said = said_to(with_rates())
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NONE_FITTING
    assert note.reference is not None and note.reference.trade_id == "t-aapl-eur"
    assert lines_with(said, "the ledger has no exchange rate between EUR and USD up to 2026-11-20")
    assert lines_with(said, "is close to 1.0859, the rate of the EUR trade on 2026-11-03")


def test_no_row_and_no_last_trade_is_not_compared() -> None:
    """账本里没有汇率，也没有用欧元付的买卖可参照时，参照应该是空的。
    回话里说账本没有这个汇率，也有「没对照」那一句。
    """
    said = said_to(with_rates(trades=WITHOUT_AAPL))
    _, note = sent_one(said)

    assert note.reference is None
    assert lines_with(said, "the ledger has no exchange rate between EUR and USD")
    assert lines_with(said, "was not compared with one")


# 7
def test_only_a_later_row_is_none_fitting() -> None:
    """账本里只有成交日（11-20）之后的汇率（2026-11-25）时，结论应该是「没有合适的」。
    回话里说账本没有欧元对美元的汇率。
    """
    said = said_to(with_rates(rate(EUR, USD, "1.5", "2026-11-25")))
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NONE_FITTING
    assert lines_with(said, "the ledger has no exchange rate between EUR and USD")


# 8
def test_on_one_day_the_rate_typed_in_is_used() -> None:
    """同一天（2026-11-20）有 2 行汇率：网上取的 1 USD = 0.70 EUR，和手填的 1 EUR = 1.08 USD。
    应该选手填的那行，并且不算远。
    """
    rows = (
        rate(USD, EUR, "0.70", "2026-11-20", "online", "frankfurter"),
        rate(EUR, USD, "1.08", "2026-11-20"),
    )
    _, note = sent_one(said_to(with_rates(*rows)))

    assert note.ledger is not None and note.ledger.picked is not None
    assert note.ledger.picked.row.by_hand and not note.ledger.far


def test_a_rate_long_before_is_still_compared_and_says_how_long() -> None:
    """账本里只有 2026-11-05 的手填汇率 1.30，比成交日早 15 天。仍然拿来对照。
    相差天数是 15；标记的理由和回话里都写了这个天数。
    """
    said = said_to(with_rates(rate(EUR, USD, "1.30", "2026-11-05")))
    card, note = sent_one(said)

    assert note.ledger is not None and note.ledger.days_apart == 15
    assert "15 days before the trade" in rate_mark(card)[1]
    assert lines_with(said, "the ledger's rate is 15 days older than the trade")


# 9
def test_a_ledger_with_no_tool_says_and_sends_what_it_did_before() -> None:
    """账本没有汇率工具时，结论应该是「没有工具」，买卖照常送出。
    回话里不提汇率，也不会去向账本要汇率。
    """
    old = books.jia()
    said = said_to(old)
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NO_TOOL
    assert "exchange rate" not in said.reply
    assert "exchange_rates" not in old.calls


# 10
def test_a_ledger_that_kept_changing_is_said_and_the_trade_still_sent() -> None:
    """账本读汇率时一直在变（错误码 `LEDGER_CHANGED_START_FROM_FIRST_PAGE`），买卖仍应送出。
    结论是「没读到」，回话说账本一直在变，不引账本自己的话；仍有参照买卖。
    账本里那行 1.30 没读到，所以不标可疑。
    """
    changing = LedgerError(
        LedgerErrorKind.OTHER, "LEDGER_CHANGED_START_FROM_FIRST_PAGE", "Its own words."
    )
    said = said_to(with_rates(rate(EUR, USD, "1.30", "2026-11-20"), failure=changing))
    card, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NOT_READ
    (line,) = lines_with(said, "could not be read")
    assert "the ledger kept changing while they were read" in line
    assert "Its own words" not in said.reply
    assert note.reference is not None
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


# 11
def test_a_refusal_for_a_money_that_is_not_cash_quotes_the_ledger_and_sends_the_card() -> None:
    """账本拒绝给汇率，错误码是 `ASSET_IS_NOT_CURRENCY`，意思是那个 id 不是现金。
    结论应该是「被拒」，回话里括号引账本的原话，买卖仍然送出。
    """
    refused = LedgerError(
        LedgerErrorKind.OTHER,
        "ASSET_IS_NOT_CURRENCY",
        "This id is a coin or a stock, not a cash currency.",
    )
    said = said_to(with_rates(failure=refused))
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.REFUSED
    (line,) = lines_with(said, "did not hand back its exchange rates")
    assert "(This id is a coin or a stock, not a cash currency)" in line


def test_a_money_that_is_not_cash_in_the_list_is_never_asked_about() -> None:
    """资产表里 USD 被标成加密币、不是现金时，不应该向账本要汇率。
    结论是「没有合适的」，回话说账本没有欧元对美元的汇率，也不出现 `ASSET_IS_NOT_CURRENCY`。
    """
    assets = tuple(
        dataclasses.replace(one, kind=AssetKind.CRYPTO) if one.code == "USD" else one
        for one in books.JIA_ASSETS
    )
    ledger = FakeLedger(assets=assets, trades=books.JIA_TRADES, prices=books.JIA_PRICES)
    ledger = ledger.taking_cards().listing_rates([rate(EUR, USD, "1.30", "2026-11-20")])

    said = said_to(ledger)
    _, note = sent_one(said)

    assert "exchange_rates" not in ledger.calls
    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NONE_FITTING
    assert lines_with(said, "the ledger has no exchange rate between EUR and USD")
    assert "ASSET_IS_NOT_CURRENCY" not in said.reply


def test_a_money_missing_from_the_list_or_shared_by_two_assets_is_never_asked_about() -> None:
    """资产表里没有 USD 时，用查汇率的函数 `looked_up` 查 EUR 对 USD 在 2026-11-20 的汇率。
    结论应该是「没有合适的」，这个函数也不应该向账本要汇率。
    """
    ledger = with_rates(rate(EUR, USD, "1.30", "2026-11-20"))
    held = {asset.code: asset for asset in books.JIA_ASSETS if asset.code != "USD"}

    found = looked_up(ledger, held, {("EUR", "USD"): [date(2026, 11, 20)]})

    assert found[("EUR", "USD")].outcome is LedgerRateOutcome.NONE_FITTING
    assert "exchange_rates" not in ledger.calls


# 12
def test_the_limit_comes_from_the_setting() -> None:
    """账本汇率 1.14 对这笔的 1.08，差距限度设成 5% 时应该标可疑，设成 10% 时不标。"""
    rows = (rate(EUR, USD, "1.14", "2026-11-20"),)
    card, _ = sent_one(said_to(with_rates(*rows), rate_gap=Decimal(5)))
    assert rate_mark(card)[0] == MarkKind.SUSPICIOUS.value

    card, _ = sent_one(said_to(with_rates(*rows), rate_gap=Decimal(10)))
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value


# 13
def test_a_trade_with_no_day_is_compared_as_of_today_and_says_so() -> None:
    """用户没说买卖是哪天时，应该按今天（2026-11-24）对照，用那天的 1.30，不用前一天的 1.08。
    标记的理由和回话里都写着「没说日子，按今天对照」。
    """
    rows = (rate(EUR, USD, "1.30", "2026-11-24"), rate(EUR, USD, "1.08", "2026-11-23"))
    said = said_to(with_rates(*rows), words=NO_DAY_SAID, cells=NO_DAY_CELLS)
    recorded = said.recorded
    assert recorded is not None and recorded.ending is RecordEnding.SENT, said.reply
    (marked,) = recorded.marked
    note = marked.rate
    assert note is not None and note.ledger is not None
    assert not note.ledger.day_said and str(note.ledger.day) == "2026-11-24"
    assert note.ledger.picked is not None and note.ledger.picked.rate == Decimal("1.30")
    assert "no day was said, so it was compared as of today" in rate_mark(recorded.trades[0])[1]
    assert lines_with(said, "so it was compared as of today, 2026-11-24")


# 14
def test_a_ledger_rate_older_than_the_last_trade_is_not_used() -> None:
    """参照的 AAPL 欧元买卖在 2026-11-19，账本汇率 1.5 是 2025-10-16 的，比它还早。
    结论应该是「比上一笔买卖还旧」，不用它；改拿那笔买卖参照，不标可疑。
    """
    yesterday = books.bought("AAPL", "EUR", (2026, 11, 19, 16, 0), "200", rate="1.0859")
    trades = (*WITHOUT_AAPL, ("t-aapl-eur-19", yesterday))
    said = said_to(with_rates(rate(EUR, USD, "1.5", "2025-10-16"), trades=trades))
    card, note = sent_one(said)

    assert note.ledger is not None
    assert note.ledger.outcome is LedgerRateOutcome.OLDER_THAN_TRADE
    assert note.reference is not None and note.reference.trade_id == "t-aapl-eur-19"
    assert rate_mark(card)[0] != MarkKind.SUSPICIOUS.value
    assert lines_with(said, "is of 2025-10-16, older than the EUR trade on 2026-11-19")


def test_a_ledger_rate_of_the_same_day_as_the_last_trade_is_used() -> None:
    """账本汇率 1.5 和参照的 AAPL 欧元买卖（2026-11-19）是同一天时，应该用它来对照。
    结论是「已对照」，并且算远。
    """
    same_day = books.bought("AAPL", "EUR", (2026, 11, 19, 16, 0), "200", rate="1.0859")
    trades = (*WITHOUT_AAPL, ("t-aapl-eur-19", same_day))
    _, note = sent_one(said_to(with_rates(rate(EUR, USD, "1.5", "2026-11-19"), trades=trades)))

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.COMPARED
    assert note.ledger.far


# 15
def test_rows_that_do_not_read_are_passed_over_and_one_is_never_used() -> None:
    """账本给了 5 行不能用的汇率（NaN、Infinity、0、-1、abc）时，应该全部跳过。
    结论是「没有合适的」，跳过的行数是 5。
    """
    rows = tuple(
        rate(EUR, USD, text, "2026-11-20") for text in ("NaN", "Infinity", "0", "-1", "abc")
    )
    said = said_to(with_rates(*rows))
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NONE_FITTING
    assert note.ledger.passed_over == 5


# 16
def test_out_of_time_says_so_and_the_trade_is_still_proposed() -> None:
    """账本读汇率超时（`HAND_RATES_TIMED_OUT`）时，结论应该是「没读到」，买卖仍送出。
    回话说账本答得太慢；向账本要汇率发生在送出提议之前。
    """
    late = LedgerError(
        LedgerErrorKind.TIMED_OUT, "HAND_RATES_TIMED_OUT", "Out of time, as the plug says."
    )
    ledger = with_rates(rate(EUR, USD, "1.30", "2026-11-20"), failure=late)
    said = said_to(ledger)
    _, note = sent_one(said)

    assert note.ledger is not None and note.ledger.outcome is LedgerRateOutcome.NOT_READ
    assert lines_with(said, "could not be read (the ledger took too long to answer)")
    assert ledger.calls.index("exchange_rates") < ledger.calls.index("propose_add")


def test_both_far_keep_the_reason_within_the_ledgers_length_the_first_part_kept() -> None:
    """买卖改成 1000 欧元买 2 股、一股 540 美元（汇率仍是 1.08），账本汇率是 2026-11-05 的 1.30。
    成交价离市场价远，汇率离账本也远：标可疑，理由不超过标记理由的长度上限。
    理由里仍写着「far from the ledger's rate 1.3 ...」那一段。
    """
    cells = CELLS | {"price": "540美元", "total": "1000欧元"}
    words = SAID.replace("54美元", "540美元").replace("100欧元", "1000欧元")
    said = said_to(with_rates(rate(EUR, USD, "1.30", "2026-11-05")), words=words, cells=cells)
    card, note = sent_one(said)

    kind, reason = rate_mark(card)
    assert note.market_far and note.ledger is not None and note.ledger.far
    assert kind == MarkKind.SUSPICIOUS.value
    assert reason_length(reason) <= REASON_MOST
    assert "far from the ledger's rate 1.3 USD for 1 EUR on 2026-11-05" in reason


def test_the_rate_tool_is_never_handed_to_the_model_nor_its_words_sent_to_it() -> None:
    """给模型的工具里不应该有汇率工具，名字里也不带 exchange 或 rate。
    说完一句买入后，所有发给模型的内容里，没有 `list_exchange_rates`，
    也没有「far from the ledger's rate」。
    """
    names = [spec.name for spec in tool_specs()]
    assert "list_exchange_rates" not in names
    assert not any("exchange" in name or "rate" in name for name in names)

    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", SAID[:6]))],
        extraction=[table(row(**CELLS))],
        answers=[],
    )
    say(
        AssistantChat(),
        SAID,
        model=model,
        ledger=with_rates(rate(EUR, USD, "1.30", "2026-11-20")),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )
    parts = (model.screen, model.extraction, model.tools, model.questions, model.answers)
    sent = json.dumps([repr(call) for part in parts for call in part.calls], ensure_ascii=False)
    assert model.tools.calls
    assert "list_exchange_rates" not in sent
    assert "far from the ledger's rate" not in sent
