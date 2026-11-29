"""这个文件造导出测试共用的编造买卖：黄金样例的，和账本那一档的其他样例。
每笔都是编的，存下前都过一遍真正的检查（`validation.check_draft`）。
检查用的当前时刻、导出时刻、程序名和版本都定死，结果不随测试跑的那天变。
黄金样例的买卖永远不改，新格式或新的一组买卖另做自己的样例。
其余的样例各管一类：边界、第三种币付的手续费、只有卖出、故意写错、每个时区。
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.coins import BUILT_IN_TABLE, CoinTable
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import check_draft
from ledger_hand.export.backup import (
    BACKUP_FORMAT_VERSION,
    LEDGER_SCHEMA_VERSION,
    ExportRefused,
    export_backup,
)

BUDAPEST = "Europe/Budapest"
SHANGHAI = "Asia/Shanghai"

# 检查用的当前时刻，导出时刻，和导出那台机器上的日期。
# 日期也会作为账本的「今天」交给账本。
NOW = datetime(2026, 10, 4, 10, 0, tzinfo=ZoneInfo(BUDAPEST))
EXPORTED_AT = datetime(2026, 10, 4, 8, 0, tzinfo=timezone.utc)
TODAY = date(2026, 10, 4)

# 这里写定，不取程序包的版本号，免得程序升了版本，黄金样例跟着变。
APP_NAME = "ledger-hand"
APP_VERSION = "0.1.0"

GOLDEN_FILE = (
    Path(__file__).parent
    / "golden"
    / f"backup-format-v{BACKUP_FORMAT_VERSION}-ledger-schema-v{LEDGER_SCHEMA_VERSION}.json"
)

GRINNING_FACE = "\N{GRINNING FACE}"


def utc(day: int, hour: int, minute: int, second: int = 0, microsecond: int = 0) -> datetime:
    """这个函数造一个 2026 年 10 月的记账时刻，UTC。"""
    return datetime(2026, 10, day, hour, minute, second, microsecond, tzinfo=timezone.utc)


# 样例买卖没特别说明时，就当作在这个时刻存下的。
CREATED = utc(4, 7, 41)


def wall(
    zone: str,
    when: tuple[int, int, int, int, int],
    second: int | None = None,
    *,
    fold: int = 0,
) -> OccurredTime:
    """这个函数造一个按 `zone` 墙上时钟读出的时刻，没给秒就到分钟，给了秒就到秒。"""
    year, month, day, hour, minute = when
    moment = datetime(year, month, day, hour, minute, second or 0, tzinfo=ZoneInfo(zone), fold=fold)
    precision = TimePrecision.MINUTE if second is None else TimePrecision.SECOND
    return OccurredTime(moment, precision, zone)


def day(year: int, month: int, number: int, zone: str = BUDAPEST) -> OccurredTime:
    """这个函数造一个只记到天的发生时间，默认用布达佩斯时区。"""
    return OccurredTime(date(year, month, number), TimePrecision.DAY, zone)


def record(
    draft: TradeDraft, coins: CoinTable = BUILT_IN_TABLE, now: datetime = NOW
) -> TradeRecord:
    """这个函数返回检查把 `draft` 变成的记录；检查不收的草稿在这里算写错，会报 AssertionError。"""
    result = check_draft(draft, dataclasses.replace(BUILT_IN_ASSETS, coins=coins), now)
    if not isinstance(result, TradeRecord):
        raise AssertionError(f"the check did not accept a sample trade: {result}")
    return result


def saved(
    identifier: str,
    draft: TradeDraft,
    coins: CoinTable = BUILT_IN_TABLE,
    created: datetime | None = None,
    updated: datetime | None = None,
    now: datetime = NOW,
) -> StoredTrade:
    """这个函数造一笔已存下的买卖：先检查 `draft`，建立时刻没指定就用 `CREATED`。"""
    created = CREATED if created is None else created
    return StoredTrade(
        id=identifier,
        record=record(draft, coins, now),
        created_at=created,
        updated_at=created if updated is None else updated,
    )


def exported(
    trades: list[StoredTrade], coins: CoinTable = BUILT_IN_TABLE, today: date = TODAY
) -> str:
    """这个函数返回 `trades` 导出的文件文字；导出被拒在这里算写错，会报 AssertionError。"""
    text = export_backup(
        trades,
        coins,
        exported_at=EXPORTED_AT,
        today=today,
        app_name=APP_NAME,
        app_version=APP_VERSION,
    )
    if isinstance(text, ExportRefused):
        raise AssertionError(f"the export refused sample trades: {text}")
    return text


def number(text: str) -> Decimal:
    """这个函数把文字 `text` 读成精确的小数。"""
    return Decimal(text)


# --- 黄金样例 ---------------------------------------------------------------
#
# 这四笔买卖合起来有：买入，以及买入后卖掉一部分；
# 手续费为 0、用 USDT 付、买入和卖出各有用本币付的；
# 时间精度到天、到分钟、到秒，用了两个时区；
# 平台和备注各有写的也各有没写的；有程序自己算出来的金额；
# 原话有中文也有英文；有一个币在币安没有市场；
# 还有一笔建立之后又改过，修改时刻带不写出来的零点几秒。
# 交给导出时，它们不按发生的先后排。


def golden_trades() -> list[StoredTrade]:
    """这个函数造黄金样例的四笔买卖，顺序就是交给导出的顺序。"""
    return [
        saved(
            "hand-trade-0001",
            TradeDraft(
                side=Side.BUY,
                coin="BTC",
                quantity=number("0.02"),
                price=number("94900"),
                fee=number("2"),
                fee_coin="USDT",
                occurred=wall(BUDAPEST, (2026, 10, 3, 21, 40)),
                platform="Binance",
                note="我觉得要涨",
                raw_text="昨天晚上 9 点 40 在币安买了 0.02 BTC，94900，手续费 2 USDT，我觉得要涨",
            ),
            created=utc(4, 7, 41),
        ),
        saved(
            "hand-trade-0002",
            TradeDraft(
                side=Side.SELL,
                coin="btc",
                quantity=number("0.01"),
                price=number("96000"),
                fee=number("0.00001"),
                fee_coin="BTC",
                occurred=wall(BUDAPEST, (2026, 10, 4, 9, 15), 30),
                raw_text="sold 0.01 BTC at 96,000 at 9:15:30, fee 0.00001 BTC",
            ),
            created=utc(4, 7, 42, 10),
            updated=utc(4, 7, 45, 12, 250_000),
        ),
        saved(
            "hand-trade-0003",
            TradeDraft(
                side=Side.BUY,
                coin="以太",
                price=number("2500"),
                total=number("1000"),
                quote="刀",
                fee=number("0"),
                occurred=day(2026, 10, 2),
                platform="OKX",
                raw_text="10月2日在 OKX 花 1000 刀买了以太，价格 2500，没有手续费",
            ),
            created=utc(4, 7, 43),
        ),
        saved(
            "hand-trade-0004",
            TradeDraft(
                side=Side.BUY,
                coin="门罗",
                quantity=number("3"),
                price=number("160.5"),
                fee=number("0.003"),
                fee_coin="XMR",
                occurred=wall(SHANGHAI, (2026, 10, 1, 14, 5)),
                note="长期拿着",
                raw_text="10/1 下午两点零五买了 3 个门罗，160.5 一个，手续费 0.003 XMR，长期拿着",
            ),
            created=utc(4, 7, 44),
        ),
    ]


def golden_text() -> str:
    """这个函数返回那四笔买卖现在导出的文件文字。"""
    return exported(golden_trades())


# --- 边界 -------------------------------------------------------------------

LONGEST_SYMBOL = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"


def edge_coins() -> CoinTable:
    """这个函数造币表：内置的币，加用户确认的两个币，其中一个用最长的符号。"""
    return BUILT_IN_TABLE.with_confirmed("newcoin").with_confirmed(LONGEST_SYMBOL.lower())


def _longest_texts() -> dict[str, str]:
    """这个函数造三段文字：平台、备注、原话，长度各恰好是账本允许的最大值。

    长度按账本的数法：一个表情算两。
    """
    raw = "今天买币" + GRINNING_FACE
    raw = raw * 2730 + "买买买买"
    return {
        "platform": "交" * 128,
        "note": GRINNING_FACE * 2048,
        "raw_text": raw,
    }


def edge_trades() -> list[StoredTrade]:
    """这个函数造 11 笔贴着检查边界的买入，一笔卖出也没有。

    有最大的数量和成交价、最小的数量和手续费、手续费刚好比数量小一点。
    有平台前后带空白的、编号和符号都取最长的、三个数都给了的、成交价由程序算出的。
    还有拨钟那天重复的 02:30 的两个时刻，和半小时偏移的加尔各答。
    """
    coins = edge_coins()
    return [
        saved(
            "edge-big-quantity",
            TradeDraft(
                side=Side.BUY,
                coin="BTC",
                quantity=number("12345678901234567890.123456789012345678"),
                price=number("1.5"),
                fee=number("0"),
                occurred=day(2026, 9, 30),
                raw_text="the largest quantity there is room for",
            ),
        ),
        saved(
            "edge-big-price",
            TradeDraft(
                side=Side.BUY,
                coin="BNB",
                quantity=number("0.000000000000000001"),
                price=number("99999999999999999999.999999999999999999"),
                fee=number("0"),
                occurred=day(2026, 9, 30),
                raw_text="the largest price there is room for",
            ),
        ),
        saved(
            "edge-smallest-amounts",
            TradeDraft(
                side=Side.BUY,
                coin="ETH",
                quantity=number("0.000000000000000001"),
                price=number("123456789"),
                fee=number("0.000000000000000001"),
                fee_coin="USDT",
                occurred=wall(BUDAPEST, (2026, 9, 30, 12, 0)),
                raw_text="the smallest quantity and fee there are",
            ),
        ),
        saved(
            "edge-fee-just-below-quantity",
            TradeDraft(
                side=Side.BUY,
                coin="SOL",
                quantity=number("0.000000000000000002"),
                price=number("94900"),
                fee=number("0.000000000000000001"),
                fee_coin="SOL",
                occurred=wall(BUDAPEST, (2026, 9, 30, 12, 1)),
                raw_text="a fee in the coin bought, just below the quantity",
            ),
        ),
        saved(
            "edge-padded-platform",
            TradeDraft(
                side=Side.BUY,
                coin="newcoin",
                quantity=number("1000"),
                price=number("0.0001234"),
                fee=number("0"),
                occurred=wall("UTC", (2026, 9, 30, 8, 0), 5),
                platform="\N{IDEOGRAPHIC SPACE} Binance \t",
                raw_text="买了 1000 个 newcoin，0.0001234 一个，平台前后带空白",
            ),
            coins,
        ),
        saved(
            "x" * 128,
            TradeDraft(
                side=Side.BUY,
                coin=LONGEST_SYMBOL,
                quantity=number("1"),
                price=number("1"),
                fee=number("0.5"),
                fee_coin=LONGEST_SYMBOL,
                occurred=wall("Asia/Kathmandu", (2026, 9, 30, 10, 15)),
                **_longest_texts(),
            ),
            coins,
        ),
        saved(
            "edge-three-amounts-given",
            TradeDraft(
                side=Side.BUY,
                coin="LINK",
                quantity=number("3"),
                price=number("33.333"),
                total=number("100"),
                fee=number("0.1"),
                fee_coin="USDT",
                occurred=day(2026, 9, 29),
                raw_text="3 LINK for 100 USDT at 33.333, fee 0.1 USDT",
            ),
        ),
        saved(
            "edge-price-worked-out",
            TradeDraft(
                side=Side.BUY,
                coin="DOGE",
                quantity=number("3"),
                total=number("100"),
                fee=number("0"),
                occurred=day(2026, 9, 29),
                raw_text="3 DOGE for 100 USDT",
            ),
        ),
        saved(
            "edge-repeated-hour-first",
            TradeDraft(
                side=Side.BUY,
                coin="ADA",
                quantity=number("10"),
                price=number("0.35"),
                fee=number("0"),
                occurred=wall(BUDAPEST, (2025, 10, 26, 2, 30), fold=0),
                raw_text="02:30 the first time, before the clocks went back",
            ),
        ),
        saved(
            "edge-repeated-hour-second",
            TradeDraft(
                side=Side.BUY,
                coin="ADA",
                quantity=number("10"),
                price=number("0.36"),
                fee=number("0"),
                occurred=wall(BUDAPEST, (2025, 10, 26, 2, 30), fold=1),
                raw_text="02:30 the second time, after the clocks went back",
            ),
        ),
        saved(
            "edge-half-hour-zone",
            TradeDraft(
                side=Side.BUY,
                coin="DOT",
                quantity=number("2"),
                price=number("4.2"),
                fee=number("0"),
                occurred=wall("Asia/Kolkata", (2026, 9, 30, 23, 59), 59),
                raw_text="2 DOT at 4.2 at 23:59:59 in Kolkata",
            ),
        ),
    ]


def edge_text() -> str:
    """这个函数返回那些边界买卖导出的文件文字。"""
    return exported(edge_trades(), edge_coins())


# --- 用第三种币付的手续费 ----------------------------------------------------


def third_coin_fee_trades() -> list[StoredTrade]:
    """这个函数造一笔买入：买 0.5 个 ETH，手续费 0.001 个 BNB，不是 USDT 也不是买的币。
    账本收这样的文件，本程序该不该收还没定，所以它不进黄金样例。
    """
    return [
        saved(
            "third-coin-fee",
            TradeDraft(
                side=Side.BUY,
                coin="ETH",
                quantity=number("0.5"),
                price=number("2500"),
                fee=number("0.001"),
                fee_coin="BNB",
                occurred=wall(BUDAPEST, (2026, 10, 3, 18, 0)),
                raw_text="买了 0.5 个 ETH，2500，手续费 0.001 BNB",
            ),
        )
    ]


def third_coin_fee_text() -> str:
    """这个函数返回那笔买入导出的文件文字。"""
    return exported(third_coin_fee_trades())


# --- 只有卖出 ----------------------------------------------------------------


def sell_only_trades() -> list[StoredTrade]:
    """这个函数造一笔卖出：卖 2 个 SOL，成交价 150，之前没有买入。
    账本只会因为卖得比持仓多而拒收它。
    """
    return [
        saved(
            "sell-only",
            TradeDraft(
                side=Side.SELL,
                coin="SOL",
                quantity=number("2"),
                price=number("150"),
                fee=number("0.3"),
                fee_coin="USDT",
                occurred=wall(BUDAPEST, (2026, 10, 3, 18, 30)),
                raw_text="卖了 2 个 SOL，150，手续费 0.3 U",
            ),
        )
    ]


def sell_only_text() -> str:
    """这个函数返回那笔卖出导出的文件文字。"""
    return exported(sell_only_trades())


# --- 故意写错的 --------------------------------------------------------------


def _with_change(text: str, change: Callable[[dict[str, object]], None]) -> str:
    document = json.loads(text)
    change(document["ledgerData"])
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def _trade(data: dict[str, object], index: int) -> dict[str, object]:
    trades = data["trades"]
    assert isinstance(trades, list)
    entry = trades[index]
    assert isinstance(entry, dict)
    return entry


def broken_texts() -> dict[str, str]:
    """这个函数返回几份黄金样例文字的副本，每份故意错一处，用错处的名字当键。

    黄金样例里，第一笔是上海的 XMR 买入，第三笔是布达佩斯的 BTC 买入。
    三处错：第一笔的成交金额写成 482.5，第一笔的手续费币种改成 BNB，
    第三笔的时区名改成上海。
    """
    golden = golden_text()

    def total_off(data: dict[str, object]) -> None:
        _trade(data, 0)["totalValue"] = "482.5"

    def fee_coin_missing(data: dict[str, object]) -> None:
        _trade(data, 0)["feeCurrency"] = "BNB"

    def zone_disagrees(data: dict[str, object]) -> None:
        _trade(data, 2)["occurredTimeZone"] = SHANGHAI

    return {
        "total-off": _with_change(golden, total_off),
        "fee-coin-missing": _with_change(golden, fee_coin_missing),
        "zone-disagrees": _with_change(golden, zone_disagrees),
    }


# --- 每个时区 ----------------------------------------------------------------


def zone_candidates() -> list[str]:
    """这个函数返回这台机器的时区库列出的每个时区名，外加一个能读出来却没列出的 `posixrules`。"""
    return sorted(available_timezones() | {"posixrules"})


def zones_taken() -> list[str]:
    """这个函数返回上面这些名字里，买卖时间可以用的那些。"""
    taken = []
    for name in zone_candidates():
        try:
            OccurredTime(date(2026, 9, 1), TimePrecision.DAY, name)
        except ValueError:
            continue
        taken.append(name)
    return taken


def every_zone_trades() -> list[StoredTrade]:
    """这个函数在买卖时间可以用的每个时区各造一笔买入，发生的是同一个时刻。"""
    instant = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)
    return [
        saved(
            f"zone-{place:04d}",
            TradeDraft(
                side=Side.BUY,
                coin="BTC",
                quantity=number("1"),
                price=number("1"),
                fee=number("0"),
                occurred=OccurredTime(
                    instant.astimezone(ZoneInfo(name)), TimePrecision.MINUTE, name
                ),
                raw_text=f"1 BTC at 1 USDT, recorded in {name}",
            ),
        )
        for place, name in enumerate(zones_taken(), start=1)
    ]


def every_zone_text() -> str:
    """这个函数返回每个时区各一笔的买入导出的文件文字。"""
    return exported(every_zone_trades())
