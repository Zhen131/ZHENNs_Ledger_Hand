"""这个文件测用户说时间时点了另一个时区，助手只打可疑标记，不换算时间。
标记打在时间格；只说了日子、没有几点时，打在日期格。
`test_a1` 到 `test_a20` 对应定这条规矩时示例表里的一行，编号 A1 到 A20。
另有几条查地点对时区的表、账本时区的英文简称和更多说法；整理口语不改这些句子。
假模型代替真模型；「现在」是 2026-11-27 18:00 布达佩斯时间，也就是账本的时区。
它存在是为了防助手悄悄把别的时区的时间换算，或漏打标记。
句子、回话和数字都是编的。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.ledger_records import Asset, AssetKind, Pricing
from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.core.other_zone import (
    PLACE_ZONES,
    other_zone_words,
    own_zone_names,
)
from ledger_hand.core.spoken_text import SPOKEN_ZONES, tidy_spoken
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recorded import RecordEnding
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import row, screened, table

ZONE = "Europe/Budapest"
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=ZoneInfo(ZONE))
RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
NOT_CONVERTED = "was not converted"

ETH = {"side": "buy", "coin": "ETH", "quantity": "0.1个ETH"}


def _asset(code: str, kind: AssetKind, pricing: Pricing = Pricing.CANNOT_PRICE) -> Asset:
    return Asset(id=f"asset-{code.lower()}", code=code, name=code, kind=kind, pricing=pricing)


def ledger(*, cards: bool = True) -> FakeLedger:
    """这个函数造一本假账本：USDT 给买卖标价，没有买卖。
    ETH 的市场价是 2701 USDT、ADA 是 0.5 USDT，都是「现在」那天的。
    `cards` 为假时，账本不收卡。
    """
    return FakeLedger(
        assets=(
            _asset("USDT", AssetKind.CASH, Pricing.CAN_PRICE),
            _asset("ETH", AssetKind.CRYPTO),
            _asset("ADA", AssetKind.CRYPTO),
        ),
        trades=(),
        prices={("ETH", "USDT"): Decimal("2701"), ("ADA", "USDT"): Decimal("0.5")},
        prices_on=date(2026, 11, 27),
        takes_unfinished=cards,
    )


def talk(
    said: str, rows: Sequence[dict[str, str]], *, cards: bool = True, book: FakeLedger | None = None
) -> Said:
    """这个函数对账本说一句话，假模型照 `rows` 抄成买卖，返回这次的结果。
    账本默认是 `ledger(cards=cards)` 造的那本，也可以用 `book` 另给。
    """
    model = RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", said[:6]))],
        extraction=[table(*(row(**cells) for cells in rows))],
    )
    return say(
        AssistantChat(),
        said,
        model=model,
        ledger=book if book is not None else ledger(cards=cards),
        now=NOW,
        zone=ZONE,
        max_steps=6,
    )


def sent(said: Said) -> Said:
    """这个函数确认这次的买卖已送出，然后原样返回这次的结果。"""
    assert said.recorded is not None and said.recorded.ending is RecordEnding.SENT, said.reply
    return said


def time_mark(said: Said, place: int = 0, field: Field = Field.OCCURRED_TIME) -> tuple[str, str]:
    """这个函数取一笔在 `field` 格上的标记种类和理由，没有就报错；`place` 为 0 是第 1 笔。"""
    assert said.recorded is not None
    mark = said.recorded.marked[place].marks.on(field)
    assert mark is not None and mark.reason is not None, said.reply
    return mark.kind.value, mark.reason


def no_zone_mark(said: Said, place: int = 0) -> None:
    """这个函数确认一笔的时间格和日期格上没有「另一个时区」的标记；`place` 为 0 是第 1 笔。
    回话里也没有「没换算」那句话。
    """
    assert said.recorded is not None
    marks = said.recorded.marked[place].marks
    for field in (Field.OCCURRED_TIME, Field.OCCURRED_DATE):
        mark = marks.on(field)
        assert mark is None or "another time zone" not in (mark.reason or ""), mark
    assert NOT_CONVERTED not in said.reply


def suspicious_for(said: Said, words: str, place: int = 0, field: Field = Field.OCCURRED_TIME):
    """这个函数确认一笔的 `field` 格标了可疑，理由引用 `words` 和账本时区；`place` 为 0 是第 1 笔。
    回话里也有「没换算」那句话。
    """
    kind, reason = time_mark(said, place, field)
    assert kind == MarkKind.SUSPICIOUS.value
    assert f'"{words}"' in reason and ZONE in reason, reason
    assert NOT_CONVERTED in said.reply


def sent_time(said: Said, place: int = 0) -> object:
    """这个函数取送出的一笔的发生时间；`place` 为 0 是第 1 笔。"""
    assert said.recorded is not None
    return said.recorded.trades[place].occurred


A1 = "按北京时间算，2026年11月20号下午3点在OKX买了0.1个ETH，成交价2700 USDT，手续费0.1 USDT"
A1_ROW = ETH | {
    "time": "2026年11月20号下午3点",
    "price": "2700 USDT",
    "fee": "0.1 USDT",
    "platform": "OKX",
}
A2 = (
    "按北京时间算，二零二六年十一月二十号下午三点在OKX买了0.1个ETH，成交价2700 USDT，手续费0.1 USDT"
)
A14 = "按北京时间算，下午3点买了0.1个ETH，2700 USDT，手续费0；下午4点买了1个ADA，0.5 USDT，手续费0"
TIME_1500 = datetime(2026, 11, 20, 15, 0, tzinfo=ZoneInfo(ZONE))


def test_a1_a_place_with_time_marks_the_time_and_sends_it_as_said() -> None:
    """用户说「按北京时间算，2026年11月20号下午3点」买 0.1 个 ETH。
    时间格应该标可疑，理由引用「北京时间」；送出的时间照写的 15:00，不换算。
    回话里恰有一句「没换算」，并说明这是另一个时区。
    """
    said = sent(talk(A1, [A1_ROW]))

    suspicious_for(said, "北京时间")
    assert sent_time(said) == TIME_1500
    assert said.recorded is not None
    sent_mark = [mark for mark in said.recorded.trades[0].marks if mark.field == "occurredTime"]
    assert sent_mark and sent_mark[0].kind == "suspicious"
    assert said.reply.count(NOT_CONVERTED) == 1
    assert 'you said "北京时间", another time zone' in said.reply


def test_a2_a_time_in_chinese_numerals_is_marked_too() -> None:
    """时间用汉字数字写（「二零二六年十一月二十号下午三点」）时，也应该标可疑。
    送出的时间仍是 15:00，不换算。
    """
    a2 = A2
    said = sent(talk(a2, [A1_ROW | {"time": "二零二六年十一月二十号下午三点"}]))

    suspicious_for(said, "北京时间")
    assert sent_time(said) == TIME_1500


def test_a3_east_eight_is_marked() -> None:
    """用户说「东八区2026年11月20号15:00」时，时间格应该标可疑，理由引用「东八区」。"""
    a3 = "东八区2026年11月20号15:00买了0.1个ETH，2700 USDT，手续费0"
    said = sent(talk(a3, [ETH | {"time": "2026年11月20号15:00", "price": "2700 USDT", "fee": "0"}]))

    suspicious_for(said, "东八区")


def test_a4_an_english_sentence_with_an_offset_is_marked() -> None:
    """英文句子里写了「15:00 UTC+8」时，时间格应该标可疑，理由引用「UTC+8」。
    送出的时间仍是 15:00，不换算。
    """
    a4 = "Bought 0.1 ETH at 2700 USDT on 20 Nov 2026 at 15:00 UTC+8, fee 0"
    cells = {
        "side": "buy",
        "coin": "ETH",
        "quantity": "0.1 ETH",
        "price": "2700 USDT",
        "time": "20 Nov 2026 at 15:00",
        "fee": "0",
    }
    said = sent(talk(a4, [cells]))

    suspicious_for(said, "UTC+8")
    assert sent_time(said) == TIME_1500


def test_a5_words_between_the_place_and_time() -> None:
    """地点和时间之间隔着别的字（「按纽约那个时间」）时，仍应该标可疑。
    理由引用的是「纽约那个时间」。
    """
    a5 = "按纽约那个时间，2026年11月20号上午9点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a5, [ETH | {"time": "2026年11月20号上午9点", "price": "2700 USDT", "fee": "0"}])
    )

    suspicious_for(said, "纽约那个时间")


def test_a6_us_shares_hours_count_as_new_york() -> None:
    """用户说「美股交易时间」时，应该标可疑，理由引用「美股交易时间」。"""
    a6 = "美股交易时间2026年11月20号上午10点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a6, [ETH | {"time": "2026年11月20号上午10点", "price": "2700 USDT", "fee": "0"}])
    )

    suspicious_for(said, "美股交易时间")


def test_a7_a_place_before_the_time_of_the_trade() -> None:
    """地点放在成交时间前面（「北京的成交时间是2026年11月20号15:00」）时，应该标可疑。
    理由引用「北京的成交时间」。
    """
    a7 = "北京的成交时间是2026年11月20号15:00，买了0.1个ETH，2700 USDT，手续费0"
    said = sent(talk(a7, [ETH | {"time": "2026年11月20号15:00", "price": "2700 USDT", "fee": "0"}]))

    suspicious_for(said, "北京的成交时间")


def test_a8_the_ledgers_own_zone_is_not_marked() -> None:
    """用户说「按匈牙利时间算」，也就是账本自己的时区时，时间格不应该打这类标记。"""
    a8 = "按匈牙利时间算，2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a8, [ETH | {"time": "2026年11月20号下午3点", "price": "2700 USDT", "fee": "0"}])
    )

    no_zone_mark(said)


def test_a9_time_with_no_place_is_not_marked() -> None:
    """用户只说「成交时间是2026年11月20号15:00」、没提地点时，不应该打这类标记。"""
    a9 = "成交时间是2026年11月20号15:00，买了0.1个ETH，2700 USDT，手续费0"
    said = sent(talk(a9, [ETH | {"time": "2026年11月20号15:00", "price": "2700 USDT", "fee": "0"}]))

    no_zone_mark(said)


def test_a10_nothing_said_is_not_marked() -> None:
    """用户只说了日期和几点、什么地点也没提时，不应该打这类标记。"""
    a10 = "2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a10, [ETH | {"time": "2026年11月20号下午3点", "price": "2700 USDT", "fee": "0"}])
    )

    no_zone_mark(said)


def test_a11_a_place_with_no_time_word_is_not_found() -> None:
    """用户说「按国内算」，地点后面没有「时间」这样的字时，不应该打这类标记。"""
    a11 = "按国内算，2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a11, [ETH | {"time": "2026年11月20号下午3点", "price": "2700 USDT", "fee": "0"}])
    )

    no_zone_mark(said)


def test_a12_a_day_alone_has_its_day_marked() -> None:
    """用户说「北京时间2026年11月20号」、只有日子没有几点时，标可疑的是日期格。
    时间格没有标记；送出的标记里有 `occurredDate`，没有 `occurredTime`。
    """
    a12 = "北京时间2026年11月20号买了0.1个ETH，2700 USDT，手续费0"
    said = sent(talk(a12, [ETH | {"time": "2026年11月20号", "price": "2700 USDT", "fee": "0"}]))

    suspicious_for(said, "北京时间", field=Field.OCCURRED_DATE)
    assert said.recorded is not None
    assert said.recorded.marked[0].marks.on(Field.OCCURRED_TIME) is None
    fields = {mark.field for mark in said.recorded.trades[0].marks}
    assert "occurredDate" in fields and "occurredTime" not in fields


def test_a13_no_time_copied_gets_no_zone_mark() -> None:
    """用户说了「按北京时间」，但模型没抄任何时间时，不应该打这类标记。
    日期格是空的，缺的格子里有 `occurredDate`，送出的买卖没有发生时间。
    """
    a13 = "按北京时间，成交价2700 USDT买了0.1个ETH，手续费0"
    said = sent(talk(a13, [ETH | {"price": "2700 USDT", "fee": "0"}]))

    no_zone_mark(said)
    assert said.recorded is not None
    assert Field.OCCURRED_DATE in said.recorded.marked[0].marks.empty
    assert "occurredDate" in said.recorded.trades[0].missing
    assert said.recorded.trades[0].occurred is None


def test_a14_every_trade_of_the_passage_is_marked() -> None:
    """一段话买了 ETH 和 ADA 两笔，开头说「按北京时间算」。
    两笔的时间格都应该标可疑，回话里「没换算」出现 2 次，分别写第 1 笔和第 2 笔。
    """
    a14 = A14
    rows = [
        ETH | {"time": "下午3点", "price": "2700 USDT", "fee": "0"},
        {
            "side": "buy",
            "coin": "ADA",
            "quantity": "1个ADA",
            "time": "下午4点",
            "price": "0.5 USDT",
            "fee": "0",
        },
    ]
    said = sent(talk(a14, rows))

    suspicious_for(said, "北京时间", place=0)
    suspicious_for(said, "北京时间", place=1)
    assert said.reply.count(NOT_CONVERTED) == 2
    assert "Trade 1: you said" in said.reply and "Trade 2: you said" in said.reply


def test_a15_a_ledger_that_takes_no_cards_is_told_too() -> None:
    """账本不收卡时，同一句 A1 也应该标可疑。
    送出走的是送买卖的提议（`propose_add`），没有走送卡的提议（`propose_cards`）。
    """
    book = ledger(cards=False)
    said = sent(talk(A1, [A1_ROW], book=book))

    suspicious_for(said, "北京时间")
    assert "propose_add" in book.calls and "propose_cards" not in book.calls


def test_a16_a_price_far_off_keeps_its_own_mark() -> None:
    """成交价 27 USDT，比 ETH 的市场价 2701 低得多，同时说了「按北京时间算」。
    时间格标可疑；成交价也标可疑，理由里是「离市场价远」。两个标记互不影响。
    """
    a16 = "按北京时间算，2026年11月20号下午3点买了0.1个ETH，成交价27 USDT，手续费0"
    said = sent(
        talk(a16, [ETH | {"time": "2026年11月20号下午3点", "price": "27 USDT", "fee": "0"}])
    )

    suspicious_for(said, "北京时间")
    assert said.recorded is not None
    price = said.recorded.marked[0].marks.on(Field.PRICE)
    assert price is not None and price.kind is MarkKind.SUSPICIOUS
    assert "far from the market price" in (price.reason or "")


def test_a17_a_place_with_no_time_word_after_it_is_not_marked() -> None:
    """句子里出现「美股」，但它后面没有「时间」这样的字时，不应该打这类标记。"""
    a17 = "在美股买的苹果股票，2026年11月20号15:00，成交价2700 USDT买了0.1个ETH，手续费0"
    said = sent(
        talk(a17, [ETH | {"time": "2026年11月20号15:00", "price": "2700 USDT", "fee": "0"}])
    )

    no_zone_mark(said)


def test_a18_a_place_four_characters_before_time_is_a_name() -> None:
    """「中国平安成交时间是…」里「成交时间」前面有 4 个字「中国平安」，不应该打这类标记。"""
    a18 = "中国平安成交时间是2026年11月20号9:30买了0.1个ETH成交价2700 USDT手续费0"
    said = sent(talk(a18, [ETH | {"time": "2026年11月20号9:30", "price": "2700 USDT", "fee": "0"}]))

    no_zone_mark(said)


def test_a19_the_ledgers_own_latin_name_is_not_marked() -> None:
    """用户在时间后面写了「CET」，也就是账本时区的英文简称时，不应该打这类标记。"""
    a19 = "2026年11月20号15:00 CET买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a19, [ETH | {"time": "2026年11月20号15:00", "price": "2700 USDT", "fee": "0"}])
    )

    no_zone_mark(said)


def test_a20_local_time_is_marked() -> None:
    """用户说「按当地时间」时，时间格应该标可疑，理由引用「当地时间」。"""
    a20 = "按当地时间2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0"
    said = sent(
        talk(a20, [ETH | {"time": "2026年11月20号下午3点", "price": "2700 USDT", "fee": "0"}])
    )

    suspicious_for(said, "当地时间")


# --- 地点对时区的表，和整理口语的做法保持原样 ------------------------------


def test_every_place_the_tidying_knows_is_in_the_table_with_the_same_zone() -> None:
    """整理口语时认得的每个地点说法，去掉「时间」二字后，都应该在地点表里。
    表里给的时区和整理口语时用的一样。
    """
    for said, zone in SPOKEN_ZONES.items():
        place = said.removesuffix("时间")
        assert PLACE_ZONES.get(place) == zone, place


def test_the_ledgers_own_names_are_those_of_winter_and_summer() -> None:
    """账本时区（布达佩斯）在 2026 年自己的英文简称，应该是冬令的 CET 和夏令的 CEST。"""
    assert own_zone_names(ZONE, 2026) == frozenset({"CET", "CEST"})


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("at 3 pm Beijing local time bought 1 ETH", "Beijing local time"),
        ("give us time to buy 1 ETH", None),
        ("bought 1 ETH for 2000 USDT at 10:00", None),
        ("按布达佩斯的时间和北京时间", "北京时间"),
        ("按我那边的时区", "时区"),
        ("按布达佩斯当地时间", None),
        ("2026年11月20号15:00 CEST", None),
        ("2026年11月20号15:00 CET+1", "CET+1"),
    ],
)
def test_more_sayings(said: str, found: str | None) -> None:
    """再试 8 种说法，看找出的「另一个时区的话」对不对。
    例如「Beijing local time」「北京时间」「时区」「CET+1」能找到；
    「按布达佩斯当地时间」「15:00 CEST」和没点地点的英文句子找不到。
    """
    assert other_zone_words(said, ZONE, own_zone_names(ZONE, 2026)) == found


# 示例表里的句子，经 `tidy_spoken` 整理后应该和原话一样。
TIDIED_BEFORE = (
    A1,
    A2,
    "东八区2026年11月20号15:00买了0.1个ETH，2700 USDT，手续费0",
    "Bought 0.1 ETH at 2700 USDT on 20 Nov 2026 at 15:00 UTC+8, fee 0",
    "按纽约那个时间，2026年11月20号上午9点买了0.1个ETH，2700 USDT，手续费0",
    "美股交易时间2026年11月20号上午10点买了0.1个ETH，2700 USDT，手续费0",
    "北京的成交时间是2026年11月20号15:00，买了0.1个ETH，2700 USDT，手续费0",
    "按匈牙利时间算，2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0",
    "成交时间是2026年11月20号15:00，买了0.1个ETH，2700 USDT，手续费0",
    "2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0",
    "按国内算，2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0",
    "北京时间2026年11月20号买了0.1个ETH，2700 USDT，手续费0",
    "按北京时间，成交价2700 USDT买了0.1个ETH，手续费0",
    A14,
    "按北京时间算，2026年11月20号下午3点买了0.1个ETH，成交价27 USDT，手续费0",
    "在美股买的苹果股票，2026年11月20号15:00，成交价2700 USDT买了0.1个ETH，手续费0",
    "中国平安成交时间是2026年11月20号9:30买了0.1个ETH成交价2700 USDT手续费0",
    "2026年11月20号15:00 CET买了0.1个ETH，2700 USDT，手续费0",
    "按当地时间2026年11月20号下午3点买了0.1个ETH，2700 USDT，手续费0",
)


@pytest.mark.parametrize("said", TIDIED_BEFORE)
def test_the_tidying_of_each_sentence_is_as_before(said: str) -> None:
    """示例表里的每一句，经整理口语以后，文字应该和原话一模一样。"""
    assert tidy_spoken(said, ZONE).text == said
