"""这个文件测牌上每个格子怎么处理：保留、留空，或留空并标成可疑。
程序推出来的值保留，并标成「推出来的」。
牌就是发给账本的一笔买卖。
它存在是为了防止说错的格子被偷偷改正，或被 0 填上。
用演示账本的资产；「现在」定为 2026 年 11 月 24 日布达佩斯 23:55。数字都是编的。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.card_record import (
    TAKEN_AS_TOTAL,
    CardRecord,
    Doubt,
    card_marks,
    card_record,
    money_doubt_other,
    money_doubt_two,
)
from ledger_hand.core.ledger_records import MarketPrice, MoneyAmount
from ledger_hand.core.ledger_table import table_of
from ledger_hand.core.marks import (
    FAR_REASON_START,
    REASON_MOST,
    Field,
    MarkKind,
    fields_sent,
    reason_length,
    sent_marks,
)
from ledger_hand.core.price_check import check_price
from ledger_hand.core.trade import (
    Amount,
    InferredFrom,
    OccurredTime,
    Side,
    TimePrecision,
    TradeDraft,
)
from ledger_hand.core.trade_card import TradeCard
from ledger_hand.core.validation import DraftProblems, check_draft
from ledger_hand.ledger.demo_book import DEMO_ASSETS

ZONE = "Europe/Budapest"
_BUDAPEST = ZoneInfo(ZONE)
NOW = datetime(2026, 11, 24, 23, 55, tzinfo=_BUDAPEST)
TABLE = table_of(DEMO_ASSETS)
assert TABLE is not None
# 小数点后的位数比账本能存的还多。
TINY = Decimal("0." + "0" * 30 + "1")
TEN = OccurredTime(datetime(2026, 11, 24, 10, 0, tzinfo=_BUDAPEST), TimePrecision.MINUTE, ZONE)


def draft(**changes: object) -> TradeDraft:
    values: dict[str, object] = {
        "side": Side.BUY,
        "coin": "ETH",
        "quantity": Decimal("0.1"),
        "price": Decimal("2600"),
        "quote": "USDT",
        "fee": Decimal("0"),
        "occurred": TEN,
        "raw_text": "invented",
    }
    values.update(changes)
    return TradeDraft(**values)  # type: ignore[arg-type]


def made(one: TradeDraft, **options: object) -> CardRecord:
    problems = check_draft(one, TABLE, NOW)  # type: ignore[arg-type]
    assert isinstance(problems, DraftProblems), problems
    return card_record(one, problems, TABLE, NOW, **options)  # type: ignore[arg-type]


def doubt(card: CardRecord, field: Field) -> str:
    found = [mark for mark in card.doubts if mark.field is field]
    assert len(found) == 1, card.doubts
    reason = found[0].reason
    assert reason is not None and found[0].kind is MarkKind.SUSPICIOUS
    return reason


# --- 格子说了，但本身就不对 ---


@pytest.mark.parametrize(
    ("changes", "field", "words", "kind"),
    [
        ({"quantity": Decimal("0")}, Field.QUANTITY, "the quantity was 0", Doubt.NOT_ABOVE_ZERO),
        (
            {"quantity": TINY},
            Field.QUANTITY,
            f"the quantity was {TINY:f}",
            Doubt.TOO_MANY_DIGITS,
        ),
        ({"price": Decimal("-5")}, Field.PRICE, "the price was -5", Doubt.NOT_ABOVE_ZERO),
        (
            {"price": None, "total": Decimal("0")},
            Field.TOTAL_VALUE,
            "the total was 0",
            Doubt.NOT_ABOVE_ZERO,
        ),
        ({"fee": Decimal("-1")}, Field.FEE, "the fee was -1", Doubt.FEE_BELOW_ZERO),
        (
            {"fee": TINY, "fee_coin": "USDT"},
            Field.FEE,
            f"the fee was {TINY:f}",
            Doubt.TOO_MANY_DIGITS,
        ),
    ],
)
def test_a_figure_wrong_in_itself_is_left_empty_and_says_what_was_said(
    changes: dict[str, object], field: Field, words: str, kind: Doubt
) -> None:
    """一个数本身不对，例如数量 0、成交价 -5、总数 0、手续费 -1，或小数位太多。
    这个格子留空，疑点里写出用户说了什么。
    """
    card = made(draft(**changes))

    assert field in card.empty
    reason = doubt(card, field)
    assert words in reason
    assert Doubt.of(reason) is kind


def test_a_fee_coin_that_cannot_be_a_code_leaves_the_fee_money_empty() -> None:
    """手续费币种说成「手续费币」，不能当资产代码。
    手续费 1 保留，币种留空，疑点里带上这个词。
    """
    card = made(draft(fee=Decimal("1"), fee_coin="手续费币"))

    assert card.fee == Decimal("1") and card.fee_coin is None
    assert Doubt.of(doubt(card, Field.FEE_ASSET_ID)) is Doubt.FEE_WORD_NOT_A_CODE
    assert '"手续费币"' in doubt(card, Field.FEE_ASSET_ID)


def test_a_time_with_seconds_in_its_offset_sends_the_day_alone_and_doubts_it() -> None:
    """1890 年 5 月 1 日 10:00 的时区偏移带秒，账本写不下。
    这时只发日期 1890-05-01，并记一条疑点。
    """
    odd = timezone(timedelta(hours=1, seconds=20))
    moment = datetime(1890, 5, 1, 10, 0, tzinfo=odd)
    with pytest.raises(ValueError, match="offset"):
        OccurredTime(moment, TimePrecision.MINUTE, ZONE)
    lmt = OccurredTime(datetime(1890, 5, 1, 10, 0, tzinfo=_BUDAPEST), TimePrecision.MINUTE, ZONE)
    card = made(draft(occurred=lmt))

    assert card.occurred is not None and card.occurred.precision is TimePrecision.DAY
    assert card.occurred.value == date(1890, 5, 1)
    assert Doubt.of(doubt(card, Field.OCCURRED_DATE)) is Doubt.OFFSET_SECONDS


def test_a_day_after_today_is_left_empty_with_its_day() -> None:
    """用户说的日期 2026-11-25 晚于今天（11 月 24 日）。
    日期留空，疑点里写出这个日期。
    """
    tomorrow = OccurredTime(date(2026, 11, 25), TimePrecision.DAY, ZONE)
    card = made(draft(occurred=tomorrow))

    assert card.occurred is None
    assert doubt(card, Field.OCCURRED_DATE) == "you said 2026-11-25, which is after today"


def test_a_note_too_long_is_not_sent_and_says_how_it_began() -> None:
    """备注有 5000 个字，超过账本允许的长度时，不发。
    备注留空，疑点里写出备注的开头。
    """
    note = "很长的备注" * 1000
    card = made(draft(note=note))

    assert card.note is None
    reason = doubt(card, Field.NOTE)
    assert Doubt.of(reason) is Doubt.TOO_LONG and "很长的备注" in reason


# --- 格子没说 ---


def test_cells_not_said_are_empty_never_0_and_carry_no_mark() -> None:
    """没说成交价、钱、手续费、时间时，这些格子留空，不用 0 填。
    总数因此也留空，这些格子都不加标记。
    """
    card = made(draft(price=None, quote=None, fee=None, occurred=None))

    assert (card.price, card.total, card.quote, card.fee, card.fee_coin, card.occurred) == (
        None,
        None,
        None,
        None,
        None,
        None,
    )
    assert card.doubts == ()
    assert card.empty == {
        Field.OCCURRED_DATE,
        Field.PRICE,
        Field.TOTAL_VALUE,
        Field.QUOTE_ASSET_ID,
        Field.FEE,
        Field.FEE_ASSET_ID,
    }


def test_a_fee_of_0_with_no_money_said_has_no_money_either() -> None:
    """说了手续费 0 但没说用什么钱时，手续费保留 0，手续费币种留空。"""
    card = made(draft(quote=None))

    assert card.fee == Decimal(0) and card.fee_coin is None


def test_two_figures_said_work_out_the_third() -> None:
    """只说了数量 0.1 和成交价 2600 时，总数算出 260。
    算出来的那一个记为总数。
    """
    card = made(draft(quote=None))

    assert card.total == Decimal("260") and card.derived is Amount.TOTAL


# --- 三个数对不上，以及手续费不小于数量 ---


def test_three_figures_that_disagree_are_all_kept_as_said() -> None:
    """数量 0.094326、成交价 212.03、总数 200 对不上（相乘约 20）。
    三个都照原样保留，并记同一条疑点，里面写出总数 200 USDT。
    """
    card = made(draft(quantity=Decimal("0.094326"), price=Decimal("212.03"), total=Decimal("200")))

    assert (card.quantity, card.price, card.total) == (
        Decimal("0.094326"),
        Decimal("212.03"),
        Decimal("200"),
    )
    reasons = {doubt(card, field) for field in (Field.QUANTITY, Field.PRICE, Field.TOTAL_VALUE)}
    (reason,) = reasons
    assert Doubt.of(reason) is Doubt.DISAGREE
    assert "200 USDT" in reason and "does not guess which is wrong" in reason


def test_a_fee_in_the_asset_bought_not_below_the_quantity_empties_the_fee() -> None:
    """买 0.001 BTC、用 BTC 付手续费 0.002，手续费不小于数量。
    数量保留，手续费留空，两个格子记同一条疑点。
    """
    card = made(
        draft(coin="BTC", quantity=Decimal("0.001"), price=Decimal("60000"), fee=Decimal("0.002"),
              fee_coin="BTC")
    )  # fmt: skip

    assert card.quantity == Decimal("0.001") and card.fee is None
    assert doubt(card, Field.QUANTITY) == doubt(card, Field.FEE)
    assert Doubt.of(doubt(card, Field.FEE)) is Doubt.FEE_NOT_BELOW


def test_side_and_asset_are_never_left_empty() -> None:
    """买卖方向没说时，做不出牌，会报错。
    方向和资产要先追问，不能留空。
    """
    problems = check_draft(draft(side=None), TABLE, NOW)
    assert isinstance(problems, DraftProblems)
    with pytest.raises(ValueError, match="side and the asset"):
        card_record(draft(side=None), problems, TABLE, NOW)


# --- 牌上的标记 ---

SOL = MarketPrice(
    asset="SOL", price=MoneyAmount(currency="USDT", amount=Decimal("150")), day=date(2026, 11, 24)
)


def test_disagreeing_and_far_make_one_mark_with_the_disagreement_first() -> None:
    """三个数对不上，成交价 21.2 又和 SOL 当天市场价 150 差得远。
    成交价只有一条标记，对不上的原因排前面。
    """
    card = made(
        draft(coin="SOL", quantity=Decimal("0.094326"), price=Decimal("21.2"), total=Decimal("200"))
    )
    check = check_price(Decimal("21.2"), "USDT", [SOL], Decimal(5))

    marks = card_marks(card, check)
    price = marks.on(Field.PRICE)
    assert price is not None and price.reason is not None
    assert price.reason.index("does not guess") < price.reason.index(FAR_REASON_START)


def test_a_joined_reason_too_long_is_cut_from_the_far_half() -> None:
    """对不上的原因已经长达 240 个字时，合在一起的标记原因太长。
    从「差得远」那半截砍起，以省略号结尾，总长不超过上限。
    """
    long_note = "x" * 240
    card = made(
        draft(coin="SOL", quantity=Decimal("0.094326"), price=Decimal("21.2"), total=Decimal("200"))
    )
    card = CardRecord(
        **{
            **card.__dict__,
            "doubts": tuple(
                type(mark)(mark.field, mark.kind, long_note) if mark.field is Field.PRICE else mark
                for mark in card.doubts
            ),
        }
    )
    check = check_price(Decimal("21.2"), "USDT", [SOL], Decimal(5))

    price = card_marks(card, check).on(Field.PRICE)
    assert price is not None and price.reason is not None
    assert price.reason.startswith(long_note)
    assert reason_length(price.reason) <= REASON_MOST and price.reason.endswith("…")


def test_a_total_taken_from_25u_is_assumed_and_says_so() -> None:
    """用户只说了「25U」，被当成总数 25 时，总数的标记是「推出来的」。
    原因里写明「25U」被当成花出去的总数。
    """
    card = made(draft(quantity=None, price=None, total=Decimal("25")), taken_as_total="25U")

    total = card_marks(card, None).on(Field.TOTAL_VALUE)
    assert total is not None and total.kind is MarkKind.INFERRED
    assert total.reason == TAKEN_AS_TOTAL.format(said="25U")


def test_a_guess_sent_empty_keeps_no_assumed_mark() -> None:
    """格子留空发出时，它上面的标记只能是「可疑」。
    不会留下「推出来的」标记。
    """
    source = InferredFrom(
        trade_id="t-1", occurred=datetime(2026, 8, 3, tzinfo=_BUDAPEST), money="USDT", asset="ETH"
    )
    card = made(draft(fee=None))
    card = CardRecord(
        **{**card.__dict__, "fee_coin": None, "inferred": frozenset(), "inferred_from": source}
    )

    marks = card_marks(card, None)
    assert all(
        mark.kind is MarkKind.SUSPICIOUS for mark in marks.marks if mark.field in marks.empty
    )


def test_money_doubts_say_the_word_and_why() -> None:
    """含糊的钱的词「刀」，会写出这个词和它为什么可疑。
    其中一条带出最近一笔的编号 t-9、日期 2026-08-09、币种 CNY。
    """
    source = InferredFrom(
        trade_id="t-9", occurred=datetime(2026, 8, 9, tzinfo=_BUDAPEST), money="CNY", asset="ETH"
    )

    assert Doubt.of(money_doubt_two("刀", "ETH")) is Doubt.MONEY_TWO_USED
    other = money_doubt_other("刀", source)
    assert Doubt.of(other) is Doubt.MONEY_OTHER_USED
    assert "CNY" in other and "t-9" in other and "2026-08-09" in other


def test_every_doubt_has_a_start_of_its_own_and_far_is_none_of_them() -> None:
    """每条疑点的原因都有自己的开头，能认出是哪一条。
    「差得远」的原因不属于任何一条疑点。
    """
    assert Doubt.of(f"{FAR_REASON_START} of BTC") is None
    filled = {doubt: doubt.value.replace("{", "<").replace("}", ">") for doubt in Doubt}
    for doubt, reason in filled.items():
        assert Doubt.of(reason) is doubt, doubt


# --- 发给账本的内容 ---


def test_an_empty_cell_is_sent_as_none_and_keeps_only_a_suspicious_mark() -> None:
    """成交价说成 0，时间、钱、手续费都没说时，发出的牌有六个格子是空的。
    只有成交价留下「可疑」标记，牌不算完整。
    """
    card = TradeCard(
        occurred=None,
        side=Side.BUY,
        asset="ETH",
        quantity=Decimal("0.1"),
        price=None,
        total=None,
        quote=None,
        fee=None,
        fee_asset=None,
        platform="",
        note="",
        raw_text="invented",
        zone=None,
        date_only=False,
    )
    record = made(draft(price=Decimal("0"), quote=None, fee=None, occurred=None))
    marks = card_marks(record, None)

    sent = sent_marks(marks, fields_sent(card))
    assert card.missing == (
        "occurredDate",
        "price",
        "totalValue",
        "quoteAssetId",
        "fee",
        "feeAssetId",
    )
    assert [(mark.field, mark.kind) for mark in sent] == [("price", "suspicious")]
    assert card.facts is None and not card.complete
