"""这个文件测一笔买卖在导出文件里的条目：账本要的字段、顺序和写法。
它存在是为了防字段多写少写、顺序错，防数字写成带指数的样子。
也防时间丢了自己的时区偏移和精度，让账本读不进去或读错。
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.numbers import write_number
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeRecord
from ledger_hand.export.trade_entry import trade_entry

BUDAPEST = "Europe/Budapest"

# 账本里一笔买卖的字段，按账本的顺序。
# 不含本程序从不写的三个：两个排序键和一条手续费规则。
LEDGER_TRADE_FIELDS = [
    "id",
    "occurredAt",
    "occurredTimeZone",
    "timePrecision",
    "type",
    "assetSymbol",
    "quantity",
    "price",
    "totalValue",
    "currency",
    "fee",
    "feeCurrency",
    "platform",
    "note",
    "rawText",
    "createdAt",
    "updatedAt",
]

RECORD = TradeRecord(
    side=Side.BUY,
    coin="BTC",
    quantity=Decimal("0.02"),
    price=Decimal("94900"),
    total=Decimal("1898"),
    quote="USDT",
    derived=None,
    fee=Decimal("2"),
    fee_coin="USDT",
    occurred=OccurredTime(
        datetime(2026, 10, 3, 21, 40, tzinfo=ZoneInfo(BUDAPEST)), TimePrecision.MINUTE, BUDAPEST
    ),
    raw_text="昨天晚上 9 点 40 买了 0.02 BTC，94900，手续费 2 USDT，我觉得要涨",
    platform="Binance",
    note="我觉得要涨",
)

CREATED = datetime(2026, 10, 4, 7, 41, tzinfo=timezone.utc)


def entry(**changes: object) -> dict[str, object]:
    """这个函数把 `RECORD` 按 `changes` 改过后，造出它在导出文件里的条目。"""
    record = dataclasses.replace(RECORD, **changes)  # type: ignore[arg-type]
    return trade_entry(
        StoredTrade(id="hand-trade-0001", record=record, created_at=CREATED, updated_at=CREATED)
    )


def test_a_full_trade_has_every_field_the_ledger_takes_in_its_order() -> None:
    """平台和备注都有的一笔买卖，条目里的 17 个字段齐全，顺序和账本一致。"""
    assert list(entry()) == LEDGER_TRADE_FIELDS


def test_a_full_trade_is_written_field_by_field() -> None:
    """买 0.02 个 BTC、成交价 94900、成交金额 1898、手续费 2 USDT，
    条目里每个字段的值都和预期一致，时间写成带 +02:00 的 21:40。
    """
    assert entry() == {
        "id": "hand-trade-0001",
        "occurredAt": "2026-10-03T21:40:00+02:00",
        "occurredTimeZone": BUDAPEST,
        "timePrecision": "minute",
        "type": "buy",
        "assetSymbol": "BTC",
        "quantity": "0.02",
        "price": "94900",
        "totalValue": "1898",
        "currency": "USDT",
        "fee": "2",
        "feeCurrency": "USDT",
        "platform": "Binance",
        "note": "我觉得要涨",
        "rawText": "昨天晚上 9 点 40 买了 0.02 BTC，94900，手续费 2 USDT，我觉得要涨",
        "createdAt": "2026-10-04T07:41:00Z",
        "updatedAt": "2026-10-04T07:41:00Z",
    }


@pytest.mark.parametrize(
    ("changes", "left_out"),
    [
        ({"platform": None}, {"platform"}),
        ({"note": None}, {"note"}),
        ({"platform": None, "note": None}, {"platform", "note"}),
        ({"platform": "", "note": ""}, {"platform", "note"}),
    ],
)
def test_a_platform_or_note_that_is_not_there_is_left_out_altogether(
    changes: dict[str, object], left_out: set[str]
) -> None:
    """平台、备注没写（`None`）就整个字段不出现。
    平台和备注都是空字符串时也不出现，其余字段的顺序不变。
    """
    written = entry(**changes)

    assert list(written) == [name for name in LEDGER_TRADE_FIELDS if name not in left_out]


def test_a_sale_is_written_as_a_sale() -> None:
    """卖出的买卖，条目里的 `type` 写成 `sell`。"""
    assert entry(side=Side.SELL)["type"] == "sell"


@pytest.mark.parametrize(
    ("occurred", "at", "precision"),
    [
        (OccurredTime(date(2026, 10, 2), TimePrecision.DAY, BUDAPEST), "2026-10-02", "day"),
        (
            OccurredTime(
                datetime(2026, 10, 4, 9, 15, 30, tzinfo=ZoneInfo(BUDAPEST)),
                TimePrecision.SECOND,
                BUDAPEST,
            ),
            "2026-10-04T09:15:30+02:00",
            "second",
        ),
        (
            OccurredTime(
                datetime(2026, 1, 15, 9, 15, tzinfo=ZoneInfo(BUDAPEST)),
                TimePrecision.MINUTE,
                BUDAPEST,
            ),
            "2026-01-15T09:15:00+01:00",
            "minute",
        ),
        (
            OccurredTime(
                datetime(2026, 10, 1, 14, 5, tzinfo=ZoneInfo("Asia/Shanghai")),
                TimePrecision.MINUTE,
                "Asia/Shanghai",
            ),
            "2026-10-01T14:05:00+08:00",
            "minute",
        ),
    ],
)
def test_the_time_keeps_its_own_offset_zone_and_precision(
    occurred: OccurredTime, at: str, precision: str
) -> None:
    """买卖的时间保留自己的时区名、精度和偏移，不换成 UTC。
    四组：只到天的，到秒的，布达佩斯冬令时（+01:00）的，上海（+08:00）的。
    """
    written = entry(occurred=occurred)

    assert written["occurredAt"] == at
    assert written["occurredTimeZone"] == occurred.time_zone
    assert written["timePrecision"] == precision


@pytest.mark.parametrize(
    ("field", "name", "value"),
    [
        ("quantity", "quantity", "0.000000033"),
        ("quantity", "quantity", "12345678901234567890.123456789012345678"),
        ("price", "price", "1E+3"),
        ("price", "price", "94900.00"),
        ("total", "totalValue", "0.000000000000000001"),
        ("fee", "fee", "0"),
        ("fee", "fee", "0.00001"),
    ],
)
def test_numbers_are_written_as_the_ledger_takes_them(field: str, name: str, value: str) -> None:
    """数量、成交价、成交金额、手续费都用 `write_number` 的写法：是文字，不带指数 E。
    例如数量 0.000000033，成交价 1E+3，成交金额 0.000000000000000001。
    """
    written = entry(**{field: Decimal(value)})[name]

    assert written == write_number(Decimal(value))
    assert isinstance(written, str)
    assert "E" not in written


def test_a_fee_in_a_coin_names_that_coin() -> None:
    """手续费 0.0001 个 BTC，条目里手续费写 0.0001，手续费币种写 BTC。"""
    written = entry(fee=Decimal("0.0001"), fee_coin="BTC")

    assert written["fee"] == "0.0001"
    assert written["feeCurrency"] == "BTC"


def test_the_bookkeeping_moments_are_written_in_utc_to_the_second() -> None:
    """条目的建立时刻和修改时刻写成 UTC、到秒。
    布达佩斯 09:41:07.5 写成 07:41:07Z，上海 10 月 5 日 01:00 写成 10 月 4 日 17:00:00Z。
    """
    created = datetime(2026, 10, 4, 9, 41, 7, 500_000, tzinfo=ZoneInfo(BUDAPEST))
    updated = datetime(2026, 10, 5, 1, 0, tzinfo=ZoneInfo("Asia/Shanghai"))

    written = trade_entry(
        StoredTrade(id="t", record=RECORD, created_at=created, updated_at=updated)
    )

    assert written["createdAt"] == "2026-10-04T07:41:07Z"
    assert written["updatedAt"] == "2026-10-04T17:00:00Z"


def test_the_original_text_is_written_exactly_as_it_was() -> None:
    """原话里的空格、制表符、表情符号和换行，条目里原样保留，不去掉首尾空白。"""
    raw = "  买了\t0.02 BTC \N{GRINNING FACE}\n第二行  "

    assert entry(raw_text=raw)["rawText"] == raw
