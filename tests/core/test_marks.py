"""这个文件测一笔买卖各格子上的标记：账本的规矩、原因太长怎么截、发出前的把关。
它存在是为了防止两种出错。
一是发给账本的标记违规被拒。
二是把用户自己说的东西标成程序推出来的。
原因的长度按 UTF-16 单位算，和账本一样；表情和生僻字（𠀀）都算 2。
数字和句子都是编的。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.ledger_records import MarketPrice, MoneyAmount
from ledger_hand.core.marks import (
    FAR_REASON_START,
    REASON_MOST,
    Field,
    FieldMark,
    MarkKind,
    TradeMarks,
    cut_reason,
    marks_for,
    reason_length,
    sent_marks,
)
from ledger_hand.core.price_check import check_price
from ledger_hand.core.trade import (
    Amount,
    Inferred,
    InferredFrom,
    OccurredTime,
    Side,
    TimePrecision,
    TradeRecord,
)

_BUDAPEST = ZoneInfo("Europe/Budapest")
BTC = MarketPrice(
    asset="BTC", price=MoneyAmount(currency="USDT", amount=Decimal("64880")), day=date(2026, 11, 24)
)


def record(**changes: object) -> TradeRecord:
    values: dict[str, object] = {
        "side": Side.BUY,
        "coin": "BTC",
        "quantity": Decimal("0.01"),
        "price": Decimal("950"),
        "total": Decimal("9.50"),
        "quote": "USDT",
        "derived": Amount.TOTAL,
        "fee": Decimal("0"),
        "fee_coin": "USDT",
        "occurred": OccurredTime(
            datetime(2026, 11, 24, 11, 0, tzinfo=_BUDAPEST),
            TimePrecision.MINUTE,
            "Europe/Budapest",
        ),
        "raw_text": "invented",
    }
    values.update(changes)
    return TradeRecord(**values)  # type: ignore[arg-type]


# --- 账本的四条规矩 ---


def test_one_cell_carries_one_mark_at_most() -> None:
    """一个格子最多带一个标记，同一格带两个会报错。"""
    with pytest.raises(ValueError):
        TradeMarks(
            marks=(
                FieldMark(Field.PRICE, MarkKind.COMPUTED),
                FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, "far"),
            )
        )


@pytest.mark.parametrize("reason", [None, "   "])
def test_a_suspicious_mark_says_why(reason: str | None) -> None:
    """「可疑」标记必须写原因。
    原因是空的，或只有空格，会报错。
    """
    with pytest.raises(ValueError):
        FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, reason)


def test_a_reason_of_256_units_is_taken_and_one_of_257_refused() -> None:
    """原因最长 256 个单位：256 个字母收，257 个不收。
    255 个字母加一个表情（算 2）也不收。
    """
    FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, "a" * 256)

    with pytest.raises(ValueError):
        FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, "a" * 257)
    with pytest.raises(ValueError):
        FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, "a" * 255 + "😀")


def test_an_empty_cell_can_only_be_suspicious() -> None:
    """留空的格子只能带「可疑」标记。
    带「程序算的」或「推出来的」会报错。
    """
    TradeMarks(
        marks=(FieldMark(Field.FEE, MarkKind.SUSPICIOUS, "said -1"),), empty=frozenset({Field.FEE})
    )

    for kind in (MarkKind.COMPUTED, MarkKind.INFERRED):
        with pytest.raises(ValueError):
            TradeMarks(marks=(FieldMark(Field.FEE, kind),), empty=frozenset({Field.FEE}))


def test_the_names_are_the_ledgers_own() -> None:
    """标记的三种名字和格子的十四个名字，都是账本自己的词，顺序也一致。"""
    assert [kind.value for kind in MarkKind] == ["computed", "inferred", "suspicious"]
    assert [field.value for field in Field] == [
        "occurredDate",
        "occurredTime",
        "occurredTimeZone",
        "type",
        "assetId",
        "quantity",
        "price",
        "totalValue",
        "quoteAssetId",
        "fee",
        "feeAssetId",
        "costRate",
        "platform",
        "note",
    ]


# --- 截短原因 ---


def test_an_emoji_256_long_in_python_but_257_in_utf16_is_cut() -> None:
    """255 个字母加一个表情，Python 数是 256，账本量是 257。
    超限了，截成 255 个字母加省略号。
    """
    reason = "a" * 255 + "😀"
    assert len(reason) == 256 and reason_length(reason) == 257

    cut = cut_reason(reason)

    assert reason_length(cut) <= REASON_MOST
    assert cut == "a" * 255 + "…"


def test_a_long_reason_of_extended_characters_is_cut_without_splitting_one() -> None:
    """200 个生僻字（每个算 2）的原因要截短，不能把一个字截成半个。
    截完以省略号结尾，长度不超过上限。
    """
    reason = "𠀀" * 200

    cut = cut_reason(reason)

    assert cut.endswith("…")
    assert reason_length(cut) <= REASON_MOST
    assert set(cut[:-1]) == {"𠀀"}
    cut.encode("utf-16-le")  # 不会留下半个字


def test_a_reason_of_exactly_256_units_is_not_cut() -> None:
    """原因正好 256 个单位时，不截。"""
    reason = "b" * 254 + "😀"
    assert reason_length(reason) == 256

    assert cut_reason(reason) == reason


# --- 算出一笔买卖的标记 ---


def test_the_total_worked_out_and_a_price_far_off_are_marked() -> None:
    """买 0.01 BTC、成交价 950，总数 9.50 是算出来的。
    总数标「程序算的」；成交价离市场价 64880 太远，标「可疑」。
    """
    check = check_price(Decimal("950"), "USDT", [BTC], Decimal(5))

    marks = marks_for(record(), check)

    assert [(mark.field, mark.kind) for mark in marks.marks] == [
        (Field.PRICE, MarkKind.SUSPICIOUS),
        (Field.TOTAL_VALUE, MarkKind.COMPUTED),
    ]
    reason = marks.on(Field.PRICE)
    assert reason is not None and reason.reason is not None
    assert reason.reason.startswith(FAR_REASON_START)


def test_a_price_worked_out_and_far_keeps_suspicious_with_the_other_reason_first() -> None:
    """成交价 95 是总数除以数量算出来的，又离市场价太远。
    成交价只留一个「可疑」标记，「算出来的」那条原因排前面。
    """
    check = check_price(Decimal("95"), "USDT", [BTC], Decimal(5))

    marks = marks_for(
        record(
            price=Decimal("95"), total=Decimal("950"), quantity=Decimal("10"), derived=Amount.PRICE
        ),
        check,
    )

    (mark,) = marks.marks
    assert mark.kind is MarkKind.SUSPICIOUS
    assert mark.reason is not None
    assert mark.reason.startswith("worked out as total ÷ quantity; " + FAR_REASON_START)


def test_two_reasons_too_long_together_are_cut_the_dropped_one_first() -> None:
    """两条原因合在一起太长时，先把「算出来的」那条截短，以省略号结尾。
    再接上「差得远」那条，总长不超过上限。
    """
    long_asset = "X" * 170
    market = MarketPrice(asset=long_asset, price=MoneyAmount(currency="USDT", amount=Decimal(100)))
    check = check_price(Decimal("1"), "USDT", [market], Decimal(5))

    marks = marks_for(
        record(
            coin=long_asset,
            price=Decimal("1"),
            total=Decimal("10"),
            quantity=Decimal("10"),
            derived=Amount.PRICE,
        ),
        check,
    )

    (mark,) = marks.marks
    assert mark.reason is not None
    assert reason_length(mark.reason) <= REASON_MOST
    dropped, _, own = mark.reason.partition("; ")
    assert own.startswith(FAR_REASON_START)
    assert dropped.endswith("…") and dropped.startswith("worked")


def test_moneys_guessed_and_an_asset_matched_are_assumed() -> None:
    """定价的钱、手续费币种，是从最近一笔 ETH 买卖（t-11，2026-11-19）推出来的。
    资产是把「以太坊」对到 ETH 的。这三个格子都标「推出来的」。
    """
    source = InferredFrom(
        trade_id="t-11",
        occurred=datetime(2026, 11, 19, 10, 5, tzinfo=_BUDAPEST),
        money="USDT",
        asset="ETH",
    )
    guessed = record(
        coin="ETH",
        inferred=frozenset({Inferred.QUOTE, Inferred.FEE_COIN}),
        inferred_from=source,
        picked="以太坊",
    )

    marks = marks_for(guessed, None, asset_name="Ethereum")

    found = {mark.field: mark for mark in marks.marks}
    assert found[Field.QUOTE_ASSET_ID].kind is MarkKind.INFERRED
    assert found[Field.FEE_ASSET_ID].kind is MarkKind.INFERRED
    assert "t-11, 2026-11-19" in (found[Field.QUOTE_ASSET_ID].reason or "")
    assert found[Field.ASSET_ID].kind is MarkKind.INFERRED
    assert '"以太坊" was matched to ETH (Ethereum)' in (found[Field.ASSET_ID].reason or "")


def test_nothing_said_by_the_user_is_marked() -> None:
    """买卖里每一项都是用户自己说的时，一个标记也没有。"""
    assert marks_for(record(derived=None), None).marks == ()


# --- 标记发出前的把关 ---


def test_a_cell_not_sent_keeps_only_a_suspicious_mark_and_the_time_none() -> None:
    """没发出去的格子，只留「可疑」标记，别的标记丢掉。
    时间那一格的标记不留，发出去的格子的标记照留。
    """
    marks = TradeMarks(
        marks=(
            FieldMark(Field.OCCURRED_TIME, MarkKind.SUSPICIOUS, "odd"),
            FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, "said 0"),
            FieldMark(Field.TOTAL_VALUE, MarkKind.COMPUTED, "worked out"),
            FieldMark(Field.FEE_ASSET_ID, MarkKind.INFERRED, "assumed"),
            FieldMark(Field.QUANTITY, MarkKind.COMPUTED, "worked out"),
        )
    )

    wire = tuple(mark.as_dict() for mark in sent_marks(marks, frozenset({Field.QUANTITY})))

    assert wire == (
        {"field": "price", "kind": "suspicious", "reason": "said 0"},
        {"field": "quantity", "kind": "computed", "reason": "worked out"},
    )
    assert all(set(mark) == {"field", "kind", "reason"} for mark in wire)
