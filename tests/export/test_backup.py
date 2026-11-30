"""这个文件测整个导出：外层字段、两个有内容的列表、拒绝导出的情况、写出来的文字。
它存在是为了防导出的文件和账本要的备份格式对不上。
也防不该导出的买卖被悄悄写进去，防同样的买卖因为顺序不同，写出不同的字节。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.coins import BUILT_IN_TABLE, CoinTable
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft
from ledger_hand.export.backup import (
    BACKUP_FORMAT_VERSION,
    LEDGER_LIMITS,
    LEDGER_SCHEMA_VERSION,
    ExportIssue,
    ExportLimits,
    ExportProblem,
    ExportRefused,
    export_backup,
)
from tests.export.samples import (
    APP_NAME,
    APP_VERSION,
    EXPORTED_AT,
    TODAY,
    golden_trades,
    saved,
)

BUDAPEST = "Europe/Budapest"


def draft(**changes: Any) -> TradeDraft:
    """这个函数造一份能通过检查的买入草稿：买 0.01 个 BTC，成交价 95000，`changes` 里的项再覆盖。"""
    fields: dict[str, Any] = {
        "side": Side.BUY,
        "coin": "BTC",
        "quantity": Decimal("0.01"),
        "price": Decimal("95000"),
        "fee": Decimal("0"),
        "occurred": OccurredTime(date(2026, 10, 1), TimePrecision.DAY, BUDAPEST),
        "raw_text": "买了 0.01 BTC，95000",
    }
    fields.update(changes)
    return TradeDraft(**fields)


def trade(identifier: str, coins: CoinTable = BUILT_IN_TABLE, **changes: Any) -> StoredTrade:
    """这个函数造一笔编号为 `identifier` 的已存买入，`changes` 里的项覆盖草稿的默认值。"""
    return saved(identifier, draft(**changes), coins)


def minute(day: int, hour: int, minute: int, zone: str = BUDAPEST) -> OccurredTime:
    """这个函数造 2026 年 10 月 `day` 日 `hour` 点 `minute` 分的发生时间，精度到分钟。"""
    moment = datetime(2026, 10, day, hour, minute, tzinfo=ZoneInfo(zone))
    return OccurredTime(moment, TimePrecision.MINUTE, zone)


def on(day: int, zone: str = BUDAPEST) -> OccurredTime:
    """这个函数造 2026 年 10 月 `day` 日的发生时间，只记到天。"""
    return OccurredTime(date(2026, 10, day), TimePrecision.DAY, zone)


def export(trades: Iterable[StoredTrade], coins: CoinTable = BUILT_IN_TABLE) -> str | ExportRefused:
    """这个函数用固定的导出时刻、今天和程序名版本，导出 `trades`。"""
    return export_backup(
        trades,
        coins,
        exported_at=EXPORTED_AT,
        today=TODAY,
        app_name=APP_NAME,
        app_version=APP_VERSION,
    )


def document(trades: list[StoredTrade], coins: CoinTable = BUILT_IN_TABLE) -> dict[str, Any]:
    """这个函数导出 `trades` 并把文字读成字典，导出被拒就让测试失败。"""
    text = export(trades, coins)
    assert isinstance(text, str), text
    parsed = json.loads(text)
    assert isinstance(parsed, dict)
    return parsed


def refusal(
    trades: list[StoredTrade], coins: CoinTable = BUILT_IN_TABLE
) -> tuple[ExportIssue, ...]:
    """这个函数导出 `trades`，返回被拒的每条原因；没被拒就让测试失败。"""
    result = export(trades, coins)
    assert isinstance(result, ExportRefused), result
    return result.issues


# --- 外层字段和六个列表 -------------------------------------------------------


def test_the_format_versions_are_those_of_the_ledger_this_program_writes_for() -> None:
    """备份格式版本是 3，账本数据版本是 5。"""
    assert BACKUP_FORMAT_VERSION == 3
    assert LEDGER_SCHEMA_VERSION == 5


def test_the_outside_has_the_ledger_s_five_fields_in_its_order() -> None:
    """外层有账本要的五个字段，顺序一致。
    版本号是 3 和 5，appVersion 是 ledger-hand-0.1.0，导出时刻是 2026-10-04T08:00:00Z。
    """
    written = document([trade("t1")])

    assert list(written) == [
        "backupFormatVersion",
        "appVersion",
        "exportedAt",
        "ledgerSchemaVersion",
        "ledgerData",
    ]
    assert written["backupFormatVersion"] == 3
    assert written["appVersion"] == "ledger-hand-0.1.0"
    assert written["exportedAt"] == "2026-10-04T08:00:00Z"
    assert written["ledgerSchemaVersion"] == 5


def test_the_ledger_data_has_its_version_and_six_lists_four_of_them_empty() -> None:
    """账本数据里先是版本号 5，再是六个列表。
    币卡和买卖各一条，现金、转移、市场价记录、手续费规则四个列表是空的。
    """
    data = document([trade("t1")])["ledgerData"]

    assert list(data) == [
        "schemaVersion",
        "assets",
        "trades",
        "cashEvents",
        "assetTransfers",
        "priceSnapshots",
        "feeRules",
    ]
    assert data["schemaVersion"] == 5
    assert len(data["assets"]) == 1
    assert len(data["trades"]) == 1
    for name in ("cashEvents", "assetTransfers", "priceSnapshots", "feeRules"):
        assert data[name] == []


def test_the_export_moment_is_written_in_utc_to_the_second() -> None:
    """布达佩斯 10:00:59.9 导出，导出时刻写成 08:00:59Z，不足一秒的丢掉。"""
    moment = datetime(2026, 10, 4, 10, 0, 59, 900_000, tzinfo=ZoneInfo(BUDAPEST))

    text = export_backup(
        [trade("t1")],
        BUILT_IN_TABLE,
        exported_at=moment,
        today=TODAY,
        app_name="a",
        app_version="1",
    )

    assert isinstance(text, str)
    assert json.loads(text)["exportedAt"] == "2026-10-04T08:00:59Z"


# --- 哪些币有币卡 ------------------------------------------------------------


def test_every_coin_traded_and_every_fee_coin_but_usdt_gets_one_card_in_symbol_order() -> None:
    """五笔买卖用到 BTC、ETH、SOL，手续费有用 BNB、USDT 付的，也有用 SOL 本身付的。
    币卡只有 BNB、BTC、ETH、SOL 各一张，USDT 没有，按符号排序。
    """
    trades = [
        trade("t1", coin="SOL", fee=Decimal("0.01"), fee_coin="BNB"),
        trade("t2", coin="BTC", fee=Decimal("1"), fee_coin="USDT"),
        trade("t3", coin="SOL", fee=Decimal("0.001"), fee_coin="SOL"),
        trade("t4", coin="ETH", fee=Decimal("0")),
        trade("t5", coin="BTC", fee=Decimal("0.0001"), fee_coin="BNB"),
    ]

    assets = document(trades)["ledgerData"]["assets"]

    assert [card["symbol"] for card in assets] == ["BNB", "BTC", "ETH", "SOL"]
    assert [card["id"] for card in assets] == [
        "asset-hand-bnb",
        "asset-hand-btc",
        "asset-hand-eth",
        "asset-hand-sol",
    ]


def test_a_coin_the_user_confirmed_gets_a_card_with_its_symbol_as_name() -> None:
    """用户确认的新币 newcoin 有一张币卡，全名写成符号 NEWCOIN，市场留空。"""
    coins = BUILT_IN_TABLE.with_confirmed("newcoin")

    (card,) = document([trade("t1", coins, coin="newcoin")], coins)["ledgerData"]["assets"]

    assert card["name"] == "NEWCOIN"
    assert card["binanceMapping"] is None


# --- 买卖的先后 --------------------------------------------------------------


def test_trades_come_in_the_order_they_happened() -> None:
    """三笔买卖按发生的先后写出：10 月 1 日 09:00、2 日 23:59、3 日 12:00。"""
    trades = [
        trade("a", occurred=minute(3, 12, 0)),
        trade("b", occurred=minute(1, 9, 0)),
        trade("c", occurred=minute(2, 23, 59)),
    ]

    written = document(trades)["ledgerData"]["trades"]

    assert [entry["id"] for entry in written] == ["b", "c", "a"]


def test_a_trade_known_only_to_the_day_comes_at_the_start_of_that_day_in_its_own_zone() -> None:
    """只记到天的买卖，排在它自己时区那天的零点。
    10 月 3 日零点，换成 UTC 在布达佩斯是 2 日 22:00，在上海是 2 日 16:00。
    """
    trades = [
        trade("budapest-day", occurred=on(3)),
        trade("shanghai-day", occurred=on(3, "Asia/Shanghai")),
        trade("budapest-just-after-midnight", occurred=minute(3, 0, 1)),
        trade("budapest-evening-before", occurred=minute(2, 23, 0)),
    ]

    written = document(trades)["ledgerData"]["trades"]

    assert [entry["id"] for entry in written] == [
        "shanghai-day",
        "budapest-evening-before",
        "budapest-day",
        "budapest-just-after-midnight",
    ]


def test_trades_at_the_same_instant_come_in_the_order_of_their_identifiers() -> None:
    """发生在同一刻的买卖，按编号排：b、k、m。
    上海 16:00 和布达佩斯 10:00 是同一刻。
    """
    same = minute(2, 10, 0)
    trades = [
        trade("m", occurred=same),
        trade("b", occurred=minute(2, 16, 0, "Asia/Shanghai")),
        trade("k", occurred=same),
    ]

    written = document(trades)["ledgerData"]["trades"]

    assert [entry["id"] for entry in written] == ["b", "k", "m"]


# --- 同样的买卖，同样的字节 --------------------------------------------------


def test_the_same_trades_in_any_order_give_the_same_bytes() -> None:
    """黄金样例的四笔买卖，倒过来、前后两半对调、隔一个取一个重排，导出的字节都不变。"""
    trades = golden_trades()
    first = export(trades)
    assert isinstance(first, str)

    for order in (list(reversed(trades)), trades[2:] + trades[:2], trades[1::2] + trades[::2]):
        again = export(order)
        assert isinstance(again, str)
        assert again.encode("utf-8") == first.encode("utf-8")


def test_a_generator_of_trades_gives_the_same_bytes_as_a_list() -> None:
    """买卖用生成器交进去，导出的文字和用列表交进去一样。"""
    trades = golden_trades()

    assert export(trade for trade in trades) == export(trades)


def test_an_empty_generator_means_no_file() -> None:
    """交进去的生成器是空的，就拒绝导出，原因是没有买卖。"""
    nothing: list[StoredTrade] = []

    assert export(trade for trade in nothing) == ExportRefused(
        (ExportIssue(ExportProblem.NO_TRADES, ""),)
    )


def test_exporting_does_not_change_the_list_it_was_given() -> None:
    """导出以后，交进去的那份列表内容和顺序都没变。"""
    trades = golden_trades()
    before = list(trades)

    export(trades)

    assert trades == before


# --- 拒绝导出 ----------------------------------------------------------------


def test_no_trades_means_no_file() -> None:
    """一笔买卖也没有，就拒绝导出，原因是没有买卖。"""
    assert refusal([]) == (ExportIssue(ExportProblem.NO_TRADES, ""),)


def test_two_trades_with_one_identifier_are_refused() -> None:
    """两笔买卖用同一个编号 same，就拒绝导出，原因是编号重复，点名这个编号。"""
    trades = [trade("same"), trade("other"), trade("same", occurred=on(2))]

    assert refusal(trades) == (ExportIssue(ExportProblem.ID_USED_TWICE, "same"),)


def test_a_trade_may_not_use_the_identifier_of_a_coin_card() -> None:
    """买卖的编号用了文件里 ETH 币卡的编号 asset-hand-eth，就拒绝导出，原因是编号重复。"""
    trades = [trade("asset-hand-eth", coin="ETH")]

    assert refusal(trades) == (ExportIssue(ExportProblem.ID_USED_TWICE, "asset-hand-eth"),)


def test_a_trade_may_not_use_the_identifier_of_a_fee_coin_s_card() -> None:
    """买卖的编号用了手续费币 BNB 那张币卡的编号，就拒绝导出，原因同样是编号重复。"""
    trades = [
        trade("asset-hand-bnb", coin="ETH", fee=Decimal("0.001"), fee_coin="BNB"),
    ]

    assert refusal(trades) == (ExportIssue(ExportProblem.ID_USED_TWICE, "asset-hand-bnb"),)


def test_identifiers_that_are_one_identifier_to_the_ledger_are_used_twice() -> None:
    """同一张笑脸，一个写成一个字符，一个写成两半。
    在 Python 里是两段文字，账本读文件时却是同一个编号，所以两个都按重复报出。
    """
    whole = "t-\N{GRINNING FACE}"
    halves = "t-\ud83d\ude00"
    assert whole != halves

    assert refusal([trade(whole), trade(halves, occurred=on(2))]) == (
        ExportIssue(ExportProblem.ID_USED_TWICE, halves),
        ExportIssue(ExportProblem.ID_USED_TWICE, whole),
    )


def test_identifiers_that_differ_in_utf16_are_different() -> None:
    """结尾分别是笑脸前半、笑脸后半、字母 x 的三个编号，账本看来互不相同，能导出。"""
    trades = [trade("t-\ud83d"), trade("t-\ude00", occurred=on(2)), trade("t-x", occurred=on(3))]

    assert isinstance(export(trades), str)


def test_the_identifier_of_a_coin_that_is_not_in_the_file_is_free_to_use() -> None:
    """文件里没有 ETH 和 USDT 的币卡，所以买卖用 asset-hand-eth、asset-hand-usdt 当编号也能导出。"""
    trades = [trade("asset-hand-eth", coin="BTC"), trade("asset-hand-usdt", coin="BTC")]

    assert isinstance(export(trades), str)


def test_an_identifier_as_long_as_the_ledger_allows_is_taken() -> None:
    """128 个 x 的编号能导出；64 个笑脸也是 128，因为账本里一个笑脸算两个，也能导出。"""
    assert isinstance(export([trade("x" * 128)]), str)
    assert isinstance(export([trade("\N{GRINNING FACE}" * 64)]), str)


@pytest.mark.parametrize("identifier", ["x" * 129, "\N{GRINNING FACE}" * 64 + "x"])
def test_an_identifier_longer_than_the_ledger_allows_is_refused(identifier: str) -> None:
    """编号是 129 个 x，或 64 个笑脸加一个 x（账本数是 129），都拒绝，原因是编号太长。"""
    assert refusal([trade(identifier)]) == (ExportIssue(ExportProblem.ID_TOO_LONG, identifier),)


@pytest.mark.parametrize(
    "identifier", ["", " t1", "t1 ", "\tt1", "t1\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}t1"]
)
def test_an_empty_or_padded_identifier_is_refused(identifier: str) -> None:
    """编号是空的，或前后带空格、制表符、全角空格、不换行空格，就拒绝，原因是空或带空白。"""
    assert refusal([trade(identifier)]) == (
        ExportIssue(ExportProblem.ID_EMPTY_OR_PADDED, identifier),
    )


def test_a_coin_missing_from_the_table_is_refused_whether_traded_or_paid_as_a_fee() -> None:
    """币表里没有 NEWCOIN 和 FEECOIN，一个是买卖的币，一个是付手续费的币。
    两个都被拒绝，原因是币不在币表里，按符号排序点名。
    """
    coins = BUILT_IN_TABLE.with_confirmed("newcoin").with_confirmed("feecoin")
    trades = [
        trade("t1", coins, coin="newcoin"),
        trade("t2", coins, coin="BTC", fee=Decimal("1"), fee_coin="feecoin"),
    ]

    assert refusal(trades, BUILT_IN_TABLE) == (
        ExportIssue(ExportProblem.COIN_NOT_IN_TABLE, "FEECOIN"),
        ExportIssue(ExportProblem.COIN_NOT_IN_TABLE, "NEWCOIN"),
    )


def test_every_issue_is_listed_at_once_in_a_fixed_order() -> None:
    """几种问题同时有，一次全说出来，顺序固定。
    先是编号带空白，再是太长，再是编号重复（asset-hand-btc、dup），最后是币不在币表里。
    """
    coins = BUILT_IN_TABLE.with_confirmed("newcoin")
    trades = [
        trade("dup"),
        trade("dup", occurred=on(2)),
        trade("y" * 200),
        trade(" padded"),
        trade("asset-hand-btc"),
        trade("t-new", coins, coin="newcoin"),
    ]

    assert refusal(trades) == (
        ExportIssue(ExportProblem.ID_EMPTY_OR_PADDED, " padded"),
        ExportIssue(ExportProblem.ID_TOO_LONG, "y" * 200),
        ExportIssue(ExportProblem.ID_USED_TWICE, "asset-hand-btc"),
        ExportIssue(ExportProblem.ID_USED_TWICE, "dup"),
        ExportIssue(ExportProblem.COIN_NOT_IN_TABLE, "NEWCOIN"),
    )


def old_moment(zone: str, year: int, month: int = 6, day: int = 1) -> OccurredTime:
    """这个函数造一个很老的日子的中午，按 `zone` 那时的墙上时钟读。"""
    moment = datetime(year, month, day, 12, 0, tzinfo=ZoneInfo(zone))
    return OccurredTime(moment, TimePrecision.MINUTE, zone)


def past_the_check(identifier: str, occurred: OccurredTime) -> StoredTrade:
    """这个函数造一笔发生在 `occurred` 的已存买卖，这个时间的偏移草稿检查会拒。

    导出也会再拒一次，当作第二道保险。为了测这道保险，记录绕过了草稿检查。
    """
    made = trade(identifier)
    return dataclasses.replace(made, record=dataclasses.replace(made.record, occurred=occurred))


@pytest.mark.parametrize(
    ("zone", "year", "offset"),
    [
        (BUDAPEST, 1890, "+01:16:20"),
        ("Asia/Shanghai", 1900, "+08:05:43"),
        ("America/New_York", 1880, "-04:56:02"),
    ],
)
def test_a_time_whose_offset_has_seconds_is_refused_not_failed_on(
    zone: str, year: int, offset: str
) -> None:
    """偏移带秒的时间（1890 年布达佩斯、1900 年上海、1880 年纽约）。
    导出不是崩溃，而是拒绝，原因是偏移不是整数分钟。
    """
    occurred = old_moment(zone, year)
    assert occurred.value.isoformat().endswith(offset)
    old = past_the_check("old", occurred)

    assert refusal([old]) == (ExportIssue(ExportProblem.OFFSET_NOT_WHOLE_MINUTES, "old"),)


def test_only_the_trades_whose_offset_has_seconds_are_named() -> None:
    """三笔里只有两笔偏移带秒，只点这两笔的编号，按编号排：old-budapest、old-shanghai。"""
    trades = [
        trade("fine", occurred=minute(2, 10, 0)),
        past_the_check("old-shanghai", old_moment("Asia/Shanghai", 1900)),
        past_the_check("old-budapest", old_moment(BUDAPEST, 1890)),
    ]

    assert refusal(trades) == (
        ExportIssue(ExportProblem.OFFSET_NOT_WHOLE_MINUTES, "old-budapest"),
        ExportIssue(ExportProblem.OFFSET_NOT_WHOLE_MINUTES, "old-shanghai"),
    )


def test_an_offset_with_seconds_is_listed_after_the_other_issues() -> None:
    """一笔买卖既和另一笔编号重复，偏移又带秒，两条原因都报，编号重复排在前面。"""
    trades = [trade("dup"), past_the_check("dup", old_moment(BUDAPEST, 1890))]

    assert refusal(trades) == (
        ExportIssue(ExportProblem.ID_USED_TWICE, "dup"),
        ExportIssue(ExportProblem.OFFSET_NOT_WHOLE_MINUTES, "dup"),
    )


def test_old_times_with_whole_minute_offsets_and_old_days_are_exported() -> None:
    """1950 年布达佩斯（+01:00）和加尔各答（+05:30）的时刻，能导出。
    1890 年只记到天的日期没有偏移，也能导出。时间都原样写出。
    """
    trades = [
        trade("budapest-1950", occurred=old_moment(BUDAPEST, 1950)),
        trade("kolkata-1950", occurred=old_moment("Asia/Kolkata", 1950)),
        trade(
            "budapest-1890-day",
            occurred=OccurredTime(date(1890, 6, 1), TimePrecision.DAY, BUDAPEST),
        ),
    ]

    written = {
        entry["id"]: entry["occurredAt"] for entry in document(trades)["ledgerData"]["trades"]
    }

    assert written == {
        "budapest-1890-day": "1890-06-01",
        "budapest-1950": "1950-06-01T12:00:00+01:00",
        "kolkata-1950": "1950-06-01T12:00:00+05:30",
    }


# --- 一个文件最多装多少 ------------------------------------------------------


def export_within(
    trades: list[StoredTrade], limits: ExportLimits, coins: CoinTable = BUILT_IN_TABLE
) -> str | ExportRefused:
    """这个函数在给定的 `limits` 下导出 `trades`。"""
    return export_backup(
        trades,
        coins,
        exported_at=EXPORTED_AT,
        today=TODAY,
        app_name=APP_NAME,
        app_version=APP_VERSION,
        limits=limits,
    )


def test_the_limits_are_the_ledger_s_unless_lower_ones_are_handed_in() -> None:
    """账本的上限是 500 个币、25 万笔、128 MiB（134217728 字节）。"""
    assert ExportLimits(max_coins=500, max_trades=250_000, max_bytes=134_217_728) == LEDGER_LIMITS


@pytest.mark.parametrize(
    "changes",
    [
        {"max_coins": 501},
        {"max_trades": 250_001},
        {"max_bytes": 134_217_729},
        {"max_coins": 0},
        {"max_trades": -1},
        {"max_bytes": True},
        {"max_coins": 2.0},
    ],
)
def test_a_limit_above_the_ledger_s_or_not_a_positive_whole_number_is_refused(
    changes: dict[str, object],
) -> None:
    """限额超过账本的上限（501、250001、134217729），或小于 1（0、-1），
    或不是整数（True、2.0），都报 ValueError，说必须是 1 到上限的整数。
    """
    with pytest.raises(ValueError, match="must be a whole number from 1 to"):
        ExportLimits(**changes)  # type: ignore[arg-type]


def test_as_many_coins_as_the_limit_are_exported_and_one_more_is_refused() -> None:
    """两笔买卖共用到 BTC、ETH、BNB 三个币：币数上限 3 能导出，上限 2 拒绝，并报出数字 3。"""
    trades = [
        trade("t1", coin="BTC"),
        trade("t2", coin="ETH", fee=Decimal("0.01"), fee_coin="BNB"),
    ]

    assert isinstance(export_within(trades, ExportLimits(max_coins=3)), str)
    assert export_within(trades, ExportLimits(max_coins=2)) == ExportRefused(
        (ExportIssue(ExportProblem.TOO_MANY_COINS, "3"),)
    )


def test_as_many_trades_as_the_limit_are_exported_and_one_more_is_refused() -> None:
    """三笔买卖：笔数上限 3 能导出，上限 2 拒绝，并报出数字 3。"""
    trades = [trade("t1"), trade("t2"), trade("t3")]

    assert isinstance(export_within(trades, ExportLimits(max_trades=3)), str)
    assert export_within(trades, ExportLimits(max_trades=2)) == ExportRefused(
        (ExportIssue(ExportProblem.TOO_MANY_TRADES, "3"),)
    )


def test_a_file_as_large_as_the_limit_is_exported_and_one_byte_more_is_refused() -> None:
    """文件大小按字节数，不按字符数。上限正好等于文件大小能导出，少 1 字节就拒绝。"""
    trades = [trade("t1", raw_text="买了 0.01 BTC \N{GRINNING FACE}，95000", note="Ä")]
    text = export_within(trades, LEDGER_LIMITS)
    assert isinstance(text, str)
    size = len(text.encode("utf-8"))
    assert size > len(text)

    assert export_within(trades, ExportLimits(max_bytes=size)) == text
    assert export_within(trades, ExportLimits(max_bytes=size - 1)) == ExportRefused(
        (ExportIssue(ExportProblem.FILE_TOO_LARGE, str(size)),)
    )


def test_the_size_is_looked_at_only_when_nothing_else_stands_in_the_way() -> None:
    """已经有别的问题时，不再报文件太大。
    例如编号重复、笔数超限，即使字节上限只有 1，也只报这两条。
    """
    trades = [trade("dup"), trade("dup", occurred=on(2))]

    assert export_within(trades, ExportLimits(max_bytes=1, max_trades=1)) == ExportRefused(
        (
            ExportIssue(ExportProblem.ID_USED_TWICE, "dup"),
            ExportIssue(ExportProblem.TOO_MANY_TRADES, "2"),
        )
    )


def test_one_coin_more_than_the_ledger_holds_is_refused_with_the_ledger_s_own_limit() -> None:
    """用到 501 个币，超过账本的 500，就拒绝，并报出 501；只取前 500 笔就能导出。"""
    coins = BUILT_IN_TABLE
    for number in range(501):
        coins = coins.with_confirmed(f"COIN{number}")
    trades = [trade(f"t{number}", coins, coin=f"COIN{number}") for number in range(501)]

    assert export_within(trades, LEDGER_LIMITS, coins) == ExportRefused(
        (ExportIssue(ExportProblem.TOO_MANY_COINS, "501"),)
    )
    assert isinstance(export_within(trades[:500], LEDGER_LIMITS, coins), str)


# --- 今天 --------------------------------------------------------------------

LATER_NOW = datetime(2026, 10, 6, 12, 0, tzinfo=timezone.utc)


def later(identifier: str, occurred: OccurredTime) -> StoredTrade:
    """这个函数造一笔买卖：检查它时的当前时刻是 10 月 6 日 12:00 UTC，所以 10 月 5 日的日期也收。"""
    return saved(identifier, draft(occurred=occurred), now=LATER_NOW)


def at(zone: str, moment: datetime) -> OccurredTime:
    """这个函数把一刻 `moment` 换成 `zone` 的墙上时间，造出精度到分钟的发生时间。"""
    return OccurredTime(moment.astimezone(ZoneInfo(zone)), TimePrecision.MINUTE, zone)


def export_on(trades: list[StoredTrade], today: date) -> str | ExportRefused:
    """这个函数把 `today` 当作今天，导出 `trades`。"""
    return export_backup(
        trades,
        BUILT_IN_TABLE,
        exported_at=EXPORTED_AT,
        today=today,
        app_name=APP_NAME,
        app_version=APP_VERSION,
    )


def test_a_trade_dated_today_or_before_is_exported() -> None:
    """今天是 10 月 4 日，10 月 4 日和 3 日的买卖都能导出。"""
    trades = [later("today", on(4)), later("yesterday", on(3))]

    assert isinstance(export_on(trades, date(2026, 10, 4)), str)


def test_a_trade_dated_after_today_in_its_own_zone_is_refused_and_named() -> None:
    """同一刻：布达佩斯和洛杉矶还是 10 月 4 日，东京和基里巴斯已是 10 月 5 日。
    今天是 10 月 4 日时，东京、基里巴斯和 10 月 5 日只记到天的那笔被拒并点名。
    今天换成 10 月 5 日就都能导出。
    """
    instant = datetime(2026, 10, 4, 21, 30, tzinfo=timezone.utc)
    trades = [
        later("budapest", at(BUDAPEST, instant)),
        later("tokyo", at("Asia/Tokyo", instant)),
        later("kiritimati", at("Pacific/Kiritimati", instant)),
        later("los-angeles", at("America/Los_Angeles", instant)),
        later("tomorrow-day", on(5)),
    ]

    assert export_on(trades, date(2026, 10, 4)) == ExportRefused(
        (
            ExportIssue(ExportProblem.DATED_AFTER_TODAY, "kiritimati"),
            ExportIssue(ExportProblem.DATED_AFTER_TODAY, "tokyo"),
            ExportIssue(ExportProblem.DATED_AFTER_TODAY, "tomorrow-day"),
        )
    )
    assert isinstance(export_on(trades, date(2026, 10, 5)), str)


def test_the_date_compared_is_the_one_written_in_the_file() -> None:
    """东京那笔写进文件的日期是 10 月 5 日，今天是 10 月 5 日就能导出，比的是文件里写的日期。"""
    instant = datetime(2026, 10, 4, 21, 30, tzinfo=timezone.utc)
    trade = later("tokyo", at("Asia/Tokyo", instant))

    text = export_on([trade], date(2026, 10, 5))

    assert isinstance(text, str)
    assert json.loads(text)["ledgerData"]["trades"][0]["occurredAt"].startswith("2026-10-05")


@pytest.mark.parametrize(
    "today", [datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc), "2026-10-04", None]
)
def test_today_must_be_a_plain_date(today: object) -> None:
    """今天传带时间的 datetime、文字 "2026-10-04"、`None`，都报 TypeError，说必须是日期。"""
    with pytest.raises(TypeError, match="today must be a date"):
        export_on([trade("t1")], today)  # type: ignore[arg-type]


# --- 调用方写错了 ------------------------------------------------------------


def test_an_export_moment_without_an_offset_is_a_mistake_of_the_caller() -> None:
    """导出时刻没带时区偏移，是调用方写错了，报 ValueError，而不是拒绝导出。"""
    with pytest.raises(ValueError, match="needs a time zone offset"):
        export_backup(
            [trade("t1")],
            BUILT_IN_TABLE,
            exported_at=datetime(2026, 10, 4, 8, 0),
            today=TODAY,
            app_name=APP_NAME,
            app_version=APP_VERSION,
        )


@pytest.mark.parametrize(
    ("name", "version"),
    [("", "0.1.0"), ("ledger-hand", ""), (" ledger-hand", "0.1.0"), ("ledger-hand", "0.1.0\n")],
)
def test_a_program_name_or_version_the_ledger_would_refuse_is_a_mistake_of_the_caller(
    name: str, version: str
) -> None:
    """程序名或版本是空的，或前后带空格、换行，账本会拒。
    所以报 ValueError，说必须是去掉空白的文字。
    """
    with pytest.raises(ValueError, match="trimmed text"):
        export_backup(
            [trade("t1")],
            BUILT_IN_TABLE,
            exported_at=EXPORTED_AT,
            today=TODAY,
            app_name=name,
            app_version=version,
        )


def test_a_program_name_and_version_longer_than_the_ledger_allows_is_refused() -> None:
    """名字 126 个字符加连字符加版本 1，共 128 个，能导出。名字 127 个就是 129，报 ValueError。"""
    assert isinstance(
        export_backup(
            [trade("t1")],
            BUILT_IN_TABLE,
            exported_at=EXPORTED_AT,
            today=TODAY,
            app_name="n" * 126,
            app_version="1",
        ),
        str,
    )
    with pytest.raises(ValueError, match="longer than the ledger allows"):
        export_backup(
            [trade("t1")],
            BUILT_IN_TABLE,
            exported_at=EXPORTED_AT,
            today=TODAY,
            app_name="n" * 127,
            app_version="1",
        )


# --- 写出来的文字 ------------------------------------------------------------


def test_the_text_is_indented_by_two_spaces_and_ends_with_one_line_break() -> None:
    """文字缩进两个空格，末尾恰好一个换行。"""
    text = export([trade("t1")])
    assert isinstance(text, str)

    assert text.startswith('{\n  "backupFormatVersion": 3,\n  "appVersion": "ledger-hand-0.1.0",\n')
    assert text.endswith("\n  }\n}\n")
    assert not text.endswith("\n\n")


def test_letters_of_every_language_are_written_as_they_are() -> None:
    """中文、表情、带音标的字母、俄文字母都原样写出，文字里没有 \\u 这样的转义。"""
    text = export([trade("t1", raw_text="买了 0.01 BTC \N{GRINNING FACE}", note="Ä é ж")])
    assert isinstance(text, str)

    assert '"rawText": "买了 0.01 BTC \N{GRINNING FACE}"' in text
    assert '"note": "Ä é ж"' in text
    assert "\\u" not in text


def test_control_characters_and_quotes_are_escaped() -> None:
    """原话里的换行、引号、制表符、反斜杠，写成 JSON 的转义，读回来和原来一样。"""
    raw = 'line one\nline "two"\tend\\'
    text = export([trade("t1", raw_text=raw)])
    assert isinstance(text, str)

    assert '"rawText": "line one\\nline \\"two\\"\\tend\\\\"' in text
    assert json.loads(text)["ledgerData"]["trades"][0]["rawText"] == raw


def test_a_lone_half_of_a_surrogate_pair_is_escaped_so_the_text_is_valid_utf8() -> None:
    """原话里有半个表情，写成转义 \\ud83d，这样整段文字能编成 UTF-8，读回来仍是原话。"""
    raw = "broken \ud83d text"
    text = export([trade("t1", raw_text=raw)])
    assert isinstance(text, str)

    assert '"rawText": "broken \\ud83d text"' in text
    text.encode("utf-8")
    assert json.loads(text)["ledgerData"]["trades"][0]["rawText"] == raw


def test_the_text_reads_back_as_the_entries_that_went_in() -> None:
    """导出的文字读回来，和放进去的一致。
    条目里的编号、数量 0.01、成交金额 950、平台、备注、建立时刻都对得上。
    """
    written = document([trade("t1", platform="Binance", note="n")])

    (entry,) = written["ledgerData"]["trades"]
    assert entry["id"] == "t1"
    assert entry["quantity"] == "0.01"
    assert entry["totalValue"] == "950"
    assert entry["platform"] == "Binance"
    assert entry["note"] == "n"
    assert entry["createdAt"] == datetime(2026, 10, 4, 7, 41, tzinfo=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
