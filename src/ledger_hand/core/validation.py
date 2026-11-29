"""这个文件管一件事：检查一份草稿。进去一份草稿，出来一条记录，或者两张毛病清单。

``check_draft`` 收草稿、资产表、当前时刻和几项可调的设置。
完整、没毛病的草稿变成 ``TradeRecord``，别的变成 ``DraftProblems``。
里面有缺的（``Missing``）和违规的（``Violation``）两张清单。
草稿没通过是正常结果，不抛错；所有毛病一次报齐，不只报第一个。
每张清单按枚举里写的顺序排，和找到的先后无关。

``third_amount`` 和 ``amounts_agree`` 把同样的算法给账本里已有买卖的修改用。
``coin_of``、``quote_of``、``fee_coin_of`` 按同样的规矩单独读草稿的一格，给牌用。
所有算术都走 arithmetic.py 的算法环境，从不用 Python 默认的。
三个数对不对得上，也按账本自己的算法再测一遍，免得这里收下的记录在账本被拒。
持仓不检查：程序不知道账本里已有多少，所以卖得比买得多也不拒绝。
每条规矩写在 ``check_draft`` 里对应那一步的上方。
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, Inexact

from ledger_hand.core.arithmetic import (
    ledger_context,
    round_half_up,
    without_ending_zeros,
    working_context,
)
from ledger_hand.core.assets import AssetTable, MoneyReading, UnknownAssets
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.ledger_limits import (
    MAX_DECIMAL_PLACES,
    NOTE_MAX_LENGTH,
    PLATFORM_MAX_LENGTH,
    RAW_TEXT_MAX_LENGTH,
    TOTAL_TOLERANCE,
    fits_digit_limits,
    is_symbol,
    text_length,
    trim,
)
from ledger_hand.core.trade import Amount, OccurredTime, Side, TradeDraft, TradeRecord


class Missing(enum.Enum):
    """用户还得补上的东西，草稿才能变成记录。"""

    SIDE = "whether it was a buy or a sell"
    COIN = "the coin"
    COIN_CONFIRMATION = "confirmation of a coin not seen before"
    TWO_OF_QUANTITY_PRICE_TOTAL = "two of quantity, price and total"
    ONE_MORE_OF_QUANTITY_PRICE_TOTAL = "one more of quantity, price and total"
    FEE = "the fee, even if it was zero"
    FEE_COIN = "the coin the fee was paid in"
    FEE_COIN_CONFIRMATION = "confirmation of a fee coin not seen before"
    OCCURRED = "when the trade happened"
    RAW_TEXT = "the original text"
    QUOTE = "the currency the trade was priced in"


class Violation(enum.Enum):
    """草稿里破坏了规矩、必须改正的东西。"""

    COIN_IS_USDT = "the traded coin is USDT, the pricing currency itself"
    COIN_NOT_A_SYMBOL = "the coin is unknown and cannot be written as a ledger symbol"
    UNSUPPORTED_QUOTE = "the trade is priced in something other than USDT"
    QUANTITY_NOT_POSITIVE = "the quantity is not above zero"
    PRICE_NOT_POSITIVE = "the price is not above zero"
    TOTAL_NOT_POSITIVE = "the total is not above zero"
    QUANTITY_TOO_MANY_DIGITS = "the quantity has more digits than the ledger holds"
    PRICE_TOO_MANY_DIGITS = "the price has more digits than the ledger holds"
    TOTAL_TOO_MANY_DIGITS = "the total has more digits than the ledger holds"
    AMOUNTS_DISAGREE = "quantity times price does not match the total"
    FEE_NEGATIVE = "the fee is below zero"
    FEE_TOO_MANY_DIGITS = "the fee has more digits than the ledger holds"
    FEE_COIN_NOT_A_SYMBOL = "the fee coin is unknown and cannot be written as a ledger symbol"
    FEE_NOT_BELOW_QUANTITY = "a buy fee paid in the bought coin is not below the quantity"
    IN_THE_FUTURE = "the trade is dated in the future"
    OFFSET_HAS_SECONDS = (
        "the time's offset from UTC has seconds in it, which the ledger cannot write"
    )
    PLATFORM_TOO_LONG = "the platform is longer than the ledger allows"
    NOTE_TOO_LONG = "the note is longer than the ledger allows"
    RAW_TEXT_EMPTY = "the original text is empty"
    RAW_TEXT_TOO_LONG = "the original text is longer than the ledger allows"
    COIN_IS_PRICING_MONEY = "the traded asset is a currency trades are priced in"
    QUOTE_CANNOT_PRICE = "the trade is priced in a currency the ledger does not price trades in"
    ASSET_NOT_IN_LEDGER = "the asset is not in the ledger; add it there first"
    FEE_ASSET_NOT_IN_LEDGER = "the fee's asset is not in the ledger; add it there first"


@dataclass(frozen=True)
class DraftProblems:
    """草稿为什么还不是记录：缺的和违规的各一张清单，各按枚举里的顺序排。"""

    missing: tuple[Missing, ...]
    violations: tuple[Violation, ...]


DEFAULT_DERIVED_PLACES = 8
DEFAULT_FUTURE_GRACE = timedelta(minutes=1)


@dataclass(frozen=True, kw_only=True)
class CheckSettings:
    """检查里可以调的几项。

    ``derived_places``：算出的数量或成交价除不尽时，保留几位小数。
    超过账本能存的位数，算出的数就会被账本拒收。
    ``total_tolerance``：数量乘以成交价，和总数最多差多少。可以收紧。
    比账本的松，就会放过账本会拒收的买卖。
    ``future_grace``：买卖时刻最多比当前时刻晚多久，给两边时钟略有差别留余地。

    什么时候出错：``derived_places`` 不在 0 到 18 之间，``total_tolerance`` 不在 0 到 0.01 之间，
    或者 ``future_grace`` 是负的，抛 ValueError。
    """

    derived_places: int = DEFAULT_DERIVED_PLACES
    total_tolerance: Decimal = TOTAL_TOLERANCE
    future_grace: timedelta = DEFAULT_FUTURE_GRACE

    def __post_init__(self) -> None:
        if not 0 <= self.derived_places <= MAX_DECIMAL_PLACES:
            raise ValueError(f"derived_places must be from 0 to {MAX_DECIMAL_PLACES}")
        tolerance = self.total_tolerance
        if not tolerance.is_finite() or not 0 <= tolerance <= TOTAL_TOLERANCE:
            raise ValueError(f"total_tolerance must be from 0 to {TOTAL_TOLERANCE}")
        if self.future_grace < timedelta(0):
            raise ValueError("future_grace cannot be negative")


DEFAULT_SETTINGS = CheckSettings()

_ONE_MINUTE = timedelta(minutes=1)

_Problem = Missing | Violation

_NOT_POSITIVE = {
    Amount.QUANTITY: Violation.QUANTITY_NOT_POSITIVE,
    Amount.PRICE: Violation.PRICE_NOT_POSITIVE,
    Amount.TOTAL: Violation.TOTAL_NOT_POSITIVE,
}
_TOO_MANY_DIGITS = {
    Amount.QUANTITY: Violation.QUANTITY_TOO_MANY_DIGITS,
    Amount.PRICE: Violation.PRICE_TOO_MANY_DIGITS,
    Amount.TOTAL: Violation.TOTAL_TOO_MANY_DIGITS,
}


@dataclass(frozen=True)
class _Amounts:
    quantity: Decimal
    price: Decimal
    total: Decimal
    derived: Amount | None


@dataclass(frozen=True)
class _Fee:
    amount: Decimal
    coin: str | None


def check_draft(
    draft: TradeDraft,
    assets: AssetTable,
    now: datetime,
    settings: CheckSettings = DEFAULT_SETTINGS,
) -> TradeRecord | DraftProblems:
    """这个函数把 ``draft`` 变成记录，或者说出缺什么、哪里违规。

    ``assets`` 说哪些资产能买卖、能用哪种钱定价。``now`` 是当前时刻，必须带偏移，
    检查从不自己读时钟。
    举例：草稿没说手续费 → 返回 ``DraftProblems``，它的 ``missing`` 里有 ``Missing.FEE``。

    什么时候出错：``now`` 没带时区偏移，抛 ValueError。
    """
    if now.utcoffset() is None:
        raise ValueError("the current moment must carry a time zone offset")
    found: list[_Problem] = []
    # 方向、币、时间、手续费和原话都必须有。
    side = draft.side
    if side is None:
        found.append(Missing.SIDE)
    # 币必须是资产表里的资产，或者用户确认过（表允许确认没见过的资产时）。
    # 它必须能写成账本符号，并且不能是表里用来给买卖定价的钱。
    coin = _coin_symbol(draft.coin, assets, found)
    # 买卖用表里一种能定价的钱。没说那个词，或者词指不止一种钱：
    # 表里只有一种就取它，有几种就问。
    # 含糊的钱的词（"美金"、"刀"，可能指 USDT 也可能指美元）永远要问，不管表里有几种钱。
    # 指别的钱、或根本不是钱的词，这笔买卖记不了。
    # 账本里没有的钱（没有欧元时的 "欧元"）也记不了，那由调用方说明。
    quote = _quote(draft.quote, assets, found)
    # 数量、成交价、总数至少要说两个，第三个算出来，并标成算的。
    # 三个都说了：数量乘以成交价和总数相差不超过允许的差，三个都照原样留着。
    # 每个数必须大于 0，说出的数要符合账本的位数上限，从不悄悄舍入。
    # 算出的商除得尽、账本又能整个存下，就整个留着；否则四舍五入到 ``derived_places``。
    # 算出的总数四舍五入到账本能存的最多小数位。
    # 舍入后，算出的数自己也要大于 0、符合位数上限，三个数还要对得上。
    amounts = _amounts(draft, settings, found)
    # 手续费必须说，哪怕是 0，不能为负。大于 0 的手续费要有币：
    # 表里用来定价的钱，或表认识的资产。
    # 指不止一种钱的词，或含糊的钱的词，算没说币。账本里没有的钱的词，这笔买卖记不了。
    # 手续费是 0 时，总是用买卖定价的那种钱记。
    fee = _fee(draft, assets, quote, found)
    # 买入时，用所买的币付的手续费必须小于数量。
    _check_fee_below_quantity(side, coin, amounts, fee, found)
    # 时间不能在将来：时刻最多比当前时刻晚 ``future_grace``，
    # 天不能晚于买卖自己时区的今天。
    # 时刻的偏移必须是整数分钟。有些时区在 1970 年代前的偏移带秒数，
    # 比如布达佩斯 1890 年是 +01:16:20，账本写不出这样的时间。
    # 只知道日期的时间没有偏移，不受影响。
    occurred = _occurred(draft.occurred, now, settings.future_grace, found)
    # 原话不能是空的。原话、备注和平台都有账本的长度上限。
    # 平台记下时去掉首尾空白，全是空白就算没给。
    platform = _platform(draft.platform, found)
    note = _note(draft.note, found)
    raw_text = _raw_text(draft.raw_text, found)
    if (
        found
        or side is None
        or coin is None
        or quote is None
        or amounts is None
        or fee is None
        or fee.coin is None
        or occurred is None
        or raw_text is None
    ):
        return _in_fixed_order(found)
    return TradeRecord(
        side=side,
        coin=coin,
        quantity=amounts.quantity,
        price=amounts.price,
        total=amounts.total,
        quote=quote,
        derived=amounts.derived,
        fee=fee.amount,
        fee_coin=fee.coin,
        occurred=occurred,
        raw_text=raw_text,
        platform=platform,
        note=note,
        # 程序猜了哪些钱，连同猜的依据那笔买卖，原样抄进记录。
        inferred=draft.inferred,
        inferred_from=draft.inferred_from,
        picked=draft.picked,
    )


def _in_fixed_order(found: list[_Problem]) -> DraftProblems:
    return DraftProblems(
        missing=tuple(item for item in Missing if item in found),
        violations=tuple(item for item in Violation if item in found),
    )


# --- 币和定价的钱 --------------------------------------------------------


def coin_of(spoken: str | None, assets: AssetTable) -> str | None:
    """这个函数给出 ``spoken`` 指的资产的符号，按检查的读法；检查会记毛病的就返回 ``None``。"""
    return _coin_symbol(spoken, assets, [])


def quote_of(spoken: str | None, assets: AssetTable) -> str | None:
    """这个函数给出买卖定价用的钱的代码，按检查读 ``spoken`` 的办法。

    没定下来（没说而表里有几种钱、含糊的词、表里没有的钱）就返回 ``None``。
    """
    return _quote(spoken, assets, [])


def fee_coin_of(draft: TradeDraft, assets: AssetTable) -> str | None:
    """这个函数给出大于 0 的手续费用什么付的，是符号或代码。

    按检查读草稿里那个词的办法读。没定下来就返回 ``None``。
    """
    return _fee_coin_symbol(draft, assets, [])


def _coin_symbol(spoken: str | None, assets: AssetTable, found: list[_Problem]) -> str | None:
    if spoken is None or not spoken_key(spoken):
        found.append(Missing.COIN)
        return None
    reading = assets.money(spoken).reading
    if reading in (MoneyReading.ONE, MoneyReading.SEVERAL, MoneyReading.VAGUE):
        found.append(
            Violation.COIN_IS_USDT
            if assets.speaks_of_usdt_only()
            else Violation.COIN_IS_PRICING_MONEY
        )
        return None
    if assets.from_ledger and reading is MoneyReading.CANNOT_PRICE:
        # 账本里不能给买卖定价的钱，被当成资产来买卖：那是换汇，助手留给账本去做。
        found.append(Violation.ASSET_NOT_IN_LEDGER)
        return None
    coin = assets.find(spoken)
    if coin is not None:
        return coin.symbol
    if assets.is_shielded(spoken):
        found.append(Violation.ASSET_NOT_IN_LEDGER)
    elif not is_symbol(spoken_key(spoken)):
        found.append(Violation.COIN_NOT_A_SYMBOL)
    elif assets.unknown is UnknownAssets.CONFIRM_ON_THE_SPOT:
        found.append(Missing.COIN_CONFIRMATION)
    else:
        found.append(Violation.ASSET_NOT_IN_LEDGER)
    return None


def _quote(spoken: str | None, assets: AssetTable, found: list[_Problem]) -> str | None:
    """这个函数给出买卖定价用的钱的代码；有毛病就返回 ``None``，并记下毛病。"""
    said = assets.money(spoken) if spoken is not None and spoken_key(spoken) else None
    if said is not None and said.reading is MoneyReading.VAGUE:
        # 含糊的词从不读成一种钱，哪怕表里只有一种：
        # 程序要从这笔买卖算出来，或者问。
        found.append(Missing.QUOTE)
        return None
    if said is None or said.reading is MoneyReading.SEVERAL:
        # 没说，或分不清是哪种：表里只有一种钱的话，不用回答。
        sole = assets.sole_pricing_code
        if sole is None:
            found.append(Missing.QUOTE)
        return sole
    if said.reading is MoneyReading.ONE:
        return said.code
    found.append(
        Violation.UNSUPPORTED_QUOTE
        if assets.speaks_of_usdt_only()
        else Violation.QUOTE_CANNOT_PRICE
    )
    return None


# --- 数量、成交价、总数 ---------------------------------------------------


def _amounts(draft: TradeDraft, settings: CheckSettings, found: list[_Problem]) -> _Amounts | None:
    stated = {amount: value for amount in Amount if (value := draft.stated(amount)) is not None}
    soundness = [_is_sound(amount, value, found) for amount, value in stated.items()]
    if len(stated) < 2:
        found.append(
            Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL
            if stated
            else Missing.TWO_OF_QUANTITY_PRICE_TOTAL
        )
        return None
    if not all(soundness):
        return None
    derived = None
    if len(stated) == 2:
        (derived,) = set(Amount) - set(stated)
        stated[derived] = _derive(derived, stated, settings.derived_places)
        if not _is_sound(derived, stated[derived], found):
            return None
    amounts = _Amounts(stated[Amount.QUANTITY], stated[Amount.PRICE], stated[Amount.TOTAL], derived)
    if not _agree(amounts, settings.total_tolerance):
        found.append(Violation.AMOUNTS_DISAGREE)
        return None
    return amounts


def _is_sound(amount: Amount, value: Decimal, found: list[_Problem]) -> bool:
    """这个函数回答：一个数是不是大于 0，并且符合账本的位数上限。"""
    positive = value > 0
    fits = fits_digit_limits(value)
    if not positive:
        found.append(_NOT_POSITIVE[amount])
    if not fits:
        found.append(_TOO_MANY_DIGITS[amount])
    return positive and fits


def _derive(blank: Amount, stated: Mapping[Amount, Decimal], places: int) -> Decimal:
    """这个函数从说了的两个数，算出没说的那一个。

    末尾的零去掉。留着的话，会算进账本的位数上限里。
    举例：数量 0.004、成交价 63250 → 成交金额答 253。
    """
    if blank is Amount.TOTAL:
        product = working_context().multiply(stated[Amount.QUANTITY], stated[Amount.PRICE])
        return without_ending_zeros(round_half_up(product, MAX_DECIMAL_PLACES))
    divisor = stated[Amount.PRICE if blank is Amount.QUANTITY else Amount.QUANTITY]
    return without_ending_zeros(_quotient(stated[Amount.TOTAL], divisor, places))


def _quotient(dividend: Decimal, divisor: Decimal, places: int) -> Decimal:
    """这个函数给出 ``dividend / divisor``，整个留着或者四舍五入。

    除得尽、账本又能整个存下的商，原样留着。别的四舍五入到 ``places`` 位。
    举例：10 ÷ 4 → 答 2.5。30 ÷ 0.31，places 是 8 → 答 96.77419355。
    """
    context = working_context()
    quotient = context.divide(dividend, divisor)
    if not context.flags[Inexact] and fits_digit_limits(quotient):
        return quotient
    return round_half_up(quotient, places)


def _agree(amounts: _Amounts, tolerance: Decimal) -> bool:
    """这个函数回答：数量乘以成交价，离总数是不是够近，这里和账本里都要够近。

    举例：数量 0.004、成交价 63250，乘积是 253。总数 253.005，差 0.005 → 答 True。
    总数 253.02，差 0.02，超过 0.01 → 答 False。
    """
    here = _gap(working_context(), amounts) <= tolerance
    in_the_ledger = _gap(ledger_context(), amounts) <= TOTAL_TOLERANCE
    return here and in_the_ledger


def _gap(context: Context, amounts: _Amounts) -> Decimal:
    product = context.multiply(amounts.quantity, amounts.price)
    return context.subtract(product, amounts.total).copy_abs()


# --- 账本里已有买卖的第三个数 -----------------------------------------------


def third_amount(blank: Amount, stated: Mapping[Amount, Decimal]) -> Decimal | None:
    """这个函数用数量、成交价、成交金额里已知的两个，算出缺的那一个。

    举例：花 30 USDT 买 ADA，成交价 0.31 → 数量答 96.77419355。
    举例：买 0.004 个 BTC，成交价 63250 → 成交金额答 253。

    成交金额最多留 18 位小数。数量和成交价除得尽就原样留着。
    除不尽就四舍五入到 8 位小数。

    什么时候出错：算出来不大于 0、位数超过账本的上限，
    或者舍入后三个数差超过 0.01，返回 None。
    stated 里不是正好另外两个数，或者有一个不大于 0，抛 ValueError。
    """
    others = set(Amount) - {blank}
    if set(stated) != others or not all(stated[amount] > 0 for amount in others):
        raise ValueError("stated holds the two other amounts, each above zero")
    value = _derive(blank, stated, DEFAULT_DERIVED_PLACES)
    if not value > 0 or not fits_digit_limits(value):
        return None
    every = {**stated, blank: value}
    amounts = _Amounts(every[Amount.QUANTITY], every[Amount.PRICE], every[Amount.TOTAL], blank)
    return value if _agree(amounts, TOTAL_TOLERANCE) else None


def amounts_agree(quantity: Decimal, price: Decimal, total: Decimal) -> bool:
    """这个函数回答：数量乘以成交价，和总数相差是不是在账本允许的范围内。

    ``check_draft`` 用同一个测试检验草稿的三个数。
    用账本自己允许的差，这里和账本的算法各算一遍。
    举例：数量 0.1、成交价 65000、总数 6000 → 乘积 6500，差 500 → 答 False。
    """
    return _agree(_Amounts(quantity, price, total, None), TOTAL_TOLERANCE)


# --- 手续费 ----------------------------------------------------------------


def _fee(
    draft: TradeDraft, assets: AssetTable, quote: str | None, found: list[_Problem]
) -> _Fee | None:
    fee = draft.fee
    if fee is None:
        found.append(Missing.FEE)
        return None
    negative = fee < 0
    fits = fits_digit_limits(fee)
    if negative:
        found.append(Violation.FEE_NEGATIVE)
    if not fits:
        found.append(Violation.FEE_TOO_MANY_DIGITS)
    if negative or not fits:
        return None
    # 手续费是 0 时，用买卖的钱记。那个钱没定下来时，毛病已经记过了，不会造出记录。
    coin = fee_money(fee, quote, lambda: _fee_coin_symbol(draft, assets, found))
    return None if coin is None else _Fee(fee.copy_abs(), coin)


def fee_money[Money: (str, str | None)](
    fee: Decimal | None, quote: Money, said: Callable[[], Money]
) -> Money:
    """这个函数给出手续费用哪种钱：手续费是 0 就用买卖自己的钱，否则用 ``said()`` 的结果。

    ``quote`` 是买卖的钱。``said`` 读用户给手续费说的钱，手续费是 0 时不调用它，
    所以它会记的毛病也不记。返回的钱的类型跟着 ``quote``，
    这样账本里一笔买卖的修改写出去时，``str`` 仍是 ``str``（``link_ledger._written``）。
    举例：用 USD 的买卖，手续费 0 → 答 USD，不管用户说了什么。
    举例：手续费 1，说的是 BNB → 答 BNB。

    为什么：检查、牌、发给账本的修改，三处由这一个地方定。
    账本里手续费 0 也算买卖的钱（21B 第 1 部分 (a)，2026-11-29 定）。
    """
    if fee is not None and fee.is_zero():
        return quote
    return said()


def _fee_coin_symbol(draft: TradeDraft, assets: AssetTable, found: list[_Problem]) -> str | None:
    spoken = draft.fee_coin
    said = None if spoken is None or not spoken_key(spoken) else assets.money(spoken)
    unclear = (MoneyReading.SEVERAL, MoneyReading.VAGUE)
    if spoken is None or said is None or said.reading in unclear:
        # 没说，或分不清是哪种钱：按手续费的币去问。
        found.append(Missing.FEE_COIN)
        return None
    if said.reading is MoneyReading.ONE:
        return said.code
    if assets.from_ledger and said.reading is MoneyReading.CANNOT_PRICE and said.code is not None:
        # 手续费可以用账本里那种不能给买卖定价的钱来付。
        return said.code
    if assets.missing_money(spoken) is not None:
        # 账本里没有的钱（没有欧元时的 "欧元"）：由调用方照实说明。
        found.append(Violation.FEE_ASSET_NOT_IN_LEDGER)
        return None
    coin = assets.find(spoken)
    if coin is not None:
        return coin.symbol
    key = spoken_key(spoken)
    same_as_coin = draft.coin is not None and spoken_key(draft.coin) == key
    if assets.is_shielded(spoken):
        if not same_as_coin:
            found.append(Violation.FEE_ASSET_NOT_IN_LEDGER)
    elif not is_symbol(key):
        found.append(Violation.FEE_COIN_NOT_A_SYMBOL)
    elif not same_as_coin:
        # 和买卖自己是同一个没见过的币：当作买卖的币，确认一次或拒绝一次。
        # 只有不同的币才单独处理。
        found.append(
            Missing.FEE_COIN_CONFIRMATION
            if assets.unknown is UnknownAssets.CONFIRM_ON_THE_SPOT
            else Violation.FEE_ASSET_NOT_IN_LEDGER
        )
    return None


def _check_fee_below_quantity(
    side: Side | None,
    coin: str | None,
    amounts: _Amounts | None,
    fee: _Fee | None,
    found: list[_Problem],
) -> None:
    if side is not Side.BUY or amounts is None or fee is None:
        return
    if fee.coin == coin and fee.amount >= amounts.quantity:
        found.append(Violation.FEE_NOT_BELOW_QUANTITY)


# --- 时间 ------------------------------------------------------------------


def _occurred(
    occurred: OccurredTime | None, now: datetime, grace: timedelta, found: list[_Problem]
) -> OccurredTime | None:
    if occurred is None:
        found.append(Missing.OCCURRED)
        return None
    in_the_future = occurred.is_in_the_future(now, grace)
    seconds_in_offset = _offset_has_seconds(occurred)
    if in_the_future:
        found.append(Violation.IN_THE_FUTURE)
    if seconds_in_offset:
        found.append(Violation.OFFSET_HAS_SECONDS)
    return None if in_the_future or seconds_in_offset else occurred


def _offset_has_seconds(occurred: OccurredTime) -> bool:
    """这个函数回答：这个时间是不是一个偏移不是整数分钟的时刻。"""
    if not isinstance(occurred.value, datetime):
        return False
    offset = occurred.value.utcoffset()
    return offset is not None and bool(offset % _ONE_MINUTE)


# --- 自由文字 --------------------------------------------------------------


def _platform(text: str | None, found: list[_Problem]) -> str | None:
    trimmed = "" if text is None else trim(text)
    if text_length(trimmed) > PLATFORM_MAX_LENGTH:
        found.append(Violation.PLATFORM_TOO_LONG)
    return trimmed or None


def _note(text: str | None, found: list[_Problem]) -> str | None:
    if text is not None and text_length(text) > NOTE_MAX_LENGTH:
        found.append(Violation.NOTE_TOO_LONG)
    return text


def _raw_text(text: str | None, found: list[_Problem]) -> str | None:
    if text is None:
        found.append(Missing.RAW_TEXT)
        return None
    if not trim(text).strip():
        found.append(Violation.RAW_TEXT_EMPTY)
        return None
    if text_length(text) > RAW_TEXT_MAX_LENGTH:
        found.append(Violation.RAW_TEXT_TOO_LONG)
        return None
    return text
