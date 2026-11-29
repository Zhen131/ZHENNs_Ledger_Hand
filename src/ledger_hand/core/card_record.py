"""这个文件管一件事：牌上放什么。牌是一笔发给账本的买卖，没说的、说错的格子留空并加标记。

账本现在收带空格子的买卖，助手不再一格一格地追问
（产品负责人 2026-11-24 定，81A 第二节第 1 条）。
手上有的格子全发出去。没说的格子留空，让用户去账本页面填。
说了但本身就不对的格子也留空，并标成可疑，标记里写他说了什么、哪里不对。
只有资产和买卖方向仍要追问，因为账本不收这两项为空（问什么由 ``flows/recording.py`` 定）。

``card_record`` 收一份检查出过毛病的草稿，给出 ``CardRecord``。
它像 ``TradeRecord``，但账本允许空的七个格子可以是 ``None``，另带检查找到的疑点（``doubts``）。
它从不拿 0、空文字或猜的值去填空格子。

每条疑点的原因，开头都是 ``Doubt`` 里写的某一句。
所以只看这里，就能找到所有标成可疑的东西。
这个文件不管问什么，也不管标记怎么发出去，那是别处的事。
"""

from __future__ import annotations

import enum
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from ledger_hand.core.arithmetic import working_context, written
from ledger_hand.core.assets import AssetTable
from ledger_hand.core.ledger_limits import (
    NOTE_MAX_LENGTH,
    PLATFORM_MAX_LENGTH,
    fits_digit_limits,
    text_length,
    trim,
)
from ledger_hand.core.marks import Field, FieldMark, MarkKind, TradeMarks, cut_reason, marks_from
from ledger_hand.core.price_check import PriceCheck
from ledger_hand.core.trade import (
    Amount,
    Inferred,
    InferredFrom,
    OccurredTime,
    PickedFrom,
    SaidPrice,
    Side,
    TimePrecision,
    TradeDraft,
)
from ledger_hand.core.validation import (
    DEFAULT_FUTURE_GRACE,
    DraftProblems,
    Missing,
    Violation,
    amounts_agree,
    coin_of,
    fee_coin_of,
    fee_money,
    quote_of,
    third_amount,
)

# "25U" 被当成总数时，推的标记用的原因。
TAKEN_AS_TOTAL = '"{said}" was taken as the total spent; quantity and price were not said'

# 平台或备注太长时，原因里显示它开头的多少个字符。
_START_SHOWN = 20

_ONE_MINUTE = timedelta(minutes=1)


class Doubt(enum.Enum):
    """一张牌上的格子为什么可疑；枚举的值是原因，里面有待填的空。

    每条说用户说了什么、为什么不对；程序从不说哪个值才对。
    """

    NOT_ABOVE_ZERO = "you said the {cell} was {value}, which is not above zero"
    TOO_MANY_DIGITS = "you said the {cell} was {value}, which has more digits than the ledger holds"
    WORKED_OUT_UNFIT = (
        "the {cell} worked out from the other two came to {value}, which the ledger cannot hold"
    )
    DISAGREE = (
        "you said the total was {total}, but quantity × price is {product}; "
        "the program does not guess which is wrong"
    )
    FEE_BELOW_ZERO = "you said the fee was {value}, which is below zero"
    FEE_NOT_BELOW = (
        "you said the fee was {fee} and the quantity {quantity}, but a fee taken in the asset "
        "bought must be below the quantity; the program does not guess which is wrong"
    )
    FEE_WORD_NOT_A_CODE = 'you said the fee was paid in "{word}", which cannot be an asset code'
    FEE_WORD_UNKNOWN = 'you said the fee was paid in "{word}", which the ledger does not know'
    AFTER_TODAY = "you said {day}, which is after today"
    OFFSET_SECONDS = (
        "the time's offset from UTC has seconds in it, which the ledger cannot write; "
        "only the day {day} is sent"
    )
    TOO_LONG = 'the {cell} is longer than the ledger allows, so it is not sent; it began "{start}"'
    MONEY_TWO_USED = (
        '"{word}" may mean USDT or the US dollar, and the {asset} trades in the ledger on '
        "the latest day it was traded used both"
    )
    MONEY_OTHER_USED = (
        '"{word}" may mean USDT or the US dollar, but the last {asset} trade in the ledger '
        "({trade}, {day}) used {money}"
    )
    FEE_MONEY_OPEN = (
        'you said "{word}" for the fee, which may mean USDT or the US dollar, and this '
        "trade's money is not settled as either, so the fee's money is left for you to choose"
    )

    @property
    def start(self) -> str:
        """这个方法给出原因里固定不变的开头，即第一个待填的空之前的部分。"""
        return self.value.split("{", 1)[0]

    @classmethod
    def of(cls, reason: str) -> Doubt | None:
        """这个方法给出 ``reason`` 是由哪条疑点做出来的；不是疑点的原因就返回 ``None``。

        被截短的原因，凭剩下的部分也能对上。
        举例："you said the price was 0, which is not above zero" → 答 ``NOT_ABOVE_ZERO``。
        """
        text = reason.removesuffix("…")
        for doubt in cls:
            if _pattern(doubt).match(text) or _pattern(doubt, cut=True).match(text):
                return doubt
        return None


def _pattern(doubt: Doubt, *, cut: bool = False) -> re.Pattern[str]:
    """这个函数把 ``doubt`` 的原因做成匹配用的模式：每个待填的空能对上任何文字。"""
    parts = re.split(r"\{[a-z]+\}", doubt.value)
    body = "(.+?)".join(re.escape(part) for part in parts)
    return re.compile(f"^{body}" if cut else f"^{body}$", re.DOTALL)


def _doubt(field: Field, doubt: Doubt, **filled: object) -> FieldMark:
    return FieldMark(field, MarkKind.SUSPICIOUS, cut_reason(doubt.value.format(**filled)))


def money_doubt_two(word: str, asset: str) -> str:
    """这个函数给出为什么含糊的钱的词可疑：资产最近那一天用了两种钱。"""
    return cut_reason(Doubt.MONEY_TWO_USED.value.format(word=word, asset=asset))


def money_doubt_other(word: str, source: InferredFrom) -> str:
    """这个函数给出为什么含糊的钱的词可疑：资产最近一笔买卖用的是另一种钱。

    举例："刀"，ETH 最近一笔是用 CNY 买卖的。
    """
    return cut_reason(
        Doubt.MONEY_OTHER_USED.value.format(
            word=word,
            asset=source.asset,
            trade=source.trade_id,
            day=source.occurred.date().isoformat(),
            money=source.money,
        )
    )


def money_doubt_fee(word: str) -> str:
    """这个函数给出为什么含糊的手续费钱的词可疑：买卖用的钱还没定。

    举例："1美金" 当手续费，买卖是 "一股410"（成交价没说用哪种钱），或者用 EUR 付的。
    这时手续费的钱留空。
    """
    return cut_reason(Doubt.FEE_MONEY_OPEN.value.format(word=word))


_AMOUNT_FIELD = {
    Amount.QUANTITY: Field.QUANTITY,
    Amount.PRICE: Field.PRICE,
    Amount.TOTAL: Field.TOTAL_VALUE,
}


@dataclass(frozen=True, kw_only=True)
class CardRecord:
    """一笔要当牌发出去的买卖：每个格子保留，留空的是 ``None``；再加上它的疑点。

    ``coin`` 是账本符号，``quote`` 和 ``fee_coin`` 是代码，和记录里一样。
    ``occurred`` 在日期留空时是 ``None``，只发日期时存的就是日期。
    ``derived`` 是程序算出来的那个数。``doubts`` 是检查找到的可疑标记，每个格子最多一个。
    ``taken_as_total`` 是总数读自的那句用户的话（"25U"），用钱说的数量被当成总数时才有。
    ``inferred``、``inferred_from``、``picked`` 照草稿，和记录一样。
    ``said_price`` 和 ``picked_from`` 的意思同 ``TradeRecord``。
    """

    side: Side
    coin: str
    quantity: Decimal | None
    price: Decimal | None
    total: Decimal | None
    quote: str | None
    derived: Amount | None
    fee: Decimal | None
    fee_coin: str | None
    occurred: OccurredTime | None
    raw_text: str
    platform: str | None = None
    note: str | None = None
    inferred: frozenset[Inferred] = frozenset()
    inferred_from: InferredFrom | None = None
    picked: str | None = None
    picked_from: PickedFrom | None = None
    doubts: tuple[FieldMark, ...] = ()
    taken_as_total: str | None = None
    said_price: SaidPrice | None = None

    @property
    def empty(self) -> frozenset[Field]:
        """这个方法给出账本允许空的七个格子里，实际留空的那些。"""
        cells = {
            Field.OCCURRED_DATE: self.occurred,
            Field.QUANTITY: self.quantity,
            Field.PRICE: self.price,
            Field.TOTAL_VALUE: self.total,
            Field.QUOTE_ASSET_ID: self.quote,
            Field.FEE: self.fee,
            Field.FEE_ASSET_ID: self.fee_coin,
        }
        return frozenset(field for field, value in cells.items() if value is None)


def card_record(
    draft: TradeDraft,
    problems: DraftProblems,
    assets: AssetTable,
    now: datetime,
    *,
    money_doubts: Mapping[Field, str] | None = None,
    taken_as_total: str | None = None,
    after_today: str | None = None,
) -> CardRecord:
    """这个函数给出 ``draft`` 的牌：每个格子要么保留，要么留空，要么留空并记疑点。

    ``problems`` 是检查在草稿里找到的毛病，``assets`` 是资产表，``now`` 是当前时刻，带偏移。
    ``money_doubts`` 按格子给出：成交价用的钱、或手续费的钱，那个含糊的词为什么可疑。
    ``after_today`` 是被读时间的步骤因为晚于今天而拒绝的那个日子（"2026-11-25"），
    好让空着的日期说出原因。

    什么时候出错：``now`` 没带偏移，或者买卖方向、资产没定，抛 ValueError。
    这两项是要追问的，从不留空。
    """
    if now.utcoffset() is None:
        raise ValueError("the current moment must carry a time zone offset")
    side = draft.side
    coin = coin_of(draft.coin, assets)
    if side is None or coin is None:
        raise ValueError("a card is made only once the side and the asset are settled")
    if draft.raw_text is None:
        raise ValueError("a card keeps what the user said")
    doubts: dict[Field, FieldMark] = {}
    amounts = _amounts(draft, doubts)
    quote = quote_of(draft.quote, assets)
    said_money = dict(money_doubts or {})
    if quote is None and Field.QUOTE_ASSET_ID in said_money:
        _add(
            doubts,
            FieldMark(Field.QUOTE_ASSET_ID, MarkKind.SUSPICIOUS, said_money[Field.QUOTE_ASSET_ID]),
        )
    quantity, price, total, derived = amounts
    fee, fee_coin = _fee(draft, problems, assets, quote, said_money, doubts)
    # 买入时用所买的资产付手续费，手续费又不小于数量。
    # 这时数量保留，手续费留空，两项都记疑点。
    if (
        side is Side.BUY
        and fee is not None
        and fee_coin == coin
        and quantity is not None
        and fee >= quantity
    ):
        figures = {"fee": _plain(fee) + f" {coin}", "quantity": _plain(quantity) + f" {coin}"}
        _add(doubts, _doubt(Field.QUANTITY, Doubt.FEE_NOT_BELOW, **figures))
        _add(doubts, _doubt(Field.FEE, Doubt.FEE_NOT_BELOW, **figures))
        fee = None
    occurred = _occurred(draft.occurred, now, doubts)
    if occurred is None and draft.occurred is None and after_today is not None:
        _add(doubts, _doubt(Field.OCCURRED_DATE, Doubt.AFTER_TODAY, day=after_today))
    platform = _free_text(draft.platform, "platform", PLATFORM_MAX_LENGTH, Field.PLATFORM, doubts)
    note = _free_text(draft.note, "note", NOTE_MAX_LENGTH, Field.NOTE, doubts, trimmed=False)
    return CardRecord(
        side=side,
        coin=coin,
        quantity=quantity,
        price=price,
        total=total,
        quote=quote,
        derived=derived,
        fee=fee,
        fee_coin=fee_coin,
        occurred=occurred,
        raw_text=draft.raw_text,
        platform=platform,
        note=note,
        inferred=draft.inferred,
        inferred_from=draft.inferred_from,
        picked=draft.picked,
        doubts=tuple(doubts[field] for field in Field if field in doubts),
        taken_as_total=taken_as_total,
    )


def _add(doubts: dict[Field, FieldMark], mark: FieldMark) -> None:
    """这个函数记下 ``mark``；同一个格子的第二条疑点接在第一条后面，先说的排前面。"""
    held = doubts.get(mark.field)
    if held is None or held.reason is None or mark.reason is None:
        doubts[mark.field] = mark
        return
    joined = cut_reason(f"{held.reason}; {mark.reason}")
    doubts[mark.field] = FieldMark(mark.field, MarkKind.SUSPICIOUS, joined)


def _plain(value: Decimal) -> str:
    return format(value, "f")


def _amounts(
    draft: TradeDraft, doubts: dict[Field, FieldMark]
) -> tuple[Decimal | None, Decimal | None, Decimal | None, Amount | None]:
    """这个函数给出发出去的数量、成交价、成交金额，以及程序算出的那一个；疑点记进 ``doubts``。

    说了、没问题的，就保留。说了但不大于 0、或位数超过账本能存的，留空并记疑点。
    说了两个、都没问题，第三个像记录那样算出来。
    说了三个、对不上，三个都照原样发，并且三个都记疑点，带上三个数。
    程序不猜哪个错，也不改任何一个。
    （产品负责人 2026-11-26 定：三个照原样发，一个都不留空。
    账本 dev 分支的 3f4223e 提交（2026-11-27）起收这样的牌，用户在账本页面改好数字之前存不了。）
    """
    stated = {amount: value for amount in Amount if (value := draft.stated(amount)) is not None}
    sound: dict[Amount, Decimal] = {}
    for amount, value in stated.items():
        field = _AMOUNT_FIELD[amount]
        if value <= 0:
            _add(
                doubts, _doubt(field, Doubt.NOT_ABOVE_ZERO, cell=amount.value, value=_plain(value))
            )
        elif not fits_digit_limits(value):
            _add(
                doubts, _doubt(field, Doubt.TOO_MANY_DIGITS, cell=amount.value, value=_plain(value))
            )
        else:
            sound[amount] = value
    derived: Amount | None = None
    if len(stated) == 2 and len(sound) == 2:
        (blank,) = set(Amount) - set(sound)
        worked = third_amount(blank, sound)
        if worked is None:
            product = _product(blank, sound)
            _add(
                doubts,
                _doubt(
                    _AMOUNT_FIELD[blank], Doubt.WORKED_OUT_UNFIT, cell=blank.value, value=product
                ),
            )
        else:
            sound[blank] = worked
            derived = blank
    if len(stated) == 3 and len(sound) == 3:
        quantity, price, total = sound[Amount.QUANTITY], sound[Amount.PRICE], sound[Amount.TOTAL]
        if not amounts_agree(quantity, price, total):
            figures = disagree_figures(quantity, price, total, draft.quote)
            for field in (Field.QUANTITY, Field.PRICE, Field.TOTAL_VALUE):
                _add(
                    doubts,
                    _doubt(field, Doubt.DISAGREE, total=figures.total, product=figures.product),
                )
    return (
        sound.get(Amount.QUANTITY),
        sound.get(Amount.PRICE),
        sound.get(Amount.TOTAL),
        derived,
    )


@dataclass(frozen=True)
class DisagreeFigures:
    """三个对不上的数的四个数字，每个都写成能读的样子。

    举例：数量 0.1、成交价 65000、总数 6000 → "0.1"、"65000 USDT"、"6000 USDT"、"6500 USDT"。
    """

    quantity: str
    price: str
    total: str
    product: str


def disagree_figures(
    quantity: Decimal, price: Decimal, total: Decimal, money: str | None
) -> DisagreeFigures:
    """这个函数给出说的数（照原样）和算出的数量乘以成交价，带上 ``money``。

    有钱的话，``money`` 写在成交价、总数和乘积后面。
    格子原因里用草稿里那个词，回复那一行里用牌上的代码。
    用户的数保留末尾的零，程序算的乘积去掉末尾的零。
    举例：0.10、65000、6000.00，钱 "USDT" → "0.10"、"65000 USDT"、"6000.00 USDT"、"6500 USDT"。

    为什么：产品负责人 2026-11-27 走查时看到 "quantity × price is 6500.0 USDT"。
    账本在自己的样例里，同一张牌写的是 "6500 USDT"（2026-11-27）。
    """
    unit = f" {money}" if money else ""
    product = working_context().multiply(quantity, price)
    return DisagreeFigures(
        quantity=_plain(quantity),
        price=_plain(price) + unit,
        total=_plain(total) + unit,
        product=written(product) + unit,
    )


def _product(blank: Amount, sound: Mapping[Amount, Decimal]) -> str:
    """这个函数给出没有舍入的第三个数，用在「它为什么没被保留」的原因里。

    它是程序自己算的数，所以末尾的零去掉。举例：0.10 × 3 → "0.3"。
    """
    context = working_context()
    if blank is Amount.TOTAL:
        return written(context.multiply(sound[Amount.QUANTITY], sound[Amount.PRICE]))
    other = Amount.PRICE if blank is Amount.QUANTITY else Amount.QUANTITY
    return written(context.divide(sound[Amount.TOTAL], sound[other]))


def _fee(
    draft: TradeDraft,
    problems: DraftProblems,
    assets: AssetTable,
    quote: str | None,
    said_money: Mapping[Field, str],
    doubts: dict[Field, FieldMark],
) -> tuple[Decimal | None, str | None]:
    """这个函数给出发出去的手续费和它用的钱，疑点记进 ``doubts``。

    没说就留空。小于 0 或位数太多，留空并记疑点。
    手续费是 0 时，用买卖的钱算。买卖的钱还是空的，它就和那个钱一起留空，不记疑点。
    含糊的手续费钱的词，在买卖的钱没定成 USDT 或美元时，由调用方记疑点（``money_doubts``）。
    """
    fee = draft.fee
    if fee is None:
        return None, None
    if fee < 0:
        _add(doubts, _doubt(Field.FEE, Doubt.FEE_BELOW_ZERO, value=_plain(fee)))
        return None, None
    if not fits_digit_limits(fee):
        _add(doubts, _doubt(Field.FEE, Doubt.TOO_MANY_DIGITS, cell="fee", value=_plain(fee)))
        return None, None
    coin = fee_money(fee, quote, lambda: fee_coin_of(draft, assets))
    if coin is not None or fee.is_zero():
        # 手续费是 0、买卖的钱又是空的：它和那个钱一起留空，不记疑点。
        return fee.copy_abs(), coin
    word = draft.fee_coin or ""
    if Violation.FEE_COIN_NOT_A_SYMBOL in problems.violations:
        _add(doubts, _doubt(Field.FEE_ASSET_ID, Doubt.FEE_WORD_NOT_A_CODE, word=word))
    elif Missing.FEE_COIN_CONFIRMATION in problems.missing:
        _add(doubts, _doubt(Field.FEE_ASSET_ID, Doubt.FEE_WORD_UNKNOWN, word=word))
    elif Field.FEE_ASSET_ID in said_money:
        reason = said_money[Field.FEE_ASSET_ID]
        _add(doubts, FieldMark(Field.FEE_ASSET_ID, MarkKind.SUSPICIOUS, reason))
    return fee, None


def _occurred(
    occurred: OccurredTime | None, now: datetime, doubts: dict[Field, FieldMark]
) -> OccurredTime | None:
    """这个函数给出发出去的时间：没有、照说的样子、或只发日期；疑点记进 ``doubts``。

    没说就留空。晚于今天，留空并记疑点。
    时刻的偏移里带秒数时，账本写不出，只发那一天，并记疑点。
    """
    if occurred is None:
        return None
    if occurred.is_in_the_future(now, DEFAULT_FUTURE_GRACE):
        said = occurred.calendar_date.isoformat()
        _add(doubts, _doubt(Field.OCCURRED_DATE, Doubt.AFTER_TODAY, day=said))
        return None
    value = occurred.value
    if isinstance(value, datetime):
        offset = value.utcoffset()
        if offset is not None and offset % _ONE_MINUTE:
            day = occurred.calendar_date
            _add(doubts, _doubt(Field.OCCURRED_DATE, Doubt.OFFSET_SECONDS, day=day.isoformat()))
            return OccurredTime(day, TimePrecision.DAY, occurred.time_zone)
    return occurred


def _free_text(
    text: str | None,
    cell: str,
    most: int,
    field: Field,
    doubts: dict[Field, FieldMark],
    *,
    trimmed: bool = True,
) -> str | None:
    """这个函数给出发出去的平台或备注：没给，或太长（太长要记疑点），就是 ``None``。

    太长就不发，疑点里带上它开头的 20 个字符。
    """
    if text is None:
        return None
    kept = trim(text) if trimmed else text
    if text_length(kept) > most:
        start = kept.strip()[:_START_SHOWN]
        _add(doubts, _doubt(field, Doubt.TOO_LONG, cell=cell, start=start))
        return None
    return kept or None


def card_marks(
    card: CardRecord, check: PriceCheck | None, *, asset_name: str | None = None
) -> TradeMarks:
    """这个函数给出牌 ``card`` 的所有标记：记录有的、它的疑点、以及从 "25U" 读出的总数。

    举例：0.094326 个 SOL，成交价 212.03 USDT，一共说了 200 USDT
    → 数量、成交价、总数都是可疑，三个都照用户说的发。
    """
    assumed: tuple[FieldMark, ...] = ()
    if card.taken_as_total is not None and card.total is not None:
        reason = cut_reason(TAKEN_AS_TOTAL.format(said=card.taken_as_total))
        assumed = (FieldMark(Field.TOTAL_VALUE, MarkKind.INFERRED, reason),)
    return marks_from(
        coin=card.coin,
        derived=card.derived,
        inferred=card.inferred,
        inferred_from=card.inferred_from,
        picked=card.picked,
        picked_from=card.picked_from,
        check=check,
        asset_name=asset_name,
        doubts=card.doubts,
        assumed=assumed,
        empty=card.empty,
    )
