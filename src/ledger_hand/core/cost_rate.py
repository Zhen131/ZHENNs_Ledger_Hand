"""这个文件管一件事：买卖用的钱和资产自己的钱不是一种时，两种钱之间的汇率。

一笔买卖可以用一种钱付，买账本里用另一种钱定价的资产。
比如用 128 欧元买 2 股 KO，KO 用美元定价。这时账本要一个汇率（``costRate``），
意思是一个单位付出去的钱，值资产自己的钱多少。
出处是账本的 ``assistant-link/README.md``，
「Paying in a currency other than the asset's own needs costRate」一节。
助手读不到账本的汇率，所以用用户说的「每股多少」算：

    汇率 = 数量 × 说的成交价 ÷ 付出的总数

结果四舍五入到 ``RATE_PLACES``（10）位小数，末尾的零去掉，账本照原样收（最多 18 位）。
举例：2 股、每股 69.5 美元、付 128 欧元 → 2 × 69.5 ÷ 128 = 1.0859375（1 欧元合美元）。
付出的总数不含外汇手续费，那算手续费（2026-11-25 定，88 第 28、29 条）。
汇率怎么写出来，由 arithmetic.py 的 ``written`` 管。这个文件不读账本，也不读时钟。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ledger_hand.core.arithmetic import (
    round_half_up,
    without_ending_zeros,
    working_context,
    written,
)
from ledger_hand.core.ledger_rate import LedgerRateNote, LedgerRateOutcome
from ledger_hand.core.ledger_records import LedgerTrade
from ledger_hand.core.marks import (
    REASON_MOST,
    Field,
    FieldMark,
    MarkKind,
    TradeMarks,
    cut_reason,
    far_reason,
    own_money_reason,
    reason_length,
)
from ledger_hand.core.price_check import PriceCheck, PriceVerdict
from ledger_hand.core.trade import SaidPrice

# 汇率算到小数点后几位。10 位够准。
# 几千块的一笔买卖，账本用它算的成本，误差小于百万分之一美元。账本最多收 18 位。
# 合同作者 2026-11-25 选的，没有出处。
RATE_PLACES = 10

_JOIN = "; "
_AS_OF_TODAY = "no day was said, so it was compared as of today"
_ELLIPSIS = "…"


def rate_of(quantity: Decimal, said: Decimal, total: Decimal) -> Decimal:
    """这个函数算汇率：``quantity × said ÷ total``，四舍五入到 ``RATE_PLACES`` 位，末尾的零去掉。

    举例：数量 2、说的成交价 69.5、总数 128 → 答 1.0859375。
    举例：3、36.2、100 → 答 1.086。

    什么时候出错：三个数有一个不大于 0，或者四舍五入后汇率成了 0，抛 ValueError。
    """
    if quantity <= 0 or said <= 0 or total <= 0:
        raise ValueError("a rate is worked out from figures above 0")
    context = working_context()
    exact = context.divide(context.multiply(quantity, said), total)
    rounded = round_half_up(exact, RATE_PLACES)
    if rounded <= 0:
        raise ValueError(f"the rate of {quantity} × {said} ÷ {total} rounds to 0")
    return without_ending_zeros(rounded)


@dataclass(frozen=True, kw_only=True)
class RateReference:
    """拿来和新汇率比的那笔旧买卖：它的汇率、编号、日期和资产。

    举例：账本里 AAPL 那笔，编号 "t-ko-eur"，2026-11-03，汇率 1.0859。
    """

    rate: Decimal
    trade_id: str
    day: date
    asset: str


def reference_in(
    trades: Sequence[LedgerTrade],
    paid: str,
    own_money: str,
    priced_in: Mapping[str, str],
    now: datetime,
) -> RateReference | None:
    """这个函数找出 ``now`` 以前、用 ``paid`` 付的、带汇率的最近一笔买卖。

    只要这笔买卖的资产，在 ``priced_in`` 里也是用 ``own_money`` 定价的。没有就返回 ``None``。
    举例：2026-11-03 用欧元买 AAPL，汇率 1.0859，
    它就是之后用欧元买 KO 的参照，两只股票都用美元定价。
    """
    found = [
        trade
        for trade in trades
        if trade.facts.quote == paid
        and trade.facts.cost_rate is not None
        and priced_in.get(trade.facts.asset) == own_money
        and trade.facts.occurred <= now
    ]
    if not found:
        return None
    latest = max(found, key=lambda trade: trade.facts.occurred)
    rate = latest.facts.cost_rate
    assert rate is not None
    return RateReference(
        rate=rate, trade_id=latest.id, day=latest.facts.day, asset=latest.facts.asset
    )


def far_from_reference(rate: Decimal, reference: Decimal, share: Decimal) -> bool:
    """这个函数回答：``rate`` 离 ``reference`` 的距离，超没超过 ``reference`` 的 ``share``。

    往高往低都算。刚好等于这个比例不算远。
    举例：10.859375 对 1.0859，share 0.1 → 答 True。
    举例：1.0859375 对 1.0859，share 0.1 → 答 False。
    这个比例在设置里，默认是百分之十。

    什么时候出错：``reference`` 不大于 0，抛 ValueError。
    """
    if reference <= 0:
        raise ValueError("a rate is compared with a reference above 0")
    context = working_context()
    return abs(context.subtract(context.divide(rate, reference), 1)) > share


@dataclass(frozen=True, kw_only=True)
class RateNote:
    """一笔用别种钱付的买卖最后怎么了，给说话和记录用。

    ``rate`` 是发出去的汇率，``said`` 是用户用资产自己的钱说的成交价。
    ``quantity`` 和 ``total`` 是算汇率用的两个数。
    ``each`` 是一个单位怎么称呼（「一股」「一个币」）。
    ``reference`` 是拿来比的旧买卖，没有就是 ``None``；``reference_far`` 是离它远不远。
    ``market`` 是说的成交价和市场价比的结果，没比就是 ``None``。
    ``dropped_disagrees`` 是用付出的钱说的成交价没被采用，而且和总数除以数量对不上。
    ``ledger`` 是账本自己的汇率比的结果（``LedgerRateNote``），没问账本就是 ``None``。
    和账本的汇率比过时，``reference`` 是 ``None``，``reference_far`` 是 False。
    """

    rate: Decimal
    said: SaidPrice
    quantity: Decimal
    total: Decimal
    each: str
    reference: RateReference | None = None
    reference_far: bool = False
    market: PriceCheck | None = None
    dropped_disagrees: bool = False
    ledger: LedgerRateNote | None = None

    @property
    def market_far(self) -> bool:
        """这个方法回答：说的成交价离账本的市场价远不远。"""
        return self.market is not None and self.market.verdict is PriceVerdict.FAR


def rate_mark(note: RateNote, asset: str) -> FieldMark:
    """这个函数给用别种钱付的买卖的汇率，做出那一个标记，带上它依据的所有原因。

    汇率离参照远，或者说的成交价离市场价远，标记就是可疑。
    不然，说的成交价的钱是猜的，标记就是推的；钱是说明白的，标记就是程序算的。
    举例：原因写成 "worked out from the 69.5 USD a share you said: 2 × 69.5 ÷ 128"。
    """
    said = note.said
    plain: list[str] = []
    source = said.guessed_from
    if source is not None and source.own_money is not None:
        plain.append(f"the money of the price said was {own_money_reason(source)}")
    elif source is not None:
        plain.append(
            f"the money of the price said was assumed from the last {source.asset} trade in the "
            f"ledger ({source.trade_id}, {source.occurred.date().isoformat()}), "
            f"which used {source.money}"
        )
    plain.append(
        f"worked out from the {written(said.amount)} {said.money} {note.each} you said: "
        f"{written(note.quantity)} × {written(said.amount)} ÷ {written(note.total)}"
    )
    doubts: list[str] = []
    ledger = note.ledger
    if ledger is not None and ledger.outcome is LedgerRateOutcome.COMPARED and ledger.far:
        doubts.append(ledger_far_reason(ledger, said.paid, said.money))
    elif ledger is not None and ledger.picked is not None and not ledger.day_said:
        plain.append(_AS_OF_TODAY)
    reference = note.reference
    if note.reference_far and reference is not None:
        doubts.append(
            f"{written(note.rate)} is far from {written(reference.rate)} of the {said.paid} "
            f"trade on {reference.day.isoformat()}"
        )
    market = note.market
    if market is not None and market.verdict is PriceVerdict.FAR:
        doubts.append(
            f"the {written(said.amount)} {said.money} {note.each} you said is "
            f"{far_reason(asset, market)}"
        )
    if not doubts:
        kind = MarkKind.INFERRED if source is not None else MarkKind.COMPUTED
        return FieldMark(Field.COST_RATE, kind, cut_reason(_JOIN.join(plain)))
    # 和别的标记一样，被挤出的那一类原因排在前面，也先被截。
    # 这样可疑的原因在放得下时能完整留着。
    kept = cut_reason(_JOIN.join(doubts))
    room = REASON_MOST - reason_length(kept) - reason_length(_JOIN)
    if room <= reason_length(_ELLIPSIS):
        return FieldMark(Field.COST_RATE, MarkKind.SUSPICIOUS, kept)
    dropped = cut_reason(_JOIN.join(plain), room)
    return FieldMark(Field.COST_RATE, MarkKind.SUSPICIOUS, f"{dropped}{_JOIN}{kept}")


def ledger_far_reason(ledger: LedgerRateNote, paid: str, own_money: str) -> str:
    """这个函数给出汇率离账本自己的汇率太远时的原因。

    先写那个汇率（1 个 ``paid`` 合多少 ``own_money``）和它的日期，
    再写它从哪儿来，最后写比这笔买卖早几天。
    举例："far from the ledger's rate 1.3 USD for 1 EUR on 2026-11-20 (typed in by hand)"。
    """
    picked = ledger.picked
    assert picked is not None
    reason = (
        f"far from the ledger's rate {written(picked.converted)} {own_money} for 1 {paid} "
        f"on {picked.day.isoformat()} ({picked.row.where_from}"
    )
    if ledger.long_ago:
        reason += f", {ledger.days_apart} days before the trade"
    reason += ")"
    if not ledger.day_said:
        reason += f"; {_AS_OF_TODAY}"
    return reason


def price_in_paid_reason(paid: str) -> str:
    """这个函数给出成交价是用「总数除以数量」算出来时的原因，用的是付出去的钱。"""
    return f"worked out as total ÷ quantity, in {paid}"


def with_rate_marks(marks: TradeMarks, note: RateNote, asset: str) -> TradeMarks:
    """这个函数给用别种钱付的买卖的 ``marks`` 换上汇率的标记和成交价的钱。

    算出来的成交价标明它用的是付出去的钱（"worked out as total ÷ quantity, in EUR"）。
    汇率得到唯一的一个标记（``rate_mark``）。别的标记原样留着。
    """
    kept: list[FieldMark] = []
    for mark in marks.marks:
        if mark.field is Field.PRICE and mark.kind is MarkKind.COMPUTED:
            mark = FieldMark(Field.PRICE, MarkKind.COMPUTED, price_in_paid_reason(note.said.paid))
        if mark.field is not Field.COST_RATE:
            kept.append(mark)
    kept.append(rate_mark(note, asset))
    ordered = tuple(sorted(kept, key=lambda mark: list(Field).index(mark.field)))
    return TradeMarks(marks=ordered, empty=marks.empty)
