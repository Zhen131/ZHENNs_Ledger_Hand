"""这个文件管两件事：从用户的话读出新值，和把新值放进找到的那笔买卖。

read_new_value 先只读话本身，那时还没找到买卖，按要改的那一栏来读。
changed_trade 再把值放进找到的买卖，要用到这笔买卖现有的数。
程序从不猜。模型抄来的新值只是用户的原话，数是程序读出来的。
出来的买卖里每个数，不是账本的、用户的，就是程序算的，没有一个是模型的。

这个文件不管怎么找到那笔买卖，也不管发提议，那在 flows/editing.py。
一个决定：「美金」「刀」这类含糊的钱词，当成这一栏现在用的那种钱。
条件是这一栏现在用 USDT 或美元；记账时同一笔买卖直接说明钱，也是这个规矩。
2026-11-25 产品负责人定。
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ledger_hand.assistant.narrowing import assets_named
from ledger_hand.core.assets import MoneyReading
from ledger_hand.core.ledger_limits import (
    NOTE_MAX_LENGTH,
    PLATFORM_MAX_LENGTH,
    fits_digit_limits,
    text_length,
)
from ledger_hand.core.ledger_records import Asset, Pricing, TradeFacts
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES, table_of
from ledger_hand.core.numbers import CHINESE_COUNTERS, NotANumber, Recognised, Unsure, read_amount
from ledger_hand.core.timeparse import TimeRecognised, TimeRefused, TwoCandidates, read_time
from ledger_hand.core.trade import Amount, Side, TimePrecision
from ledger_hand.core.validation import amounts_agree, third_amount
from ledger_hand.extraction.answer_words import SIDE_WORDS, tidy

_NUMBER_FIELDS = {
    "quantity": Amount.QUANTITY,
    "price": Amount.PRICE,
    "total": Amount.TOTAL,
    "fee": None,
}
_ASSET_FIELDS = frozenset({"asset", "quote_currency", "fee_currency"})
_TEXT_FIELDS = {"platform": PLATFORM_MAX_LENGTH, "note": NOTE_MAX_LENGTH}
# 改了某一个数后，另外两个里先提供哪个跟着变。
_FOLLOWERS = {
    Amount.QUANTITY: (Amount.TOTAL, Amount.PRICE),
    Amount.PRICE: (Amount.TOTAL, Amount.QUANTITY),
    Amount.TOTAL: (Amount.PRICE, Amount.QUANTITY),
}
# 程序说话时，每一栏用的叫法。
FIELD_WORDS = {
    "quantity": "quantity",
    "price": "price",
    "total": "total",
    "fee": "fee",
    "time": "time",
    "side": "side",
    "asset": "asset",
    "quote_currency": "money it is priced in",
    "fee_currency": "asset the fee is taken in",
    "platform": "platform",
    "note": "note",
}


@dataclass(frozen=True)
class NumberValue:
    """读出的一个数，和写在它旁边的单位（照原样写）；没有单位就是 None。"""

    value: Decimal
    unit: str | None = None


@dataclass(frozen=True)
class TimeValue:
    """读出的一个时刻，带着时区偏移，和读它时用的时区名。"""

    moment: datetime
    zone: str | None = None


@dataclass(frozen=True)
class SideValue:
    side: Side


@dataclass(frozen=True)
class AssetValue:
    """账本里一个资产的代码。"""

    code: str


@dataclass(frozen=True)
class TextValue:
    text: str


type NewValue = NumberValue | TimeValue | SideValue | AssetValue | TextValue


@dataclass(frozen=True)
class NotTaken:
    """新值没被采用，以及为什么，用程序的话写给用户看。"""

    words: str


@dataclass(frozen=True)
class Fix:
    """把数量、成交价、成交金额改回对得上的一种办法：哪个跟着变，和改完后的三个数。"""

    follows: Amount
    quantity: Decimal
    price: Decimal
    total: Decimal


@dataclass(frozen=True)
class Fixes:
    """新的数让数量、成交价、成交金额对不上：几种改回去的办法，让用户选。"""

    changed: Amount
    fixes: tuple[Fix, ...]


@dataclass(frozen=True)
class Unchanged:
    """这笔买卖已经是这个值，没有要改的。"""


def _not_read(words: str, field: str, why: str) -> NotTaken:
    return NotTaken(
        f"I could not take {words!r} as the new {FIELD_WORDS[field]}: {why}. "
        "Nothing was changed; please say it another way."
    )


def read_new_value(
    field: str, words: str, assets: Sequence[Asset], *, now: datetime, zone: str
) -> NewValue | NotTaken:
    """这个函数按要改的栏 field，从用户的话 words 读出新值，读不出就说为什么。

    - quantity、price、total、fee：一个数，由 core.numbers 读。
      带提醒的数不收（"1.500" 可能是一千五）。要大于 0，手续费可以是 0。
      数旁边的单位留着，找到买卖后再核对。
    - time：由 core.timeparse 读，只收一个具体时刻。
      只有日子、没说上下午的 "3点"、钟走过两次的、将来的，都不收。
    - side：买或卖的固定词之一。
    - asset、记价的钱、手续费用的资产：账本里的一个资产，按代码、名字或币表给的别名认。
      后两个先按记账读钱词的办法读（「美元」是 USD，「U」是 USDT）。
      含糊的（「美金」）不改，请用户说 USDT 或 USD。
    - platform、note：原话照收，只要不超过账本的长度。

    什么时候出错：读不出就返回 NotTaken。栏名不认识，抛 ValueError。
    """
    if field in _NUMBER_FIELDS:
        return _number(field, words, assets)
    if field == "time":
        return _time(words, now, zone)
    if field == "side":
        side = SIDE_WORDS.get(tidy(words))
        return SideValue(side) if side is not None else _not_read(words, field, "not buy or sell")
    if field in _ASSET_FIELDS:
        return _asset(field, words, assets)
    if field in _TEXT_FIELDS:
        if text_length(words) > _TEXT_FIELDS[field]:
            return _not_read(words, field, "it is longer than the ledger allows")
        return TextValue(words)
    raise ValueError(f"no such field: {field!r}")


def _number(field: str, words: str, assets: Sequence[Asset]) -> NumberValue | NotTaken:
    names = [name for asset in assets for name in (asset.code, asset.name)]
    table = table_of(assets)
    # 记账读的钱词也交给读数的那段（"2欧元"、"2 bucks"）。
    # 表里别的单位词（"股"）不交，否则会改变数量的读法。
    # 那些词改作成交价里「一个」的量词用（"70一股"）。
    money_units = table.money_units if table is not None else ()
    counters = tuple(table.extra_units) if table is not None else ()
    units = (*names, *money_units)
    reading = read_amount(words, units, counters, price=field == "price").reading
    if isinstance(reading, NotANumber):
        return _not_read(words, field, "it is not a number")
    if isinstance(reading, Unsure):
        return _not_read(words, field, reading.reason.value)
    assert isinstance(reading, Recognised)
    if reading.cautions:
        return _not_read(words, field, reading.cautions[0].value)
    value = reading.value
    if value < 0 or (value == 0 and field != "fee"):
        return _not_read(words, field, "it must be above zero")
    if not fits_digit_limits(value):
        return _not_read(words, field, "it has more digits than the ledger holds")
    return NumberValue(value=value, unit=reading.unit)


def _time(words: str, now: datetime, zone: str) -> TimeValue | NotTaken:
    reading = read_time(words, now, zone)
    if isinstance(reading, TimeRefused):
        return _not_read(words, "time", reading.reason.value)
    if isinstance(reading, TwoCandidates):
        return _not_read(words, "time", "the clocks showed that time twice that day")
    assert isinstance(reading, TimeRecognised)
    if reading.cautions:
        return _not_read(words, "time", reading.cautions[0].value)
    if reading.time.precision is TimePrecision.DAY:
        return NotTaken(
            f"{words!r} gives the day but not the time of day. Nothing was changed; "
            "please say the day and the time together, such as '10月6号11:48'."
        )
    moment = reading.time.value
    assert isinstance(moment, datetime)
    return TimeValue(moment, reading.time.time_zone)


@dataclass(frozen=True)
class _Named:
    """这个类是一个钱词或资产词，按账本的表读出来指什么。

    codes 是它指的代码：一个、没有，或几个资产。
    vague 为真，说明它是含糊的钱词（「美金」），自己指不到任何一个。
    missing 为真，说明它是账本没有的那种钱的词（没有 EUR 时的「欧元」），
    代码放在 codes 里。
    """

    codes: frozenset[str] = frozenset()
    vague: bool = False
    missing: bool = False

    def fits(self, code: str) -> bool:
        """这个方法问这个词能不能指 code，也就是这一栏现在用的东西。

        含糊的词适用 USDT 或美元，和记账时同一笔买卖直接说明钱的规矩一样
        （2026-11-25 定）。举例：手续费原来是 1 USD，改成「2美金」就是 2 USD。
        它从不适用 BTC。
        """
        if self.vague:
            return code in VAGUE_MONEY_CODES
        return self.codes == frozenset({code})


def _named(word: str, assets: Sequence[Asset], *, as_money: bool) -> _Named:
    """这个函数问 word 指什么：有 as_money 时先当钱读，再当账本的资产读。

    钱只按记账读钱词的那张表读（ledger_table）：
    「美元」是 USD，「U」是 USDT，「刀」含糊。
    别的词按资产读：代码、名字，或币表给的别名（narrowing.assets_named）。
    没有 as_money，或账本不用任何钱记价时，只认资产的名字。
    """
    table = table_of(assets) if as_money else None
    if table is not None:
        found = table.money(word)
        if found.reading is MoneyReading.VAGUE:
            return _Named(vague=True)
        if found.code is not None:
            return _Named(frozenset({found.code}))
        missing = table.missing_money(word)
        if missing is not None:
            return _Named(frozenset({missing}), missing=True)
        if found.reading is not MoneyReading.NOT_MONEY:
            # 账本里有两种钱都叫这个词，那它不指其中任何一个。
            return _Named()
    return _Named(assets_named(word, assets))


def _asset(field: str, words: str, assets: Sequence[Asset]) -> AssetValue | NotTaken:
    # 记价的钱和收手续费的资产这两栏，按记账读钱词的办法读。
    named = _named(words, assets, as_money=field != "asset")
    if named.vague:
        return NotTaken(
            f"{words!r} may mean USDT or the US dollar, so nothing was changed. "
            "Please say USDT or USD."
        )
    if len(named.codes) != 1:
        return NotTaken(
            f"The ledger has no asset called {words!r}, so nothing was changed."
            if not named.codes
            else f"{words!r} names more than one asset, so nothing was changed."
        )
    (code,) = named.codes
    if named.missing:
        return NotTaken(
            f"{words!r} is {code}, and the ledger has no {code}, so nothing was changed."
        )
    pricing = next(asset.pricing for asset in assets if asset.code == code)
    if field == "quote_currency" and pricing is not Pricing.CAN_PRICE:
        return NotTaken(f"{code} cannot be the money a trade is priced in, so nothing was changed.")
    return AssetValue(code)


def _holds(field: str, trade: TradeFacts) -> str:
    """这个函数给出 trade 里，field 这一栏的数是用哪个资产计的。"""
    if field == "quantity":
        return trade.asset
    return trade.fee_asset if field == "fee" else trade.quote


def _unit_named(field: str, unit: str, assets: Sequence[Asset]) -> _Named | None:
    """这个函数问写在 field 新数旁边的单位 unit 指什么；什么也不指就返回 None。

    数量的单位前面的量词先去掉（「个BTC」是 BTC）。
    只有量词（「个」）指不到什么，所以适合任何数量。
    """
    rest = unit.strip()
    if field == "quantity":
        for counter in CHINESE_COUNTERS:
            rest = rest.removeprefix(counter).strip()
    return _named(rest, assets, as_money=True) if rest else None


@dataclass(frozen=True)
class TakenAs:
    """写在新数旁边的含糊钱词，和它被当成的那种钱。"""

    unit: str
    code: str


def vague_taken_as(
    field: str, value: NewValue, trade: TradeFacts, assets: Sequence[Asset]
) -> TakenAs | None:
    """这个函数给出新数旁边的含糊钱词被当成的那种钱；没有就返回 None。

    举例：手续费原来是 1 USD，新值是「2美金」→ 答 USD，也就是手续费现在用的钱。
    调用方要在回话里说明这一点。
    """
    if not isinstance(value, NumberValue) or value.unit is None:
        return None
    named = _unit_named(field, value.unit, assets)
    code = _holds(field, trade)
    if named is None or not named.vague or not named.fits(code):
        return None
    return TakenAs(value.unit, code)


# 当单位指的是别的钱或资产时，每一栏该单独去改的那一栏。
_CHANGED_ALONE = {
    "quantity": "asset",
    "price": "quote_currency",
    "total": "quote_currency",
    "fee": "fee_currency",
}


def _other_unit(field: str, unit: str, code: str, named: _Named) -> NotTaken:
    """这个函数写单位不指 field 现在用的东西时，为什么什么都不改。

    举例：手续费用 USD，单位是「欧元」→ 说明 "'欧元' is EUR, but the fee is in USD now"，
    再说程序一次只改一样。
    """
    words = FIELD_WORDS[field]
    if named.vague:
        what = f"'{unit}' may mean USDT or the US dollar, but the {words} is in {code} now."
    elif len(named.codes) == 1:
        what = f"'{unit}' is {next(iter(named.codes))}, but the {words} is in {code} now."
    else:
        what = f"'{unit}' is not {code}, what the {words} is in now."
    return NotTaken(
        f"{what} That would change two things, the number and what it is in, and I change one "
        f"at a time, so nothing was changed. To change the {FIELD_WORDS[_CHANGED_ALONE[field]]}, "
        "say that alone."
    )


def changed_trade(
    field: str, value: NewValue, trade: TradeFacts, assets: Sequence[Asset]
) -> TradeFacts | Fixes | Unchanged | NotTaken:
    """这个函数把 value 放进 trade 的 field 栏，返回下面四种结果之一。

    - 改好的买卖（TradeFacts）。
    - Fixes：新数让数量乘成交价离成交金额太远，让用户选哪个跟着变。
    - Unchanged：这笔买卖本来就是这个值，不用改。
    - NotTaken：不能改，里面是说明。

    数带的单位必须是这一栏现在用的东西：数量用这笔的资产（"个" 这类量词也收）。
    成交价和成交金额用记价的钱，手续费用收手续费的资产。
    别的单位不改：程序一次只改一样。
    含糊的钱词（「美金」「刀」"bucks"）在这一栏现在用 USDT 或美元时，当成那种钱。
    钱词按记账读钱词的同一张表读：「U」是 USDT，「美元」是美元（2026-11-25 定）。
    让用户选时，程序按账本的规则（core.validation）算出另外两个数各会变多少。
    算不出合规矩的不提供；一个都没有就不改。
    举例：手续费原来是 1 USD，新值「2美金」→ 答手续费是 2 的那笔买卖。
    """
    if isinstance(value, NumberValue):
        return _with_number(field, value, trade, assets)
    if isinstance(value, TimeValue):
        # 现在说的具体时刻，取代只知道日子的那笔买卖的日期。
        changed = dataclasses.replace(
            trade, occurred=value.moment, zone=value.zone or trade.zone, date_only=False
        )
    elif isinstance(value, SideValue):
        changed = dataclasses.replace(trade, side=value.side)
    elif isinstance(value, AssetValue):
        changed = _with_asset(field, value.code, trade)
    elif field == "platform":
        changed = dataclasses.replace(trade, platform=value.text)
    else:
        changed = dataclasses.replace(trade, note=value.text)
    return Unchanged() if changed == trade else changed


def _with_asset(field: str, code: str, trade: TradeFacts) -> TradeFacts:
    if field == "asset":
        return dataclasses.replace(trade, asset=code)
    if field == "quote_currency":
        return dataclasses.replace(trade, quote=code)
    return dataclasses.replace(trade, fee_asset=code)


def _with_number(
    field: str, value: NumberValue, trade: TradeFacts, assets: Sequence[Asset]
) -> TradeFacts | Fixes | Unchanged | NotTaken:
    code = _holds(field, trade)
    named = _unit_named(field, value.unit, assets) if value.unit is not None else None
    if value.unit is not None and named is not None and not named.fits(code):
        return _other_unit(field, value.unit, code, named)
    amount = _NUMBER_FIELDS[field]
    if amount is None:
        return (
            Unchanged() if value.value == trade.fee else dataclasses.replace(trade, fee=value.value)
        )
    now = {Amount.QUANTITY: trade.quantity, Amount.PRICE: trade.price, Amount.TOTAL: trade.total}
    if value.value == now[amount]:
        return Unchanged()
    after = {**now, amount: value.value}
    if amounts_agree(after[Amount.QUANTITY], after[Amount.PRICE], after[Amount.TOTAL]):
        return _with_amounts(trade, after)
    fixes = []
    for follows in _FOLLOWERS[amount]:
        kept = ({amount} | set(Amount)) - {follows}
        worked_out = third_amount(follows, {part: after[part] for part in kept})
        if worked_out is not None:
            fixed = {**after, follows: worked_out}
            fixes.append(
                Fix(
                    follows=follows,
                    quantity=fixed[Amount.QUANTITY],
                    price=fixed[Amount.PRICE],
                    total=fixed[Amount.TOTAL],
                )
            )
    if not fixes:
        return NotTaken(
            f"With the new {FIELD_WORDS[field]}, quantity times price no longer matches the "
            "total, and neither of the other two can be worked out to fit the ledger, so "
            "nothing was changed."
        )
    return Fixes(changed=amount, fixes=tuple(fixes))


def _with_amounts(trade: TradeFacts, amounts: dict[Amount, Decimal]) -> TradeFacts:
    return dataclasses.replace(
        trade,
        quantity=amounts[Amount.QUANTITY],
        price=amounts[Amount.PRICE],
        total=amounts[Amount.TOTAL],
    )


def with_fix(trade: TradeFacts, fix: Fix) -> TradeFacts:
    """这个函数把 fix 里的三个数放进 trade。"""
    return dataclasses.replace(trade, quantity=fix.quantity, price=fix.price, total=fix.total)
