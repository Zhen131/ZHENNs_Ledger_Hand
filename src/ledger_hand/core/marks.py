"""这个文件管一件事：发给账本的一笔买卖，各个格子上的标记。

标记在用户确认之前告诉他，哪个格子不是他自己说的。
有三种：程序算的（``MarkKind.COMPUTED``）、程序推的（``MarkKind.INFERRED``），
和程序觉得多半不对的可疑（``MarkKind.SUSPICIOUS``，永远带原因）。
标记的种类和格子的名字，用的都是账本自己的词，所以标记能原样交给账本。
出处是账本的 ``assistant-link/README.md``，「Unfinished trades and field marks」一节。
账本对标记的规矩，从标记造出来那一刻就生效，写在各个类的说明里。

``marks_for`` 从一条记录算出这笔买卖的所有标记，它不问任何东西，也不读时钟。
程序填的时区、年份和「今天」不标：几乎每笔都有，全标了就没人看了（2026-11-25 定）。
标记发给账本之前，由 ``sent_marks`` 把关。
这个文件不管成交价和市场价怎么比，那是 price_check.py 的事。
"""

from __future__ import annotations

import enum
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from ledger_hand.core.ledger_limits import text_length
from ledger_hand.core.price_check import PriceCheck, PriceVerdict
from ledger_hand.core.trade import (
    Amount,
    Inferred,
    InferredFrom,
    PickedBy,
    PickedFrom,
    TradeRecord,
)

# 账本的 FIELD_MARK_REASON_MAX_LENGTH：按 UTF-16 单元数，
# 和账本的 JavaScript 数字符串长度的办法一样（2026-11-25）。
REASON_MOST = 256

_ELLIPSIS = "…"
_JOIN = "; "

# 所有说「成交价离市场价很远」的原因，开头都是这几个词。
FAR_REASON_START = "far from the market price"


class MarkKind(enum.Enum):
    """一个标记对格子说了什么；枚举的值是账本里对应的词。

    COMPUTED 是程序从别的格子算出来的。INFERRED 是程序假定的，用户没说。
    SUSPICIOUS 是程序觉得多半不对，并且要说为什么。
    """

    COMPUTED = "computed"
    """程序从别的格子算出来的。"""
    INFERRED = "inferred"
    """程序推的，用户没说。"""
    SUSPICIOUS = "suspicious"
    """程序觉得多半不对，并且说了为什么。"""


class Field(enum.Enum):
    """一个能带标记的格子；枚举的值是账本里这个格子的名字。"""

    OCCURRED_DATE = "occurredDate"
    OCCURRED_TIME = "occurredTime"
    OCCURRED_TIME_ZONE = "occurredTimeZone"
    TYPE = "type"
    ASSET_ID = "assetId"
    QUANTITY = "quantity"
    PRICE = "price"
    TOTAL_VALUE = "totalValue"
    QUOTE_ASSET_ID = "quoteAssetId"
    FEE = "fee"
    FEE_ASSET_ID = "feeAssetId"
    COST_RATE = "costRate"
    PLATFORM = "platform"
    NOTE = "note"


# 一个格子挣到两个标记时留哪个：在这个顺序里靠前的。
_KEPT_FIRST = (MarkKind.SUSPICIOUS, MarkKind.INFERRED, MarkKind.COMPUTED)

# 时间的两个格子；只发了日期时，这两个都不标。
_TIME_OF_DAY = frozenset({Field.OCCURRED_TIME, Field.OCCURRED_TIME_ZONE})


def reason_length(text: str) -> int:
    """这个函数按账本的数法给出 ``text`` 的长度：UTF-16 单元，"😀" 算 2。"""
    return text_length(text)


def cut_reason(text: str, most: int = REASON_MOST) -> str:
    """这个函数把 ``text`` 截到最多 ``most`` 个 UTF-16 单元，截过就在末尾加 "…"。

    一个字符绝不劈开：占两个单元的，要么整个留下，要么整个不留。
    举例：300 个字母 → 答 255 个字母加 "…"，共 256 个单元。
    """
    if reason_length(text) <= most:
        return text
    room = most - reason_length(_ELLIPSIS)
    kept: list[str] = []
    used = 0
    for character in text:
        size = reason_length(character)
        if used + size > room:
            break
        kept.append(character)
        used += size
    return "".join(kept) + _ELLIPSIS


@dataclass(frozen=True)
class FieldMark:
    """一个格子上的一个标记：哪个格子、哪一种、为什么（可疑的一定要说）。

    什么时候出错：类型不对抛 TypeError。原因是空白，或者可疑的没有原因，
    或者原因超过 ``REASON_MOST`` 个单元，抛 ValueError。
    """

    field: Field
    kind: MarkKind
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.field, Field) or not isinstance(self.kind, MarkKind):
            raise TypeError("a mark names a Field and a MarkKind")
        reason = self.reason
        if reason is not None and (not isinstance(reason, str) or not reason.strip()):
            raise ValueError("a mark's reason is text that is not blank, or none")
        if self.kind is MarkKind.SUSPICIOUS and self.reason is None:
            raise ValueError("a suspicious mark says why")
        if self.reason is not None and reason_length(self.reason) > REASON_MOST:
            raise ValueError(f"a mark's reason is at most {REASON_MOST} UTF-16 units long")


@dataclass(frozen=True)
class TradeMarks:
    """一笔买卖的所有标记，加上发出去时是空的格子（没发空格子时就是空集）。

    每个格子最多一个标记；空格子只能带可疑的标记，或者不带。

    什么时候出错：一个格子有两个标记，或者空格子带了可疑以外的标记，抛 ValueError。
    """

    marks: tuple[FieldMark, ...] = ()
    empty: frozenset[Field] = frozenset()

    def __post_init__(self) -> None:
        fields = [mark.field for mark in self.marks]
        if len(set(fields)) != len(fields):
            raise ValueError("a cell carries one mark at most")
        for mark in self.marks:
            if mark.field in self.empty and mark.kind is not MarkKind.SUSPICIOUS:
                raise ValueError(f"the empty cell {mark.field.value} can only be suspicious")

    def on(self, field: Field) -> FieldMark | None:
        """这个方法给出 ``field`` 上的标记；没有就返回 ``None``。"""
        return next((mark for mark in self.marks if mark.field is field), None)


# --- 算出各个标记 -------------------------------------------------------

_WORKED_OUT = {
    Amount.QUANTITY: (Field.QUANTITY, "worked out as total ÷ price"),
    Amount.PRICE: (Field.PRICE, "worked out as total ÷ quantity"),
    Amount.TOTAL: (Field.TOTAL_VALUE, "worked out as quantity × price"),
}

_GUESSED = {Inferred.QUOTE: Field.QUOTE_ASSET_ID, Inferred.FEE_COIN: Field.FEE_ASSET_ID}


def marks_for(
    record: TradeRecord, check: PriceCheck | None = None, *, asset_name: str | None = None
) -> TradeMarks:
    """这个函数给出记录 ``record`` 这笔买卖的所有标记；``check`` 是成交价对市场价的比较。

    ``asset_name`` 是账本里这个资产的名字，模型对上资产时写进原因里。
    举例：买 0.01 个 BTC，成交价 950 USDT，总数是算出来的，BTC 市场价 64880 USDT
    → 成交金额标「程序算的」，成交价标「可疑」。
    """
    return marks_from(
        coin=record.coin,
        derived=record.derived,
        inferred=record.inferred,
        inferred_from=record.inferred_from,
        picked=record.picked,
        picked_from=record.picked_from,
        check=check,
        asset_name=asset_name,
    )


def marks_from(
    *,
    coin: str,
    derived: Amount | None,
    inferred: frozenset[Inferred],
    inferred_from: InferredFrom | None,
    picked: str | None,
    check: PriceCheck | None,
    asset_name: str | None = None,
    picked_from: PickedFrom | None = None,
    doubts: tuple[FieldMark, ...] = (),
    assumed: tuple[FieldMark, ...] = (),
    empty: frozenset[Field] = frozenset(),
) -> TradeMarks:
    """这个函数从一笔买卖的依据，给出它所有的标记。``marks_for`` 把记录的依据交给它。

    每个格子挣到哪个标记：
    - 程序算的：程序算出来的那个数（``derived``）。
    - 推的：猜的钱，取自资产在账本里最近一笔买卖。
      那笔既不是 USDT 也不是美元时，取资产自己的钱（``own_money_reason``）。
      对上的资产（``picked``）也是推的，原因里说是模型、公司名表还是用户以前的回答对上的。
    - 可疑：成交价离市场价很远。
    ``doubts`` 是检查一张牌时找到的可疑标记，原因里带用户说的值。
    它们是格子自己不对，或者三个数对不上。
    ``assumed`` 是牌挣到的其他标记（"25U" 当成总数）。
    ``empty`` 是发出去时是空的格子，空格子上程序算的和推的标记根本不做。
    举例：成交价既在三个数对不上里，又离市场价很远。
    这时只留一个可疑标记，对不上的原因排前面。
    """
    found: list[FieldMark] = []
    if derived is not None:
        field, reason = _WORKED_OUT[derived]
        found.append(FieldMark(field, MarkKind.COMPUTED, reason))
    for guess in sorted(inferred, key=lambda one: one.name):
        if inferred_from is not None:
            found.append(
                FieldMark(_GUESSED[guess], MarkKind.INFERRED, _guess_reason(inferred_from))
            )
    if picked is not None:
        found.append(
            FieldMark(
                Field.ASSET_ID,
                MarkKind.INFERRED,
                _picked_reason(coin, picked, asset_name, picked_from),
            )
        )
    found.extend(assumed)
    found.extend(doubts)
    if check is not None and check.verdict is PriceVerdict.FAR:
        found.append(FieldMark(Field.PRICE, MarkKind.SUSPICIOUS, far_reason(coin, check)))
    kept = [mark for mark in found if mark.field not in empty or mark.kind is MarkKind.SUSPICIOUS]
    return TradeMarks(marks=_one_a_cell(kept), empty=empty)


def _guess_reason(source: InferredFrom) -> str:
    day = source.occurred.date().isoformat()
    if source.own_money is not None:
        return own_money_reason(source)
    return cut_reason(
        f"assumed from the last {source.asset} trade in the ledger "
        f"({source.trade_id}, {day}), which used {source.money}"
    )


def own_money_reason(source: InferredFrom) -> str:
    """这个函数给出为什么一种钱是取资产自己的钱、而不是取最近一笔买卖的钱。

    举例："assumed from KO's own currency in the ledger, USD; the last KO
    trade (t-ko, 2026-11-20) used EUR, not USDT or USD"。
    """
    day = source.occurred.date().isoformat()
    return cut_reason(
        f"assumed from {source.asset}'s own currency in the ledger, {source.own_money}; "
        f"the last {source.asset} trade ({source.trade_id}, {day}) used {source.money}, "
        "not USDT or USD"
    )


def _picked_reason(coin: str, picked: str, name: str | None, source: PickedFrom | None) -> str:
    """这个函数给出资产格子为什么是推的：用户的话、代码、账本里的名字，以及是谁对上的。

    举例：'"微软的股票" was taken as MSFT (Microsoft) from the program's table of common
    company names'。没有 ``source`` 就是模型对上的，那是加公司名表之前的说法。
    """
    named = named_asset(coin, name)
    if source is not None and source.by is PickedBy.ANSWER and source.day is not None:
        return cut_reason(f'"{picked}" was taken as {named} from your answer on {source.day}')
    if source is not None:
        return cut_reason(f'"{picked}" was taken as {named} from {source.by.value}')
    return cut_reason(
        f'"{picked}" was matched to {named} from the ledger\'s list of assets by the model'
    )


def named_asset(code: str, name: str | None) -> str:
    """这个函数给出一个资产说出口的样子：代码，后面括号里是账本里的名字。

    举例：``named_asset("MSFT", "Microsoft")`` → 答 "MSFT (Microsoft)"。
    名字没有、或和代码一样，就不重复：``named_asset("MSFT", "MSFT")`` 和
    ``named_asset("MSFT", None)`` 都答 "MSFT"。

    为什么：产品负责人 2026-11-27 走查时，看到账本里 MSFT 的名字就是 MSFT，
    却显示成 "MSFT (MSFT)"。名字必须和代码一模一样才省略：
    "msft" 或 " MSFT" 仍然要说（"MSFT (msft)"），2026-11-28 定。
    """
    return f"{code} ({name})" if name and name != code else code


def far_reason(asset: str, check: PriceCheck) -> str:
    """这个函数给出为什么离市场价很远的成交价是可疑的，带上它依据的每个数。

    举例："far from the market price of BTC in the ledger, 64880 USDT on
    2026-11-24 (about 68 times lower)"。

    什么时候出错：这个比较的结果不是「远」，抛 ValueError。
    """
    market = check.market
    if check.verdict is not PriceVerdict.FAR or market is None or check.times is None:
        raise ValueError("only a price far from the market price has this reason")
    day = f" on {market.day.isoformat()}" if market.day is not None else ""
    way = "higher" if check.higher else "lower"
    figure = _plain(market.price.amount)
    return cut_reason(
        f"{FAR_REASON_START} of {asset} in the ledger, {figure} {market.price.currency}{day} "
        f"(about {_plain(check.times)} times {way})"
    )


def _plain(value: Decimal) -> str:
    """这个函数把一个数写全，不用指数。举例：6.488E+4 → 答 64880。"""
    return format(value.normalize(), "f") if value == value.to_integral() else format(value, "f")


def _one_a_cell(found: Iterable[FieldMark]) -> tuple[FieldMark, ...]:
    """这个函数让每个格子只留一个标记：留最强的，被丢掉的原因放在留下的原因前面。"""
    by_field: dict[Field, FieldMark] = {}
    for mark in found:
        held = by_field.get(mark.field)
        by_field[mark.field] = mark if held is None else _stronger(held, mark)
    return tuple(by_field[field] for field in Field if field in by_field)


def _stronger(one: FieldMark, other: FieldMark) -> FieldMark:
    """这个函数给一个格子上的两个标记，留下强的那个，另一个的原因放在它的原因前面。

    先截被丢掉的那个原因，再截留下的，这样两个能放进一条里。
    举例：成交价既是算出来的、又离市场价很远 → 留可疑，
    原因 "worked out as total ÷ quantity; far from the market price ..."。
    """
    if one.kind is MarkKind.SUSPICIOUS and other.kind is MarkKind.SUSPICIOUS:
        return _both_suspicious(one, other)
    if _KEPT_FIRST.index(other.kind) < _KEPT_FIRST.index(one.kind):
        one, other = other, one
    if other.reason is None:
        return one
    own = cut_reason(one.reason) if one.reason is not None else ""
    room = REASON_MOST - reason_length(own) - (reason_length(_JOIN) if own else 0)
    if room < reason_length(_ELLIPSIS) + 1:
        return one
    dropped = cut_reason(other.reason, room)
    return FieldMark(one.field, one.kind, f"{dropped}{_JOIN}{own}" if own else dropped)


def _both_suspicious(own: FieldMark, far: FieldMark) -> FieldMark:
    """这个函数把一个格子上的两个可疑标记合成一个。

    格子自己哪里不对排前面，离市场价远排后面。

    离市场价远的那条原因（以 ``FAR_REASON_START`` 开头）永远排第二，不管谁先来。
    两条放不下时，先截第二条。
    举例："you said the total was 200 USDT, ...; far from the market price of SOL ..."。
    """
    if own.reason is not None and own.reason.startswith(FAR_REASON_START):
        own, far = far, own
    first = cut_reason(own.reason or "")
    room = REASON_MOST - reason_length(first) - reason_length(_JOIN)
    if far.reason is None or room < reason_length(_ELLIPSIS) + 1:
        return FieldMark(own.field, MarkKind.SUSPICIOUS, first)
    return FieldMark(
        own.field, MarkKind.SUSPICIOUS, f"{first}{_JOIN}{cut_reason(far.reason, room)}"
    )


# 手续费用的钱不是这笔买卖付的钱时，原因的开头。
FEE_MONEY_REASON_START = "the fee is in"


def fee_money_mark(fee_money: str, paid: str) -> FieldMark:
    """这个函数给出手续费用的钱和买卖付的钱不同时，手续费那一格的可疑标记。

    举例：一笔记成用 USD 付的买卖，手续费是 EUR → 原因 "the fee is in EUR, but this
    trade is recorded as paid in USD; check which money you paid in"。
    只标记，不改任何东西（派活会话 2026-11-26 复核 87D2 时定）。
    """
    return FieldMark(
        Field.FEE_ASSET_ID,
        MarkKind.SUSPICIOUS,
        cut_reason(
            f"{FEE_MONEY_REASON_START} {fee_money}, but this trade is recorded as paid in "
            f"{paid}; check which money you paid in"
        ),
    )


# 用户说没有手续费、按 0 算时，手续费那一格和它的钱那一格上的原因。
NO_FEE_REASON = 'you said "{words}", so the fee is taken as 0'
NO_FEE_MONEY_REASON = (
    'a fee of 0 is taken in the money this trade is paid in, {money}; you said "{words}"'
)


def no_fee_marks(words: str, money: str | None) -> tuple[FieldMark, ...]:
    """这个函数给出用户说了 ``words``（没有手续费）、手续费按 0 算时，要加的两个推的标记。

    手续费那一格的原因里引用用户的话。手续费的钱 ``money`` 是买卖付的钱，
    发出去时带了钱，它也标。
    举例："没有手续费"，买卖用 USD 付 → 两个标记，原因是
    'you said "没有手续费", so the fee is taken as 0' 和
    'a fee of 0 is taken in the money this trade is paid in, USD; you said "没有手续费"'。
    没有钱就只标手续费，因为空格子只能标可疑。

    为什么标推的：用户没说数，是程序把「没有手续费」当成 0。
    产品负责人 2026-11-28 定：说没有手续费就是 0，标出来让他存之前看见。
    0 的手续费用买卖的钱算，账本也是这么说的。
    """
    fee = FieldMark(Field.FEE, MarkKind.INFERRED, cut_reason(NO_FEE_REASON.format(words=words)))
    if not money:
        return (fee,)
    reason = cut_reason(NO_FEE_MONEY_REASON.format(money=money, words=words))
    return (fee, FieldMark(Field.FEE_ASSET_ID, MarkKind.INFERRED, reason))


# 用户说的时间点名了账本时区以外的时区时，原因的开头。
OTHER_ZONE_REASON_START = "you said"


def other_zone_mark(words: str, zone: str, *, date_only: bool) -> FieldMark:
    """这个函数给出时间点名了别的时区、却按账本时区写时，那一格的可疑标记。

    举例："北京时间"，账本时区是 Europe/Budapest → 原因 'you said "北京时间", which
    names another time zone; this time is written in Europe/Budapest, the
    ledger's zone, and was not converted'。
    标在时刻上；只发了日期时，标在日期上。只标记，不改任何东西（派活会话 2026-11-27 定）。
    """
    return FieldMark(
        Field.OCCURRED_DATE if date_only else Field.OCCURRED_TIME,
        MarkKind.SUSPICIOUS,
        cut_reason(
            f'{OTHER_ZONE_REASON_START} "{words}", which names another time zone; this time '
            f"is written in {zone}, the ledger's zone, and was not converted"
        ),
    )


def with_mark(marks: TradeMarks, mark: FieldMark) -> TradeMarks:
    """这个函数给 ``marks`` 加上 ``mark``，一个格子仍只留一个：留强的，另一个的原因排前面。

    两个都是可疑的，就合成一个。
    """
    return TradeMarks(marks=_one_a_cell((*marks.marks, mark)), empty=marks.empty)


class _Sendable(Protocol):
    """``fields_sent`` 要读的东西：账本里的买卖和牌都能用。"""

    @property
    def occurred(self) -> datetime | None: ...
    @property
    def date_only(self) -> bool: ...
    @property
    def quantity(self) -> Decimal | None: ...
    @property
    def price(self) -> Decimal | None: ...
    @property
    def total(self) -> Decimal | None: ...
    @property
    def quote(self) -> str | None: ...
    @property
    def fee(self) -> Decimal | None: ...
    @property
    def fee_asset(self) -> str | None: ...
    @property
    def platform(self) -> str: ...
    @property
    def note(self) -> str: ...
    @property
    def cost_rate(self) -> Decimal | None: ...


# 一张牌除了日期之外可以空着的格子，以及存它们的字段名。
_MAY_BE_EMPTY = (
    (Field.QUANTITY, "quantity"),
    (Field.PRICE, "price"),
    (Field.TOTAL_VALUE, "total"),
    (Field.QUOTE_ASSET_ID, "quote"),
    (Field.FEE, "fee"),
    (Field.FEE_ASSET_ID, "fee_asset"),
)


def fields_sent(facts: _Sendable) -> frozenset[Field]:
    """这个函数给出一笔买卖或一张牌发出去时带值的格子。

    只有日期就不发具体时刻；没有日期就一点时间也不发。
    平台或备注是空的、没有汇率，都当没有发；牌上空着的格子也当没有发。
    举例：牌上没人说手续费 → ``fee`` 和 ``feeAssetId`` 都不发。
    """
    given = set(Field) - {Field.PLATFORM, Field.NOTE, Field.COST_RATE}
    if facts.occurred is None:
        given -= {Field.OCCURRED_DATE, *_TIME_OF_DAY}
    elif facts.date_only:
        given -= _TIME_OF_DAY
    for field, name in _MAY_BE_EMPTY:
        if getattr(facts, name) is None:
            given.discard(field)
    if facts.platform:
        given.add(Field.PLATFORM)
    if facts.note:
        given.add(Field.NOTE)
    if facts.cost_rate is not None:
        given.add(Field.COST_RATE)
    return frozenset(given)


@dataclass(frozen=True)
class SentMark:
    """一个标记交给账本的样子：三个键，都是文字，这里不检查。

    它就是发出去的内容，由账本（或演示账本）按它自己的规矩检查。
    举例：("price", "suspicious", "far from ...")。
    """

    field: str
    kind: str
    reason: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        """这个方法给出标记的三个键 ``field``、``kind``、``reason``。"""
        return {"field": self.field, "kind": self.kind, "reason": self.reason}


def sent_marks(marks: TradeMarks, sent: frozenset[Field]) -> tuple[SentMark, ...]:
    """这个函数给出标记离开程序去账本时的样子，``sent`` 是这笔买卖发出去时带值的格子。

    不在 ``sent`` 里的格子（发的是空的，或者没发），只保留可疑的标记。
    时刻和时区两格没发时，一个标记也不留。
    """
    kept: list[SentMark] = []
    for mark in marks.marks:
        if mark.field not in sent and (
            mark.kind is not MarkKind.SUSPICIOUS or mark.field in _TIME_OF_DAY
        ):
            continue
        kept.append(SentMark(mark.field.value, mark.kind.value, mark.reason))
    return tuple(kept)
