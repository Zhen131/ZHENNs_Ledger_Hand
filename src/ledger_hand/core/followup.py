"""这个文件管一件事：草稿还不能变成记录时，下一步该追问什么，先后顺序是固定的。

``next_follow_up`` 收一份草稿和检查找到的毛病（``validation.DraftProblems``），
只给回一个 ``FollowUp``，每次只问一件事。一共四种：

- ``AskCell``：问草稿里某一格的值；
- ``ConfirmCoin``：问这个币（或手续费的币）的词是不是币的符号，因为币表不认识它；
- ``AskWhichCell``：毛病出在几格之间，问哪个错了、对的值是多少；
  回答若是那段话没给，那一格就清空；
- ``CannotRecord``：这笔买卖根本记不了，并说为什么。

先问哪个毛病，由表 ``FOLLOW_UP_ORDER`` 定死，不看检查找到它们的先后。
每种毛病在表里恰好有一个位置，有测试查这一点，新增一种毛病必须说清它去哪儿。
记不了的排最前面，因为问别的没有意义。其余按人讲买卖的顺序排。
这个文件不管问完以后答案怎么处理。
"""

from __future__ import annotations

import dataclasses
import enum
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ledger_hand.core.trade import OccurredTime, Side, TradeDraft
from ledger_hand.core.validation import DraftProblems, Missing, Violation


class Cell(enum.Enum):
    """草稿里能拿来问用户的一个格子；枚举的值是用话说出它的名字。"""

    SIDE = "side"
    COIN = "coin"
    QUANTITY = "quantity"
    PRICE = "price"
    TOTAL = "total"
    FEE = "fee"
    FEE_COIN = "fee coin"
    OCCURRED = "time"
    PLATFORM = "platform"
    NOTE = "note"
    QUOTE = "pricing currency"


# 每个格子对应草稿里的哪个字段。
_FIELD_OF = {
    Cell.SIDE: "side",
    Cell.COIN: "coin",
    Cell.QUANTITY: "quantity",
    Cell.PRICE: "price",
    Cell.TOTAL: "total",
    Cell.FEE: "fee",
    Cell.FEE_COIN: "fee_coin",
    Cell.OCCURRED: "occurred",
    Cell.PLATFORM: "platform",
    Cell.NOTE: "note",
    Cell.QUOTE: "quote",
}

# 数量、成交价、成交金额，按它们空着时追问的顺序排。
AMOUNT_CELLS = (Cell.QUANTITY, Cell.PRICE, Cell.TOTAL)


class Destination(enum.Enum):
    """一个毛病去往哪儿；枚举的值是用话说出的去处。"""

    CANNOT_RECORD = "the trade cannot be recorded; say why"
    ASK_SIDE = "ask whether it was a buy or a sell"
    ASK_COIN = "ask which coin was traded"
    CONFIRM_COIN = "ask whether the word for the coin is a coin's symbol"
    ASK_QUOTE = "ask which currency the trade was priced in"
    ASK_QUANTITY = "ask the quantity"
    ASK_PRICE = "ask the price"
    ASK_TOTAL = "ask the total"
    ASK_A_BLANK_AMOUNT = "ask the first blank of quantity, price and total, in that order"
    ASK_WHICH_AMOUNT_IS_WRONG = (
        "show quantity, price and total; ask which one is wrong and its right value"
    )
    ASK_FEE = "ask the fee"
    ASK_FEE_COIN = "ask which coin the fee was paid in"
    CONFIRM_FEE_COIN = "ask whether the word for the fee's coin is a coin's symbol"
    ASK_WHICH_OF_FEE_AND_QUANTITY_IS_WRONG = (
        "show the fee and the quantity; ask which one is wrong and its right value"
    )
    ASK_TIME = "ask when the trade happened"
    ASK_PLATFORM = "ask the platform again, or for nothing"
    ASK_NOTE = "ask the note again, or for nothing"


type Problem = Missing | Violation

FOLLOW_UP_ORDER: tuple[tuple[Problem, Destination], ...] = (
    # 这笔买卖根本记不了。
    (Violation.RAW_TEXT_EMPTY, Destination.CANNOT_RECORD),
    (Violation.RAW_TEXT_TOO_LONG, Destination.CANNOT_RECORD),
    (Missing.RAW_TEXT, Destination.CANNOT_RECORD),
    (Violation.COIN_IS_USDT, Destination.CANNOT_RECORD),
    (Violation.UNSUPPORTED_QUOTE, Destination.CANNOT_RECORD),
    (Violation.COIN_IS_PRICING_MONEY, Destination.CANNOT_RECORD),
    (Violation.QUOTE_CANNOT_PRICE, Destination.CANNOT_RECORD),
    (Violation.ASSET_NOT_IN_LEDGER, Destination.CANNOT_RECORD),
    (Violation.FEE_ASSET_NOT_IN_LEDGER, Destination.CANNOT_RECORD),
    # 方向和币。
    (Missing.SIDE, Destination.ASK_SIDE),
    (Missing.COIN, Destination.ASK_COIN),
    (Violation.COIN_NOT_A_SYMBOL, Destination.ASK_COIN),
    (Missing.COIN_CONFIRMATION, Destination.CONFIRM_COIN),
    # 成交价用的钱。
    (Missing.QUOTE, Destination.ASK_QUOTE),
    # 几个数：先是说了但本身就不对的，再是空着的，
    # 最后看三个数对不对得上。
    (Violation.QUANTITY_NOT_POSITIVE, Destination.ASK_QUANTITY),
    (Violation.QUANTITY_TOO_MANY_DIGITS, Destination.ASK_QUANTITY),
    (Violation.PRICE_NOT_POSITIVE, Destination.ASK_PRICE),
    (Violation.PRICE_TOO_MANY_DIGITS, Destination.ASK_PRICE),
    (Violation.TOTAL_NOT_POSITIVE, Destination.ASK_TOTAL),
    (Violation.TOTAL_TOO_MANY_DIGITS, Destination.ASK_TOTAL),
    (Missing.TWO_OF_QUANTITY_PRICE_TOTAL, Destination.ASK_A_BLANK_AMOUNT),
    (Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL, Destination.ASK_A_BLANK_AMOUNT),
    (Violation.AMOUNTS_DISAGREE, Destination.ASK_WHICH_AMOUNT_IS_WRONG),
    # 手续费。
    (Missing.FEE, Destination.ASK_FEE),
    (Violation.FEE_NEGATIVE, Destination.ASK_FEE),
    (Violation.FEE_TOO_MANY_DIGITS, Destination.ASK_FEE),
    (Missing.FEE_COIN, Destination.ASK_FEE_COIN),
    (Violation.FEE_COIN_NOT_A_SYMBOL, Destination.ASK_FEE_COIN),
    (Missing.FEE_COIN_CONFIRMATION, Destination.CONFIRM_FEE_COIN),
    (Violation.FEE_NOT_BELOW_QUANTITY, Destination.ASK_WHICH_OF_FEE_AND_QUANTITY_IS_WRONG),
    # 时间。偏移里带秒数的时间，要请用户再说一遍。
    (Missing.OCCURRED, Destination.ASK_TIME),
    (Violation.IN_THE_FUTURE, Destination.ASK_TIME),
    (Violation.OFFSET_HAS_SECONDS, Destination.ASK_TIME),
    # 账本限制长度的自由文字。
    (Violation.PLATFORM_TOO_LONG, Destination.ASK_PLATFORM),
    (Violation.NOTE_TOO_LONG, Destination.ASK_NOTE),
)

_ONE_CELL = {
    Destination.ASK_SIDE: Cell.SIDE,
    Destination.ASK_COIN: Cell.COIN,
    Destination.ASK_QUANTITY: Cell.QUANTITY,
    Destination.ASK_PRICE: Cell.PRICE,
    Destination.ASK_TOTAL: Cell.TOTAL,
    Destination.ASK_FEE: Cell.FEE,
    Destination.ASK_FEE_COIN: Cell.FEE_COIN,
    Destination.ASK_TIME: Cell.OCCURRED,
    Destination.ASK_PLATFORM: Cell.PLATFORM,
    Destination.ASK_NOTE: Cell.NOTE,
    Destination.ASK_QUOTE: Cell.QUOTE,
}
_CONFIRMED_CELL = {
    Destination.CONFIRM_COIN: Cell.COIN,
    Destination.CONFIRM_FEE_COIN: Cell.FEE_COIN,
}
_SEVERAL_CELLS = {
    Destination.ASK_WHICH_AMOUNT_IS_WRONG: AMOUNT_CELLS,
    Destination.ASK_WHICH_OF_FEE_AND_QUANTITY_IS_WRONG: (Cell.FEE, Cell.QUANTITY),
}


@dataclass(frozen=True)
class AskCell:
    """问某一格的值。"""

    cell: Cell
    because: Problem


@dataclass(frozen=True)
class ConfirmCoin:
    """问 ``cell`` 里的词（币，或手续费的币）是不是一个币的符号。"""

    cell: Cell
    because: Missing


@dataclass(frozen=True)
class AskWhichCell:
    """列出 ``cells`` 和它们的值，问哪个错了、对的值是多少。"""

    cells: tuple[Cell, ...]
    because: Violation


@dataclass(frozen=True)
class AskSaidPrice:
    """问资产自己的钱 ``money`` 里一个单位的成交价，用在用 ``paid`` 付的买卖里。

    ``asset`` 是资产的代码，``unit`` 是它一个单位的叫法（"share"，或币的代码）。
    举例：KO 用 EUR 付 → 问 "How much was one share in USD?"。

    这一种由记录的流程自己问，不在 ``FOLLOW_UP_ORDER`` 里。
    用另一种钱付、又没说成交价的买卖会问它（"花了128欧元买了2股KO"，KO 用美元定价）。
    账本要的汇率由它算出（``cost_rate``），所以没有它就不发出去（2026-11-25 定，88 第 30 条）。
    """

    money: str
    paid: str
    asset: str
    unit: str


@dataclass(frozen=True)
class CannotRecord:
    """这笔买卖记不了；``because`` 说为什么。"""

    because: Problem


FollowUp = AskCell | ConfirmCoin | AskWhichCell | CannotRecord


def next_follow_up(draft: TradeDraft, problems: DraftProblems) -> FollowUp:
    """这个函数给出关于 ``draft`` 下一件要问的事，依据是检查找到的毛病。

    什么时候出错：``problems`` 里什么都没有，抛 ValueError。
    这样的草稿已经是记录，没有东西可问。
    """
    found = set(problems.missing) | set(problems.violations)
    for problem, destination in FOLLOW_UP_ORDER:
        if problem in found:
            return _follow_up(destination, problem, draft)
    raise ValueError("there is nothing to ask about a draft without problems")


def follow_up_for(problem: Problem, draft: TradeDraft) -> FollowUp:
    """这个函数单独给出 ``draft`` 的某个毛病 ``problem`` 去往哪儿，按 ``FOLLOW_UP_ORDER`` 查。

    它给只处理一部分毛病的调用方用。比如账本收下带空格子的买卖之后，
    助手只追问是哪个资产、买还是卖。
    """
    destination = next(where for one, where in FOLLOW_UP_ORDER if one is problem)
    return _follow_up(destination, problem, draft)


def _follow_up(destination: Destination, problem: Problem, draft: TradeDraft) -> FollowUp:
    if destination is Destination.CANNOT_RECORD:
        return CannotRecord(problem)
    if destination is Destination.ASK_A_BLANK_AMOUNT:
        blank = next(cell for cell in AMOUNT_CELLS if value_of(draft, cell) is None)
        return AskCell(blank, problem)
    if destination in _ONE_CELL:
        return AskCell(_ONE_CELL[destination], problem)
    if destination in _CONFIRMED_CELL and isinstance(problem, Missing):
        return ConfirmCoin(_CONFIRMED_CELL[destination], problem)
    if destination in _SEVERAL_CELLS and isinstance(problem, Violation):
        return AskWhichCell(_SEVERAL_CELLS[destination], problem)
    raise AssertionError(f"{destination} does not fit {problem}")


def value_of(draft: TradeDraft, cell: Cell) -> Side | str | Decimal | OccurredTime | None:
    """这个函数给出草稿的 ``cell`` 里放的值；空着就是 ``None``，好把它放进追问里给用户看。"""
    value: Side | str | Decimal | OccurredTime | None = getattr(draft, _FIELD_OF[cell])
    return value


def with_value(
    draft: TradeDraft, cell: Cell, value: Side | str | Decimal | OccurredTime | None
) -> TradeDraft:
    """这个函数给出把 ``cell`` 换成 ``value`` 的草稿；``value`` 是 ``None`` 就清空那一格。

    什么时候出错：值的类型和这一格要的不一样，是调用方用错了，抛 TypeError。
    """
    expected = _TYPE_OF[cell]
    if value is not None and not isinstance(value, expected):
        raise TypeError(f"the {cell.value} holds {expected.__name__}, not {type(value).__name__}")
    changes: dict[str, Any] = {_FIELD_OF[cell]: value}
    if cell is Cell.COIN:
        # 资产重新说了一遍，就是用户自己的话，不再是模型对上的。
        changes["picked"] = None
    return dataclasses.replace(draft, **changes)


_TYPE_OF: dict[Cell, type] = {
    Cell.SIDE: Side,
    Cell.COIN: str,
    Cell.QUANTITY: Decimal,
    Cell.PRICE: Decimal,
    Cell.TOTAL: Decimal,
    Cell.FEE: Decimal,
    Cell.FEE_COIN: str,
    Cell.OCCURRED: OccurredTime,
    Cell.PLATFORM: str,
    Cell.NOTE: str,
    Cell.QUOTE: str,
}
