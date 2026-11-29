"""这个文件测一笔买卖的三种形状：发生的时间（`OccurredTime`）、草稿（`TradeDraft`）、
完成的记录（`TradeRecord`）。
测它们各自存什么、拒绝什么、能不能改。
它存在是为了防时间记错。
偏移和时区对不上、比秒更细的部分没拒绝，都算出错。
将来的时间没认出来，或者记错是哪一天，也算出错。
所有数额都是编的。
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.trade import (
    NOT_ZONE_NAMES,
    Amount,
    OccurredTime,
    Side,
    TimePrecision,
    TradeDraft,
    TradeRecord,
)

BUDAPEST = "Europe/Budapest"
BUDAPEST_ZONE = ZoneInfo(BUDAPEST)


def moment(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
    microsecond: int = 0,
    *,
    fold: int = 0,
) -> datetime:
    """这个函数造一个布达佩斯墙上钟点的时刻，没给的小时、分、秒、微秒补 0。"""
    return datetime(
        year, month, day, hour, minute, second, microsecond, tzinfo=BUDAPEST_ZONE, fold=fold
    )


# --- 账本用的名字 -----------------------------------------------------------


def test_enumerations_carry_the_words_the_ledger_writes() -> None:
    """买卖方向、时间精度、三个数的名字，写进账本的字眼恰好是：buy 和 sell；day、minute、
    second；
    quantity、price、total。"""
    assert [side.value for side in Side] == ["buy", "sell"]
    assert [precision.value for precision in TimePrecision] == ["day", "minute", "second"]
    assert [amount.value for amount in Amount] == ["quantity", "price", "total"]


# --- 买卖发生的时间 ---------------------------------------------------------


def test_day_precision_holds_a_date() -> None:
    """精度是天时，存一个日期；买卖那天就是这个日期，时区名保留。"""
    occurred = OccurredTime(date(2026, 10, 3), TimePrecision.DAY, BUDAPEST)

    assert occurred.value == date(2026, 10, 3)
    assert occurred.calendar_date == date(2026, 10, 3)
    assert occurred.time_zone == BUDAPEST


def test_minute_precision_holds_a_moment_with_its_zone() -> None:
    """精度是分钟时，存一个时刻：布达佩斯 2026-10-04 09:40，等于 UTC 的 07:40；
    买卖那天是 10 月 4 日。"""
    occurred = OccurredTime(moment(2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST)

    assert occurred.value == datetime(2026, 10, 4, 7, 40, tzinfo=timezone.utc)
    assert occurred.calendar_date == date(2026, 10, 4)


def test_second_precision_keeps_the_seconds() -> None:
    """精度是秒时，秒保留下来：09:40:17 的秒还是 17。"""
    occurred = OccurredTime(moment(2026, 10, 4, 9, 40, 17), TimePrecision.SECOND, BUDAPEST)

    assert isinstance(occurred.value, datetime)
    assert occurred.value.second == 17


def test_calendar_date_is_the_date_on_the_wall_clock_not_the_utc_date() -> None:
    """布达佩斯 2026-10-04 00:30，换成 UTC 是 10 月 3 日，但买卖那天按布达佩斯墙上钟点算，
    是 10 月 4 日。"""
    occurred = OccurredTime(moment(2026, 10, 4, 0, 30), TimePrecision.MINUTE, BUDAPEST)

    assert occurred.value.astimezone(timezone.utc).date() == date(2026, 10, 3)
    assert occurred.calendar_date == date(2026, 10, 4)


def test_moment_written_with_a_plain_offset_is_accepted_when_the_offset_is_the_zone_s() -> None:
    """时刻带的是普通的 +02:00 偏移，布达佩斯那天正是 +02:00，所以收下。
    它和用布达佩斯时区造的是同一个时刻。"""
    summer = timezone(timedelta(hours=2))

    occurred = OccurredTime(
        datetime(2026, 10, 4, 9, 40, tzinfo=summer), TimePrecision.MINUTE, BUDAPEST
    )

    assert occurred.value == moment(2026, 10, 4, 9, 40)


def test_both_readings_of_a_repeated_hour_are_accepted_and_differ() -> None:
    """拨慢那天（2026-10-25）的 02:30 出现两次，两次都收下，相差 1 小时，先出现的更早，
    两者不相等。"""
    first = OccurredTime(moment(2026, 10, 25, 2, 30, fold=0), TimePrecision.MINUTE, BUDAPEST)
    second = OccurredTime(moment(2026, 10, 25, 2, 30, fold=1), TimePrecision.MINUTE, BUDAPEST)

    assert isinstance(first.value, datetime)
    assert isinstance(second.value, datetime)
    assert second.value - first.value == timedelta(hours=1)
    assert first.value < second.value
    assert first != second


def test_moment_is_kept_with_a_plain_fixed_offset() -> None:
    """时刻存成普通的固定偏移（+02:00），不存时区对象，写出来是 2026-10-04T09:40:00+02:00。"""
    occurred = OccurredTime(moment(2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST)

    assert isinstance(occurred.value, datetime)
    assert isinstance(occurred.value.tzinfo, timezone)
    assert occurred.value.utcoffset() == timedelta(hours=2)
    assert occurred.value.isoformat() == "2026-10-04T09:40:00+02:00"


def test_same_moment_given_with_either_kind_of_zone_object_is_equal() -> None:
    """同一个时刻，不论用布达佩斯时区对象还是用普通的 +02:00 偏移给出，存下来相等。"""
    summer = timezone(timedelta(hours=2))

    from_zone = OccurredTime(moment(2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST)
    from_offset = OccurredTime(
        datetime(2026, 10, 4, 9, 40, tzinfo=summer), TimePrecision.MINUTE, BUDAPEST
    )

    assert from_zone == from_offset


def test_day_precision_refuses_a_moment() -> None:
    """精度是天却给了带钟点的时刻，报 `ValueError`。"""
    with pytest.raises(ValueError, match="day"):
        OccurredTime(moment(2026, 10, 4, 9, 40), TimePrecision.DAY, BUDAPEST)


@pytest.mark.parametrize("precision", [TimePrecision.MINUTE, TimePrecision.SECOND])
def test_minute_and_second_precision_refuse_a_bare_date(precision: TimePrecision) -> None:
    """精度是分钟或秒却只给了日期，没有钟点，报 `ValueError`。"""
    with pytest.raises(ValueError, match="moment"):
        OccurredTime(date(2026, 10, 4), precision, BUDAPEST)


@pytest.mark.parametrize("precision", list(TimePrecision))
@pytest.mark.parametrize("value", ["2026-10-04", 20261004, None])
def test_value_that_is_neither_a_date_nor_a_moment_is_refused(
    value: object, precision: TimePrecision
) -> None:
    """给的值既不是日期也不是时刻（字符串、整数、`None`），三种精度都报 `TypeError`。"""
    with pytest.raises(TypeError, match="date"):
        OccurredTime(value, precision, BUDAPEST)  # type: ignore[arg-type]


def test_moment_without_an_offset_is_refused() -> None:
    """时刻不带偏移，报 `ValueError`。"""
    with pytest.raises(ValueError, match="offset"):
        OccurredTime(datetime(2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST)


@pytest.mark.parametrize("name", ["", "Mars/Olympus", "localtime", "+02:00", "Budapest time"])
def test_unknown_time_zone_name_is_refused(name: str) -> None:
    """时区名字不对（空字符串、`Mars/Olympus`、`localtime`、`+02:00`、`Budapest time`），
    报 `ValueError`。"""
    with pytest.raises(ValueError, match="time zone"):
        OccurredTime(date(2026, 10, 3), TimePrecision.DAY, name)


@pytest.mark.parametrize("name", ["Factory", "posixrules"])
def test_zone_database_files_that_are_no_zone_are_refused(name: str) -> None:
    """`Factory`、`posixrules` 不是时区，精度是天和精度是分钟都报 `ValueError`，
    说它不是时区名字。"""
    # Python 的时区数据库两个都读得到，账本运行时两个都不认。
    for value, precision in (
        (date(2026, 10, 3), TimePrecision.DAY),
        (datetime(2026, 10, 3, 9, 40, tzinfo=timezone.utc), TimePrecision.MINUTE),
    ):
        with pytest.raises(ValueError, match=f"not a time zone name: '{name}'"):
            OccurredTime(value, precision, name)


def test_the_names_that_are_no_zone_are_exactly_these() -> None:
    """不算时区的名字恰好是这三个：`localtime`、`Factory`、`posixrules`。"""
    assert frozenset({"localtime", "Factory", "posixrules"}) == NOT_ZONE_NAMES


def test_offset_that_disagrees_with_the_zone_is_refused() -> None:
    """偏移是上海的 +08:00，时区却是布达佩斯，对不上，报 `ValueError`。"""
    shanghai = timezone(timedelta(hours=8))

    with pytest.raises(ValueError, match="offset"):
        OccurredTime(datetime(2026, 10, 4, 9, 40, tzinfo=shanghai), TimePrecision.MINUTE, BUDAPEST)


def test_winter_offset_on_a_summer_day_is_refused() -> None:
    """2026-07-01 是夏令时，布达佩斯该是 +02:00；给了冬天的 +01:00，报 `ValueError`。"""
    winter = timezone(timedelta(hours=1))

    with pytest.raises(ValueError, match="offset"):
        OccurredTime(datetime(2026, 7, 1, 9, 40, tzinfo=winter), TimePrecision.MINUTE, BUDAPEST)


def test_wall_time_skipped_when_the_clocks_go_forward_is_refused() -> None:
    """拨快那天（2026-03-29）02:30 被跳过，布达佩斯没有这个钟点，报 `ValueError`。"""
    with pytest.raises(ValueError, match="offset"):
        OccurredTime(moment(2026, 3, 29, 2, 30), TimePrecision.MINUTE, BUDAPEST)


def test_minute_precision_refuses_seconds() -> None:
    """精度是分钟，时刻却带了 17 秒，比精度更细，报 `ValueError`。"""
    with pytest.raises(ValueError, match="finer"):
        OccurredTime(moment(2026, 10, 4, 9, 40, 17), TimePrecision.MINUTE, BUDAPEST)


@pytest.mark.parametrize("precision", [TimePrecision.MINUTE, TimePrecision.SECOND])
def test_fractions_of_a_second_are_refused(precision: TimePrecision) -> None:
    """精度是分钟或秒，时刻却带了不足一秒的零头，报 `ValueError`。"""
    with pytest.raises(ValueError, match="finer"):
        OccurredTime(moment(2026, 10, 4, 9, 40, 0, 500), precision, BUDAPEST)


# --- 时间是不是在将来 -------------------------------------------------------

NOON = datetime(2026, 10, 4, 12, 0, tzinfo=BUDAPEST_ZONE)
NO_GRACE = timedelta(0)


@pytest.mark.parametrize(
    ("occurred_at", "grace", "in_the_future"),
    [
        (moment(2026, 10, 4, 11, 59), NO_GRACE, False),
        (moment(2026, 10, 4, 12, 0), NO_GRACE, False),
        (moment(2026, 10, 4, 12, 1), NO_GRACE, True),
        (moment(2026, 10, 4, 12, 1), timedelta(minutes=1), False),
        (moment(2026, 10, 4, 12, 2), timedelta(minutes=1), True),
    ],
)
def test_moment_is_in_the_future_when_it_is_more_than_the_grace_after_now(
    occurred_at: datetime, grace: timedelta, *, in_the_future: bool
) -> None:
    """时刻比现在晚超过允许的范围才算将来。现在是 12:00，允许 0 时 12:01 就是将来。
    允许 1 分钟时，12:01 不算将来，12:02 算。
    """
    occurred = OccurredTime(occurred_at, TimePrecision.MINUTE, BUDAPEST)

    assert occurred.is_in_the_future(NOON, grace) is in_the_future


@pytest.mark.parametrize(
    ("day", "in_the_future"),
    [(date(2026, 10, 3), False), (date(2026, 10, 4), False), (date(2026, 10, 5), True)],
)
def test_day_is_in_the_future_when_it_is_after_today_whatever_the_grace(
    day: date, *, in_the_future: bool
) -> None:
    """只记到天的时间，比今天晚才算将来，不管允许多少：10 月 3 日、4 日不算，10 月 5 日算。
    允许 0 和允许 3 天，结果一样。
    """
    occurred = OccurredTime(day, TimePrecision.DAY, BUDAPEST)

    assert occurred.is_in_the_future(NOON, NO_GRACE) is in_the_future
    assert occurred.is_in_the_future(NOON, timedelta(days=3)) is in_the_future


def test_today_is_read_in_the_zone_of_the_time_itself() -> None:
    """「今天」按买卖自己的时区算。现在是布达佩斯 10 月 4 日 23:30，10 月 5 日对布达佩斯是将来；
    对上海（这时已是 10 月 5 日早上）不是将来。
    """
    late_evening = datetime(2026, 10, 4, 23, 30, tzinfo=BUDAPEST_ZONE)
    fifth = date(2026, 10, 5)

    in_budapest = OccurredTime(fifth, TimePrecision.DAY, BUDAPEST)
    in_shanghai = OccurredTime(fifth, TimePrecision.DAY, "Asia/Shanghai")

    assert in_budapest.is_in_the_future(late_evening, NO_GRACE)
    assert not in_shanghai.is_in_the_future(late_evening, NO_GRACE)


def test_future_test_refuses_a_now_without_an_offset() -> None:
    """传进去的「现在」不带偏移，报 `ValueError`。"""
    occurred = OccurredTime(date(2026, 10, 3), TimePrecision.DAY, BUDAPEST)

    with pytest.raises(ValueError, match="offset"):
        occurred.is_in_the_future(datetime(2026, 10, 4, 12, 0), NO_GRACE)


def test_occurred_time_cannot_be_changed() -> None:
    """造好的发生时间不能再改，改时区名会报 `FrozenInstanceError`。"""
    occurred = OccurredTime(date(2026, 10, 3), TimePrecision.DAY, BUDAPEST)

    with pytest.raises(dataclasses.FrozenInstanceError):
        occurred.time_zone = "UTC"  # type: ignore[misc]


# --- 草稿 -------------------------------------------------------------------


def test_every_field_of_a_draft_may_be_blank() -> None:
    """什么都不填也能造一份草稿：除了 `derived` 和 `inferred`，每个字段都是 `None`；
    `derived` 是空集合。"""
    draft = TradeDraft()

    blank = [
        field.name
        for field in dataclasses.fields(draft)
        if field.name not in ("derived", "inferred")
    ]
    assert [getattr(draft, name) for name in blank] == [None] * len(blank)
    assert draft.derived == frozenset()


def test_draft_fields_are_the_ones_later_steps_rely_on() -> None:
    """草稿的字段恰好是后面几步靠着用的这 16 个，顺序也不变：加、减、改名都会让这条变红。"""
    assert [field.name for field in dataclasses.fields(TradeDraft)] == [
        "side",
        "coin",
        "quantity",
        "price",
        "total",
        "quote",
        "fee",
        "fee_coin",
        "occurred",
        "platform",
        "note",
        "raw_text",
        "derived",
        "inferred",
        "inferred_from",
        "picked",
    ]


def test_draft_is_filled_by_keyword_only() -> None:
    """草稿只能按名字填，直接按位置传一个值会报 `TypeError`。"""
    with pytest.raises(TypeError):
        TradeDraft(Side.BUY)  # type: ignore[misc]


def test_draft_cannot_be_changed_but_can_be_copied_with_new_values() -> None:
    """草稿造好后不能改，改币种会报 `FrozenInstanceError`；可以复制一份并换几个值。"""
    draft = TradeDraft(coin="BTC")

    with pytest.raises(dataclasses.FrozenInstanceError):
        draft.coin = "ETH"  # type: ignore[misc]
    assert dataclasses.replace(draft, fee=Decimal(0)) == TradeDraft(coin="BTC", fee=Decimal(0))


def test_stated_amount_is_what_was_said() -> None:
    """草稿的三个数里，说了的就给出说的值（数量 0.02、成交价 94900），没说的（成交金额）
    给 `None`。"""
    draft = TradeDraft(quantity=Decimal("0.02"), price=Decimal("94900"))

    assert draft.stated(Amount.QUANTITY) == Decimal("0.02")
    assert draft.stated(Amount.PRICE) == Decimal("94900")
    assert draft.stated(Amount.TOTAL) is None


def test_amount_marked_as_derived_does_not_count_as_stated() -> None:
    """成交金额 1898 标成算出来的，就不算用户说的：`stated` 给 `None`，数量仍是说的 0.02。"""
    draft = TradeDraft(
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        total=Decimal("1898"),
        derived=frozenset({Amount.TOTAL}),
    )

    assert draft.total == Decimal("1898")
    assert draft.stated(Amount.TOTAL) is None
    assert draft.stated(Amount.QUANTITY) == Decimal("0.02")


@pytest.mark.parametrize("field", ["quantity", "price", "total", "fee"])
@pytest.mark.parametrize("value", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_draft_refuses_a_number_that_is_not_finite(field: str, value: str) -> None:
    """数量、成交价、成交金额、手续费任何一个是 `NaN` 或无穷大，报 `ValueError`，
    说明是哪个字段。"""
    with pytest.raises(ValueError, match=field):
        TradeDraft(**{field: Decimal(value)})  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["quantity", "price", "total", "fee"])
@pytest.mark.parametrize("value", [0.02, 1, "0.02"])
def test_draft_refuses_a_number_that_is_not_an_exact_decimal(field: str, value: object) -> None:
    """数量、成交价、成交金额、手续费不是精确小数（浮点数 0.02、整数 1、字符串 "0.02"），
    报 `TypeError`，说明是哪个字段。"""
    with pytest.raises(TypeError, match=field):
        TradeDraft(**{field: value})  # type: ignore[arg-type]


# --- 完成的记录 -------------------------------------------------------------


def record() -> TradeRecord:
    """这个函数造一笔完成的记录：买入 0.02 个 BTC，成交价 94900，成交金额 1898（算出来的），
    手续费 2 USDT。"""
    return TradeRecord(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        total=Decimal("1898"),
        quote="USDT",
        derived=Amount.TOTAL,
        fee=Decimal("2"),
        fee_coin="USDT",
        occurred=OccurredTime(moment(2026, 10, 4, 9, 40), TimePrecision.MINUTE, BUDAPEST),
        raw_text="9:40 bought 0.02 BTC at 94900, fee 2 USDT",
    )


def test_record_keeps_what_it_was_built_with() -> None:
    """完成的记录保留造它时给的值：买卖方向是买，成交金额标成算出来的。
    平台和备注没给，就是 `None`。"""
    built = record()

    assert built.side is Side.BUY
    assert built.derived is Amount.TOTAL
    assert built.platform is None
    assert built.note is None


def test_record_cannot_be_changed() -> None:
    """完成的记录造好后不能改，改成交价会报 `FrozenInstanceError`。"""
    built = record()

    with pytest.raises(dataclasses.FrozenInstanceError):
        built.price = Decimal("1")  # type: ignore[misc]


def test_record_is_filled_by_keyword_only() -> None:
    """完成的记录只能按名字填，按位置传值会报 `TypeError`。"""
    with pytest.raises(TypeError):
        TradeRecord(Side.BUY, "BTC")  # type: ignore[call-arg,misc]
