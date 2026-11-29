"""这个文件管一件事：向账本要汇率，一份提议里每一对钱只问一次。

一笔买卖用 P 这种钱付，买的资产账本是用 Q 定成交价的。
送出前，要拿它的汇率和账本自己的 P 对 Q 汇率比一比（``core/ledger_rate.py``）。
这件事由程序自己去问，不让模型问（账本的工具 ``list_exchange_rates``）。

``looked_up`` 对提议里每一对钱问账本一次，细则在它自己的说明里。
``ledger_note`` 对一笔买卖说比较的结果（``LedgerRateNote``）：

- 挑出的那行（``core/ledger_rate.pick``）拿来比。
  但它的日期早于同样付法的上一笔，就改拿上一笔比。谁更近用谁，一样近用账本的汇率。
- 没有合适的行：拿上一笔比，和以前一样。
- 账本没有这个工具（旧版）：拿上一笔比，和以前一样，别的不说。

比较用买卖自己的日子（按它自己的时区）。没说日子的，按用户的时区取今天，并说明这一点。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ledger_hand.core.cost_rate import RateReference
from ledger_hand.core.ledger_rate import (
    NO_RATE_TOOL,
    LedgerRateNote,
    LedgerRateOutcome,
    RateList,
    RateRequest,
    pick,
    rate_gap,
)
from ledger_hand.core.ledger_records import Asset, AssetKind
from ledger_hand.core.zones import zone_named
from ledger_hand.ports import LedgerError, LedgerErrorKind, LedgerPort

# 账本拒绝这个问题时，原样说账本自己话的那几个代码。
# 别的失败都用程序自己的话说（2026-11-27 定）。
QUOTED_CODES = frozenset(
    {
        "INVALID_ARGUMENTS",
        "INVALID_DATE",
        "START_DATE_AFTER_END_DATE",
        "ASSET_NOT_FOUND",
        "ASSET_IS_NOT_CURRENCY",
        "UNEXPECTED_PROGRAM_ERROR",
    }
)
_LATE = "the ledger took too long to answer"
_CHANGING = "the ledger kept changing while they were read"
_CHANGED = "LEDGER_CHANGED_START_FROM_FIRST_PAGE"


@dataclass(frozen=True, kw_only=True)
class Looked:
    """这个类是向账本要一对钱之间汇率的结果。

    账本答了，就有 ``rates`` 和两种钱的标识。
    没答，``outcome`` 说明怎么收场，带账本的代码和原话，或程序自己的话。
    """

    outcome: LedgerRateOutcome | None = None
    rates: RateList | None = None
    paid_id: str | None = None
    own_id: str | None = None
    code: str | None = None
    message: str | None = None
    why: str | None = None


def trade_day(occurred_day: date | None, now: datetime, zone: str) -> tuple[date, bool]:
    """这个函数返回一笔买卖拿来比汇率的日子，以及这个日子是不是它自己说的。

    ``occurred_day`` 是买卖按自己时区的日子；没说就取 ``zone`` 的今天。
    举例：没说日子，现在是布达佩斯 2026-11-24 10:00 → 答 2026-11-24，不是它说的。
    """
    if occurred_day is not None:
        return occurred_day, True
    return now.astimezone(zone_named(zone)).date(), False


def looked_up(
    ledger: LedgerPort,
    assets: Mapping[str, Asset],
    pairs: Mapping[tuple[str, str], Sequence[date]],
) -> dict[tuple[str, str], Looked]:
    """这个函数对每一对（付的钱，资产自己的钱）向账本要汇率，``pairs`` 里是这一对买卖的日子。

    两种钱都按账本的标识问，标识取自这份提议已经拿到的资产清单。
    问到这一对买卖里最晚的那天，一页页读到最早的那天。
    清单里没有的钱、两个资产共用的钱、不是现金的钱，都不去问：
    账本只会回 ``ASSET_NOT_FOUND`` 或 ``ASSET_IS_NOT_CURRENCY``。
    这时只说账本没有这两种钱之间的汇率。

    账本问不了也不拦这笔买卖：照样送出，汇率和同样付法的上一笔比，和以前一样。
    哪种失败用程序自己的话说、哪种用账本的话说，只看代码（``QUOTED_CODES``）。
    """
    found: dict[tuple[str, str], Looked] = {}
    for (paid, own), days in pairs.items():
        paid_asset, own_asset = assets.get(paid), assets.get(own)
        if not _cash(paid_asset) or not _cash(own_asset):
            found[(paid, own)] = Looked(outcome=LedgerRateOutcome.NONE_FITTING)
            continue
        assert paid_asset is not None and own_asset is not None
        request = RateRequest(
            currency_id=paid_asset.id,
            other_id=own_asset.id,
            last_day=max(days),
            enough_day=min(days),
        )
        try:
            listed = ledger.exchange_rates(request)
        except LedgerError as error:
            found[(paid, own)] = _failed(error)
            continue
        found[(paid, own)] = Looked(rates=listed, paid_id=paid_asset.id, own_id=own_asset.id)
    return found


def _cash(asset: Asset | None) -> bool:
    return asset is not None and asset.kind is AssetKind.CASH


def _failed(error: LedgerError) -> Looked:
    if error.code == NO_RATE_TOOL:
        return Looked(outcome=LedgerRateOutcome.NO_TOOL, code=error.code)
    if error.code in QUOTED_CODES:
        return Looked(outcome=LedgerRateOutcome.REFUSED, code=error.code, message=error.message)
    if error.kind is LedgerErrorKind.TIMED_OUT:
        why: str | None = _LATE
    elif error.code == _CHANGED:
        why = _CHANGING
    else:
        why = None
    return Looked(outcome=LedgerRateOutcome.NOT_READ, code=error.code, why=why)


def ledger_note(
    rate: Decimal,
    looked: Looked,
    day: date,
    *,
    day_said: bool,
    reference: RateReference | None,
    limit: Decimal,
) -> LedgerRateNote:
    """这个函数说账本的汇率对一笔买卖（汇率是 ``rate``，日子是 ``day``）比出了什么。

    ``reference`` 是同样付法的上一笔，没有就是 ``None``。
    ``limit`` 是差多少个百分点算远。
    举例：买卖日子 2026-11-24，挑出的汇率行是 2026-11-22 的 → ``days_apart`` 为 2。
    """
    if looked.outcome is not None:
        return LedgerRateNote(
            outcome=looked.outcome,
            day=day,
            day_said=day_said,
            code=looked.code,
            message=looked.message,
            why=looked.why,
            limit=limit,
        )
    assert looked.rates is not None and looked.paid_id is not None and looked.own_id is not None
    picked, passed_over = pick(looked.rates.rows, looked.paid_id, looked.own_id, day)
    if picked is None:
        return LedgerRateNote(
            outcome=LedgerRateOutcome.NONE_FITTING,
            day=day,
            day_said=day_said,
            passed_over=passed_over,
            limit=limit,
        )
    gap = rate_gap(rate, picked)
    older = reference is not None and picked.day < reference.day
    return LedgerRateNote(
        outcome=LedgerRateOutcome.OLDER_THAN_TRADE if older else LedgerRateOutcome.COMPARED,
        day=day,
        day_said=day_said,
        picked=picked,
        gap=gap,
        far=not older and gap > limit / 100,
        limit=limit,
        days_apart=(day - picked.day).days,
        passed_over=passed_over,
    )
