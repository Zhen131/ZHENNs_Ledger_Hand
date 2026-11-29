"""这个文件管一件事：回答账本的现金余额，并照实说明助手不记的那几种钱的动向。

问模型之前，先按这个顺序读用户的话（``conversation``，2026-11-26 定）：

1. 助手不记的钱动了（``money_asks.statement``）：入金、出金、不同钱互换、分红，是说不是问。
   单独说，程序说 ``manual_words``，什么都不送。旁边还有买卖，买卖照常记，
   回复末尾加 ``manual_tail``，不会悄悄只做一半。
2. 问现金（``cash_question.caught``），和以前一样。
3. 上一条没抓到，才看是不是问某种钱还剩多少（``money_asks.left_asked``），比如「我还有多少欧元」。

``look_up`` 向账本问一次现金余额，结果是 ``CashSeen``。
结果有三种：余额，账本没有这个工具（``NO_CASH_TOOL``），或问不了。
``cash_words`` 决定这时告诉用户什么，细则在它自己的说明里。
这里每句话都是程序自己的，没有数字经过模型。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ledger_hand.core.cash_words import CashAsk
from ledger_hand.core.ledger_records import NO_CASH_TOOL, Asset, AssetKind, CashBalances
from ledger_hand.core.money_asks import Manual
from ledger_hand.flows.cash_question import CASH_WORDS
from ledger_hand.ports import LedgerError, LedgerPort

BALANCES_WORDS = (
    "These are the cash balances in the ledger, counted up to {day}. Each money is "
    "counted on its own: they are not added together and not converted."
)
NO_CASH_ROWS = "The ledger holds no cash money at all."
BELOW_ZERO_WORDS = (
    "A balance below zero means the ledger records more of that money going out than "
    "coming in, most likely a deposit that was never recorded; it is not a debt."
)
NO_DETAIL_WORDS = (
    "The ledger hands the assistant only each money's balance, not the deposits or "
    "withdrawals one by one, so I cannot tell you this. Ask how much of a money you "
    'still have, such as "how much USDT do I have", to see the cash balances.'
)
WITHHELD_WORDS = (
    "I do not say a cash figure that was not read from the ledger. Ask how much of a "
    'money you still have, such as "how much USDT do I have", to see the ledger\'s '
    "cash balances."
)
TRADE_AS_CASH_WORDS = (
    "This was taken as a question about cash. If you meant to record a trade, please say "
    "the trade again on its own."
)
NOT_RECORDED_EITHER = (
    "The trade you spoke of was not recorded either: please say it again on its own."
)


@dataclass(frozen=True)
class CashSeen:
    """这个类是账本这一次说的现金情况，只问了一次。

    ``tool`` 是账本有没有现金余额的工具，问不了时是 ``None``（原因在 ``failure``）。
    ``balances`` 是账本给的余额。``named`` 是用户点到的钱的代码。
    ``shown`` 表示余额已经作为答案摆出来了。
    """

    tool: bool | None
    balances: CashBalances | None = None
    failure: LedgerError | None = None
    named: str | None = None
    shown: bool = False


def look_up(ledger: LedgerPort) -> CashSeen:
    """这个函数向账本问一次现金余额，返回余额、没有工具，或为什么问不了。"""
    try:
        return CashSeen(tool=True, balances=ledger.cash_balances())
    except LedgerError as error:
        if error.code == NO_CASH_TOOL:
            return CashSeen(tool=False)
        return CashSeen(tool=None, failure=error)


def seen_words(seen: CashSeen, asked: CashAsk | None) -> str:
    """这个函数用一句话说账本这一次对现金说了什么，给页面和试跑脚本用。

    ``asked`` 是说出来的现金问题；现金是顺带问的（摆持仓表、合计表，
    或扣下模型自己的话）时是 ``None``。
    举例：「读了账本，算到 2026-11-24」；「账本没有这个工具」；「问不了账本（LINK_GONE）」。
    问入金或出金时余额没摆出来，会这样说；别的问题且一行都没有，说账本没有现金。
    顺带问时，只说账本有这个工具。页面和试跑脚本各自起这句话的头。

    为什么这样说：页面原来一律说助手查不了现金。
    现在读过账本才说有工具（2026-11-27 产品负责人走查时指出）。
    """
    if seen.tool is False:
        return "the ledger has no tool for them"
    if seen.failure is not None:
        return f"the ledger could not be asked ({seen.failure.code})"
    balances = seen.balances
    if balances is not None and seen.shown:
        return f"read from the ledger, counted up to {balances.day.isoformat()}"
    if balances is not None and asked in (CashAsk.DEPOSIT, CashAsk.WITHDRAWAL):
        return (
            "read from the ledger but not shown: the ledger gives each money's balance, not "
            "each deposit or withdrawal"
        )
    if balances is not None and asked is not None and not balances.balances:
        day = balances.day.isoformat()
        return f"read from the ledger, counted up to {day}: the ledger holds no cash"
    return "the ledger has a tool for them"


def money_of_the_ledger(assets: Sequence[Asset]) -> tuple[tuple[str, str], ...]:
    """这个函数返回账本里每个现金资产的代码和名字，每个词配上它的代码。"""
    return tuple(
        (word, asset.code)
        for asset in assets
        if asset.kind is AssetKind.CASH
        for word in (asset.code, asset.name)
    )


def not_in_ledger_words(code: str) -> str:
    """这个函数说账本没有 ``code`` 这种钱，比如「The ledger has no money EUR.」。"""
    return f"The ledger has no money {code}."


def not_asked_words(failure: LedgerError) -> str:
    """这个函数说账本的现金余额问不了和原因，不给数。"""
    return (
        f"The ledger could not be asked for its cash balances: {failure.message} "
        "No figure is given, and none is worked out from your trades."
    )


def cash_words(asked: CashAsk, seen: CashSeen) -> tuple[str, CashSeen]:
    """这个函数返回对现金问题 ``asked`` 告诉用户的话，和摆出来之后的 ``seen``（``shown``）。

    - 账本有工具，用户问余额或还剩多少：``BALANCES_WORDS`` 加日期，页面再摆每种钱的表（0 也摆）。
      不加总，不换算。点到账本没有的钱说 ``not_in_ledger_words``。
      余额小于 0 加 ``BELOW_ZERO_WORDS``。
      含糊的词（「美金」）不挑任何一行。一行都没有说 ``NO_CASH_ROWS``。
    - 问入金或出金：``NO_DETAIL_WORDS``，不摆表，因为余额不是入金的总和。
    - 账本没有工具：``CASH_WORDS``，和以前一字不差。账本问不了：``not_asked_words``，不给数。
    - 说的是现金却点到币或股票（「今天现金买了2股KO」），可能是买卖被当成问现金。
      回复末尾加 ``TRADE_AS_CASH_WORDS``，请用户把买卖再说一遍（2026-11-26 定）。
    """
    if seen.tool is False:
        return CASH_WORDS, seen
    if seen.failure is not None:
        return not_asked_words(seen.failure), seen
    if asked in (CashAsk.DEPOSIT, CashAsk.WITHDRAWAL):
        return NO_DETAIL_WORDS, seen
    balances = seen.balances
    assert balances is not None
    lines: list[str] = []
    if balances.balances:
        lines.append(BALANCES_WORDS.format(day=balances.day.isoformat()))
    else:
        lines.append(NO_CASH_ROWS)
    codes = {row.code for row in balances.balances}
    if seen.named is not None and seen.named not in codes:
        lines.append(not_in_ledger_words(seen.named))
    if any(row.balance < 0 for row in balances.balances):
        lines.append(BELOW_ZERO_WORDS)
    shown = CashSeen(tool=True, balances=balances, named=seen.named, shown=bool(balances.balances))
    return "\n".join(lines), shown


def _kinds(kinds: Sequence[Manual]) -> str:
    names = [kind.value for kind in kinds]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def manual_words(kinds: Sequence[Manual]) -> str:
    """这个函数说助手不记的钱动了，单独说时什么都没送。

    举例：说了入金 → 「The assistant does not record deposits, so nothing was
    sent to the ledger. Please record it in the ledger yourself.」
    """
    return (
        f"The assistant does not record {_kinds(kinds)}, so nothing was sent to the "
        "ledger. Please record it in the ledger yourself."
    )


def manual_tail(kinds: Sequence[Manual]) -> str:
    """这个函数给回复补一行。买卖旁边还说了助手不记的钱动，那部分请用户自己去账本记。"""
    return (
        f"You also spoke of {_kinds(kinds)}: the assistant does not record those. "
        "Please record that part in the ledger yourself."
    )
