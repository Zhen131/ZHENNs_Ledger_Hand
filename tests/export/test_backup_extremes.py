"""这个文件测时间的两头：检查收下的买卖，导出要么写出，要么说明原因拒绝，从不崩溃。
测试走到 `datetime` 能装下的边界：公元 1 年 1 月 1 日和 9999 年 12 月 31 日。
每个时区、精度到天、到分钟、到秒都试，记账时刻的两端也试。
它存在是为了防极早、极晚的时间在换算时区时越出年份范围，让导出报异常。
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import DraftProblems, Violation, check_draft
from ledger_hand.export.backup import ExportProblem, ExportRefused, export_backup
from ledger_hand.export.file_name import backup_file_name
from tests.export.samples import APP_NAME, APP_VERSION, EXPORTED_AT, zones_taken

ZONES = zones_taken()
CREATED = datetime(2026, 10, 4, 7, 41, tzinfo=timezone.utc)
# 这个时刻够晚：UTC-09:59 到 UTC+14 的每个时区，9999 年 12 月 31 日都已开始。
# 也够早：没有一个时区的墙上时钟已越过 9999 年。
LATE_NOW = datetime(9999, 12, 31, 9, 59, tzinfo=timezone.utc)
EARLY_NOW = datetime(2026, 10, 4, 10, 0, tzinfo=timezone.utc)


def accepted(occurred: OccurredTime, now: datetime) -> TradeRecord | None:
    """这个函数返回检查把发生在 `occurred` 的一笔普通买入变成的记录；检查不收就返回 `None`。"""
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("1"),
        price=Decimal("1"),
        fee=Decimal("0"),
        occurred=occurred,
        raw_text=f"1 BTC at {occurred.value} in {occurred.time_zone}",
    )
    result = check_draft(draft, BUILT_IN_ASSETS, now)
    return result if isinstance(result, TradeRecord) else None


def violations(occurred: OccurredTime, now: datetime) -> tuple[Violation, ...]:
    """这个函数返回同样的买入在 `occurred` 违反的规矩，用检查给它们起的名字；检查必须是拒绝。"""
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("1"),
        price=Decimal("1"),
        fee=Decimal("0"),
        occurred=occurred,
        raw_text=f"1 BTC at {occurred.value} in {occurred.time_zone}",
    )
    result = check_draft(draft, BUILT_IN_ASSETS, now)
    assert isinstance(result, DraftProblems), result
    return result.violations


def built_past_the_check(occurred: OccurredTime) -> TradeRecord:
    """这个函数造同样的买入的记录，发生在草稿检查会拒的时间，绕过了检查。

    导出对带秒的偏移也会再拒一次，当作第二道保险；这是走到那道保险的办法。
    """
    record = accepted(OccurredTime(date(1, 1, 1), TimePrecision.DAY, occurred.time_zone), EARLY_NOW)
    assert record is not None
    raw_text = f"1 BTC at {occurred.value} in {occurred.time_zone}"
    return dataclasses.replace(record, occurred=occurred, raw_text=raw_text)


def saved(records: list[TradeRecord]) -> list[StoredTrade]:
    """这个函数把记录按顺序存成买卖，编号是 t0000、t0001 这样往下排。"""
    return [
        StoredTrade(id=f"t{place:04d}", record=record, created_at=CREATED, updated_at=CREATED)
        for place, record in enumerate(records)
    ]


def export(trades: list[StoredTrade], **changes: Any) -> str | ExportRefused:
    """这个函数导出 `trades`：今天是 9999 年 12 月 31 日，`changes` 里的项覆盖默认的参数。"""
    arguments: dict[str, Any] = {
        "exported_at": EXPORTED_AT,
        "today": date(9999, 12, 31),
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
    }
    arguments.update(changes)
    return export_backup(trades, BUILT_IN_TABLE, **arguments)


def instant(occurred: OccurredTime) -> timedelta:
    """这个函数独立算出一笔买卖发生的位置：墙上时间减去偏移，用来核对导出的排序。"""
    if isinstance(occurred.value, datetime):
        wall, offset = occurred.value.replace(tzinfo=None), occurred.value.utcoffset()
    else:
        wall = datetime.combine(occurred.value, time())
        offset = ZoneInfo(occurred.time_zone).utcoffset(wall)
    assert offset is not None
    return wall - datetime.min - offset


def assert_exported_in_order(trades: list[StoredTrade], text: str | ExportRefused) -> None:
    """这个函数断言导出成功，写出的编号和 `trades` 一样，并且按发生的先后、再按编号排。"""
    assert isinstance(text, str), text
    written = [entry["id"] for entry in json.loads(text)["ledgerData"]["trades"]]
    by_id = {trade.id: trade for trade in trades}
    assert sorted(written) == sorted(by_id)
    keys = [(instant(by_id[identifier].record.occurred), identifier) for identifier in written]
    assert keys == sorted(keys)


# --- 最早的一天 --------------------------------------------------------------


def test_the_first_day_there_is_exports_in_every_zone() -> None:
    """公元 1 年 1 月 1 日只记到天的买卖，在每个时区各一笔，都能一起导出，并按先后排好。"""
    records = [
        accepted(OccurredTime(date(1, 1, 1), TimePrecision.DAY, zone), EARLY_NOW) for zone in ZONES
    ]
    assert all(record is not None for record in records)
    trades = saved([record for record in records if record is not None])

    assert_exported_in_order(trades, export(trades))


@pytest.mark.parametrize(
    "zone", ["Asia/Tokyo", "Europe/Budapest", "Etc/GMT-14", "Pacific/Kiritimati"]
)
def test_the_first_day_east_of_utc_exports_alone(zone: str) -> None:
    """东京、布达佩斯、UTC+14、基里巴斯四个时区，各自单独导出一笔。
    买卖发生在公元 1 年 1 月 1 日，文件里日期原样写成 0001-01-01。
    """
    record = accepted(OccurredTime(date(1, 1, 1), TimePrecision.DAY, zone), EARLY_NOW)
    assert record is not None

    text = export(saved([record]))

    assert isinstance(text, str)
    assert json.loads(text)["ledgerData"]["trades"][0]["occurredAt"] == "0001-01-01"


@pytest.mark.parametrize("precision", [TimePrecision.MINUTE, TimePrecision.SECOND])
def test_the_earliest_moments_in_every_zone_are_exported_or_refused_never_failed_on(
    precision: TimePrecision,
) -> None:
    """公元 1 年 1 月 2 日中午，每个时区各一笔，精度分别是分钟和秒。
    偏移带秒的时区，草稿检查拒绝，导出也拒绝，原因是偏移不是整数分钟。
    偏移是整数分钟的时区，导出写出，并按先后排好。
    """
    second = 1 if precision is TimePrecision.SECOND else 0
    records = []
    for zone in ZONES:
        # 取这个时区墙上时钟的公元 1 年 1 月 2 日中午。
        # 那时大多数时区的偏移带秒。
        local = datetime(1, 1, 2, 12, 0, second, tzinfo=ZoneInfo(zone))
        occurred = OccurredTime(local, precision, zone)
        record = accepted(occurred, EARLY_NOW)
        if occurred.value.utcoffset() % timedelta(minutes=1):
            # 草稿检查会拒，并点名是偏移带秒；这里绕过检查造出记录。
            assert record is None, zone
            assert violations(occurred, EARLY_NOW) == (Violation.OFFSET_HAS_SECONDS,), zone
            record = built_past_the_check(occurred)
        else:
            assert record is not None, zone
        records.append(record)
    trades = saved(records)
    whole = [
        trade
        for trade in trades
        if not trade.record.occurred.value.utcoffset() % timedelta(minutes=1)  # type: ignore[union-attr]
    ]
    unwritable = {trade.id for trade in trades} - {trade.id for trade in whole}

    refused = export(trades)
    assert isinstance(refused, ExportRefused)
    assert {issue.problem for issue in refused.issues} == {ExportProblem.OFFSET_NOT_WHOLE_MINUTES}
    assert {issue.subject for issue in refused.issues} == unwritable
    assert_exported_in_order(whole, export(whole))


# --- 最晚的一天 --------------------------------------------------------------


def test_the_last_day_there_is_exports_in_every_zone_the_check_accepts_it_in() -> None:
    """9999 年 12 月 31 日只记到天的买卖，在检查收下它的时区各一笔，能一起导出。
    检查收下的时区多于一半，导出按先后排好。
    """
    records = [
        accepted(OccurredTime(date(9999, 12, 31), TimePrecision.DAY, zone), LATE_NOW)
        for zone in ZONES
    ]
    taken = [record for record in records if record is not None]
    assert len(taken) > len(ZONES) // 2
    trades = saved(taken)

    assert_exported_in_order(trades, export(trades))


@pytest.mark.parametrize("precision", [TimePrecision.MINUTE, TimePrecision.SECOND])
def test_the_latest_moments_in_every_zone_are_exported(precision: TimePrecision) -> None:
    """9999 年 12 月 30 日中午，每个时区各一笔，精度分别是分钟和秒（59 秒）。
    检查都收下，导出都能写出，并按先后排好。
    """
    second = 59 if precision is TimePrecision.SECOND else 0
    records = []
    for zone in ZONES:
        local = datetime(9999, 12, 30, 12, 0, second, tzinfo=ZoneInfo(zone))
        record = accepted(OccurredTime(local, precision, zone), LATE_NOW)
        assert record is not None, zone
        records.append(record)
    trades = saved(records)

    assert_exported_in_order(trades, export(trades))


# --- 记账时刻的两端 ----------------------------------------------------------


def test_bookkeeping_moments_at_both_ends_of_utc_are_written() -> None:
    """建立时刻取公元 1 年 1 月 1 日零点，修改时刻和导出时刻取 9999 年末尾，
    文件里分别写成 0001-01-01T00:00:00Z 和 9999-12-31T23:59:59Z。
    """
    record = accepted(OccurredTime(date(2026, 10, 1), TimePrecision.DAY, "UTC"), EARLY_NOW)
    assert record is not None
    first = datetime(1, 1, 1, tzinfo=timezone.utc)
    last = datetime(9999, 12, 31, 23, 59, 59, 999_999, tzinfo=timezone.utc)
    trade = StoredTrade(id="t", record=record, created_at=first, updated_at=last)

    text = export([trade], exported_at=last)

    assert isinstance(text, str)
    document = json.loads(text)
    assert document["exportedAt"] == "9999-12-31T23:59:59Z"
    entry = document["ledgerData"]["trades"][0]
    assert (entry["createdAt"], entry["updatedAt"]) == (
        "0001-01-01T00:00:00Z",
        "9999-12-31T23:59:59Z",
    )


@pytest.mark.parametrize(
    "moment",
    [
        datetime(1, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=1))),
        datetime(9999, 12, 31, 23, 30, tzinfo=timezone(timedelta(hours=-1))),
    ],
)
def test_a_moment_outside_the_years_utc_can_hold_is_refused_where_it_comes_in(
    moment: datetime,
) -> None:
    """这一刻换成 UTC 会越出年份范围：公元 1 年 1 月 1 日 00:30（东 1 区），
    或 9999 年 12 月 31 日 23:30（西 1 区）。
    存下买卖、导出、起文件名，三处都在它进来的地方报 ValueError。
    """
    record = accepted(OccurredTime(date(2026, 10, 1), TimePrecision.DAY, "UTC"), EARLY_NOW)
    assert record is not None
    fine = datetime(2026, 10, 4, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="outside the years UTC can hold"):
        StoredTrade(id="t", record=record, created_at=moment, updated_at=moment)
    with pytest.raises(ValueError, match="cannot be written in UTC"):
        export(saved([record]), exported_at=moment)
    with pytest.raises(ValueError, match="cannot be written in UTC"):
        backup_file_name(moment)
    assert isinstance(export(saved([record]), exported_at=fine), str)
