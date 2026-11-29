"""这个文件管存下的买卖和记账用的时刻，怎样变成小账一行的值，又怎样变回来。

一笔买卖按字段分开存。数字照账本的写法（core.numbers.write_number），
时间也照账本的写法（core.timeparse.write_time），再配上精度和时区名。
全部存成文字，绝不用浮点数。所以读回来的买卖和存下的一模一样，
连「哪个数是程序算的」都不丢。
记账用的时刻（建立、修改、存、导出、确认）一律存 UTC，精确到微秒。

读回一行时每个值都要检查。值不可能是小账写的那样，就抛 ValueError 或 TypeError，
存储那边把它当成小账坏了。

小账没有存「用哪种钱标价」的列：存下的每笔买卖都用 USDT 标价（KEPT_QUOTE）。
读回来的买卖就配上它。用别的钱标价的买卖根本不存，
priced_otherwise 把它们挑出来，存储据此拒绝这次保存。表和小账的版本都不变。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from ledger_hand.core.ledger_limits import QUOTE_CURRENCY
from ledger_hand.core.numbers import write_number
from ledger_hand.core.stored import StoredTrade
from ledger_hand.core.timeparse import write_time
from ledger_hand.core.trade import Amount, OccurredTime, Side, TimePrecision, TradeRecord

# 小账里每笔买卖标价用的唯一一种钱。
KEPT_QUOTE = QUOTE_CURRENCY

# 存买卖本身的那些列，按表里的顺序。
TRADE_COLUMNS = (
    "id",
    "side",
    "coin",
    "quantity",
    "price",
    "total",
    "derived",
    "fee",
    "fee_coin",
    "occurred",
    "time_precision",
    "time_zone",
    "raw_text",
    "platform",
    "note",
    "created_at",
    "updated_at",
)


def moment_text(moment: datetime) -> str:
    """这个函数把时刻 moment 写成 UTC 文字，精确到微秒。

    举例：布达佩斯 2026-10-08 20:30:15.123456（夏令时 +02:00）
    → 答 2026-10-08T18:30:15.123456+00:00。
    """
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def moment_from(text: object) -> datetime:
    """这个函数读出文字里的时刻并换成 UTC；格式不对或没有时区偏移，抛 ValueError。"""
    moment = datetime.fromisoformat(_text(text))
    if moment.utcoffset() is None:
        raise ValueError(f"a kept moment has no offset: {text!r}")
    return moment.astimezone(timezone.utc)


def priced_otherwise(trades: Iterable[StoredTrade]) -> tuple[str, ...]:
    """这个函数挑出 trades 里不是用小账存的那种钱标价的买卖，返回它们的编号。"""
    return tuple(trade.id for trade in trades if trade.record.quote != KEPT_QUOTE)


def trade_values(trade: StoredTrade) -> dict[str, str | None]:
    """这个函数返回存下 trade 的那一行的各列值，按列名取。"""
    record = trade.record
    return {
        "id": trade.id,
        "side": record.side.value,
        "coin": record.coin,
        "quantity": write_number(record.quantity),
        "price": write_number(record.price),
        "total": write_number(record.total),
        "derived": None if record.derived is None else record.derived.value,
        "fee": write_number(record.fee),
        "fee_coin": record.fee_coin,
        "occurred": write_time(record.occurred),
        "time_precision": record.occurred.precision.value,
        "time_zone": record.occurred.time_zone,
        "raw_text": record.raw_text,
        "platform": record.platform,
        "note": record.note,
        "created_at": moment_text(trade.created_at),
        "updated_at": moment_text(trade.updated_at),
    }


def trade_from(values: Mapping[str, object]) -> StoredTrade:
    """这个函数把一行读成存下的买卖；有值不可能是它该有的样子，就抛 ValueError 或 TypeError。"""
    derived = values["derived"]
    record = TradeRecord(
        side=Side(_text(values["side"])),
        coin=_text(values["coin"]),
        quantity=_number(values["quantity"]),
        price=_number(values["price"]),
        total=_number(values["total"]),
        quote=KEPT_QUOTE,
        derived=None if derived is None else Amount(_text(derived)),
        fee=_number(values["fee"]),
        fee_coin=_text(values["fee_coin"]),
        occurred=_occurred(values["occurred"], values["time_precision"], values["time_zone"]),
        raw_text=_text(values["raw_text"]),
        platform=_optional_text(values["platform"]),
        note=_optional_text(values["note"]),
    )
    return StoredTrade(
        id=_text(values["id"]),
        record=record,
        created_at=moment_from(values["created_at"]),
        updated_at=moment_from(values["updated_at"]),
    )


def _occurred(text: object, precision: object, zone: object) -> OccurredTime:
    kept_precision = TimePrecision(_text(precision))
    written = _text(text)
    value: date | datetime
    if kept_precision is TimePrecision.DAY:
        value = date.fromisoformat(written)
    else:
        value = datetime.fromisoformat(written)
    return OccurredTime(value, kept_precision, _text(zone))


def _number(text: object) -> Decimal:
    try:
        number = Decimal(_text(text))
    except InvalidOperation as error:
        raise ValueError(f"a kept number is not a number: {text!r}") from error
    if not number.is_finite():
        raise ValueError(f"a kept number is not finite: {text!r}")
    return number


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"a kept value is not text: {value!r}")
    return value


def _optional_text(value: object) -> str | None:
    return None if value is None else _text(value)
