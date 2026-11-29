"""这个文件造存储测试共用的编造买卖，下面这些情形存下后，都必须原样读回来。
时间有到天、到分钟、到秒的，用了两个时区。
数量、成交价、成交金额，各有一次由程序算出，也有一次都没算。
手续费有 USDT、0、卖出的币、第三种币，有用户确认的币，平台和备注有写有没写，原话是中文。
每笔都过一遍真正的检查（`validation.check_draft`），所以都是本程序真会产生的记录。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.book import ConfirmedCoin, PassageSave
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import check_draft

BUDAPEST = "Europe/Budapest"
SHANGHAI = "Asia/Shanghai"

# 检查用的当前时刻，和买卖存下的时刻。
# 存下的时刻带零点几秒，存下后要原样保留。
NOW = datetime(2026, 10, 8, 20, 0, tzinfo=ZoneInfo(BUDAPEST))
SAVED_AT = datetime(2026, 10, 8, 18, 30, 15, 123456, tzinfo=timezone.utc)

# 币表：内置的币，加一个用户确认的币 PIKA。
COINS = BUILT_IN_TABLE.with_confirmed("PIKA")


def _record(draft: TradeDraft) -> TradeRecord:
    """这个函数返回检查把 `draft` 变成的记录；检查不收就是写错了，会报 AssertionError。"""
    result = check_draft(draft, BUILT_IN_ASSETS.with_confirmed("PIKA"), NOW)
    if not isinstance(result, TradeRecord):
        raise AssertionError(f"the check did not accept an invented trade: {result}")
    return result


def records() -> dict[str, TradeRecord]:
    """这个函数造四条编的记录，用各自的特点当键：day、minute、second、price。

    day 是花 1000 刀买以太，数量由程序算出；minute 是买 0.02 个 BTC，成交金额由程序算出。
    second 是卖 1000 个 PIKA，三个数都给了；price 是卖 2 个 SOL，成交价由程序算出。
    """
    return {
        "day": _record(
            TradeDraft(
                side=Side.BUY,
                coin="以太",
                price=Decimal("2500"),
                total=Decimal("1000"),
                quote="刀",
                fee=Decimal("0.5"),
                fee_coin="BNB",
                occurred=OccurredTime(date(2026, 10, 2), TimePrecision.DAY, BUDAPEST),
                platform="OKX",
                raw_text="10月2日在 OKX 花 1000 刀买了以太，价格 2500，手续费 0.5 BNB",
            )
        ),
        "minute": _record(
            TradeDraft(
                side=Side.BUY,
                coin="BTC",
                quantity=Decimal("0.02"),
                price=Decimal("94900"),
                fee=Decimal("2"),
                fee_coin="USDT",
                occurred=OccurredTime(
                    datetime(2026, 10, 7, 21, 40, tzinfo=ZoneInfo(BUDAPEST)),
                    TimePrecision.MINUTE,
                    BUDAPEST,
                ),
                platform="Binance",
                raw_text="昨天晚上 9 点 40 在币安买了 0.02 BTC，94900，手续费 2 USDT",
            )
        ),
        "second": _record(
            TradeDraft(
                side=Side.SELL,
                coin="pika",
                quantity=Decimal("1000"),
                price=Decimal("0.05"),
                total=Decimal("50.00"),
                fee=Decimal("0"),
                fee_coin="USDT",
                occurred=OccurredTime(
                    datetime(2026, 10, 7, 21, 41, 30, tzinfo=ZoneInfo(SHANGHAI)),
                    TimePrecision.SECOND,
                    SHANGHAI,
                ),
                note="我觉得要涨",
                raw_text="昨晚 21:41:30 卖了 1000 PIKA，0.05 一个，共 50.00，手续费 0，我觉得要涨",
            )
        ),
        "price": _record(
            TradeDraft(
                side=Side.SELL,
                coin="SOL",
                quantity=Decimal("2"),
                total=Decimal("300"),
                fee=Decimal("0.01"),
                fee_coin="SOL",
                occurred=OccurredTime(date(2026, 10, 6), TimePrecision.DAY, SHANGHAI),
                platform="Bybit",
                note="止盈",
                raw_text="10月6日在 Bybit 卖了 2 个 SOL，一共 300 U，手续费 0.01 SOL，止盈",
            )
        ),
    }


def stored(identifier: str, record: TradeRecord, at: datetime = SAVED_AT) -> StoredTrade:
    """这个函数把 `record` 存成编号为 `identifier` 的买卖，建立和修改时刻都是 `at`。"""
    return StoredTrade(id=identifier, record=record, created_at=at, updated_at=at)


def passage(
    fingerprint: str,
    *trades: StoredTrade,
    at: datetime = SAVED_AT,
    coins: tuple[str, ...] = (),
) -> PassageSave:
    """这个函数造一次保存：指纹是 `fingerprint` 的那段话，存下 `trades`，同时确认 `coins` 的币。"""
    return PassageSave(
        fingerprint=fingerprint,
        saved_at=at,
        trades=trades,
        coins=tuple(ConfirmedCoin(symbol=symbol, confirmed_at=at) for symbol in coins),
    )
