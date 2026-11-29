"""这个文件管一件事：每条追问由程序自己写的那句话。

template_sentence 给被问的东西返回一个朴素的英文问句。
模型的句子不能用时就换上它，所以能问的每一条都有一句。
句子只说问什么和为什么问；原话、已知的值、供选的答案，
由程序摆在问题旁边。

用账本自己的资产表时，内置句子里的 coin 要改。
改成这笔资产的实际名字（见 core/asset_words.py）。
是股票就叫股票，是币就叫币，没认出就叫资产，手续费那边叫 fee asset。
用内置表时，每句话和原来一模一样。

这个文件不管要不要问、问哪一栏，那是 core/followup.py 的事。
没有特别的决定。
"""

from __future__ import annotations

from ledger_hand.core.asset_words import AssetWord, cell_name, problem_words
from ledger_hand.core.followup import AMOUNT_CELLS, AskCell, AskWhichCell, Cell, ConfirmCoin
from ledger_hand.core.validation import Missing, Violation

# 一栏缺了、或者要重新给值时，问什么。
_ASK = {
    Cell.SIDE: "Was this trade a buy or a sell?",
    Cell.COIN: "Which coin was bought or sold in this trade?",
    Cell.QUANTITY: "How much of the coin was bought or sold?",
    Cell.PRICE: "What was the price of one coin, in USDT?",
    Cell.TOTAL: "What was the total paid or received, in USDT, without the fee?",
    Cell.FEE: "What was the fee for this trade?",
    Cell.FEE_COIN: "Which coin or currency was the fee paid in?",
    Cell.OCCURRED: "When did this trade happen?",
    Cell.PLATFORM: "What shorter name should be kept for the platform (or 'none')?",
    Cell.NOTE: "What shorter note should be kept (or 'none')?",
    Cell.QUOTE: "Which currency was this trade priced in?",
}

# 有几种毛病，值得直接写进问句里。
_BECAUSE = {
    Violation.IN_THE_FUTURE: "That time lies in the future; when did this trade happen?",
    Violation.OFFSET_HAS_SECONDS: (
        "That time cannot be written for the ledger; when did this trade happen?"
    ),
    Violation.COIN_NOT_A_SYMBOL: (
        "That coin cannot be written as a ledger symbol; which coin was it?"
    ),
    Violation.FEE_COIN_NOT_A_SYMBOL: (
        "That fee coin cannot be written as a ledger symbol; which coin was the fee paid in?"
    ),
    Violation.PLATFORM_TOO_LONG: (
        "The platform's name is longer than the ledger allows; "
        "what shorter name should be kept (or 'none')?"
    ),
    Violation.NOTE_TOO_LONG: (
        "The note is longer than the ledger allows; what shorter note should be kept (or 'none')?"
    ),
}


# 问成交价和成交金额时，句子里点出这笔买卖用哪种钱记价。
# 不知道是哪种钱时就不点。给用账本清单做的资产表用，它可能不止用 USDT 记价。
_ASK_IN = {
    Cell.PRICE: "What was the price of one unit{in_money}?",
    Cell.TOTAL: "What was the total paid or received{in_money}, without the fee?",
}


# 内置表里说 coin 的那些句子，在账本自己的表下这样写。
# 要么不点资产种类，要么点这笔自己的（股票、币、资产）。
_LEDGER_ASK = {
    Cell.COIN: "Which asset was bought or sold in this trade?",
    Cell.FEE_COIN: "Which asset or currency was the fee paid in?",
}
_LEDGER_QUANTITY = {
    AssetWord.SHARE: "How many shares were bought or sold?",
    AssetWord.COIN: "How much of the coin was bought or sold?",
    AssetWord.ASSET: "How much of the asset was bought or sold?",
}
_LEDGER_BECAUSE = {
    Violation.COIN_NOT_A_SYMBOL: "The ledger lists no asset by that name; which asset was it?",
    Violation.FEE_COIN_NOT_A_SYMBOL: (
        "The ledger lists no asset by that name for the fee; "
        "which asset or currency was the fee paid in?"
    ),
}
_LEDGER_FEE_BELOW = (
    "A fee paid in the asset bought has to be smaller than the quantity; "
    "which of the two is wrong, and what is its right value?"
)


def template_sentence(
    asked: AskCell | ConfirmCoin | AskWhichCell,
    word: str | None,
    money: str | None = None,
    asset: AssetWord | None = None,
) -> str:
    """这个函数返回程序对 asked 问的那句话；word 是确认币时问到的那个词。

    money 是这笔买卖用哪种钱记价，问成交价或成交金额时点这个名字。
    为空表示不知道是哪种钱，就不点名；None 沿用内置句子，里面写 USDT。
    asset 是账本自己的资产表怎么叫这笔的资产；None 沿用内置句子。

    举例：问成交价，money 是 "USD" → 答 "What was the price of one unit, in USD?"。
    """
    if asset is not None and not isinstance(asked, ConfirmCoin):
        ledger_s = _ledger_sentence(asked, asset)
        if ledger_s is not None:
            return ledger_s
    if isinstance(asked, ConfirmCoin):
        if asked.cell is Cell.COIN:
            return f'Is "{word}" the symbol of a coin?'
        return f'Is "{word}", which the fee was paid in, the symbol of a coin?'
    if isinstance(asked, AskWhichCell):
        if asked.cells == AMOUNT_CELLS:
            return (
                "Quantity times price does not match the total; "
                "which of the three is wrong, and what is its right value?"
            )
        return (
            "A fee paid in the bought coin has to be smaller than the quantity; "
            "which of the two is wrong, and what is its right value?"
        )
    if asked.because in _BECAUSE:
        return _BECAUSE[asked.because]
    if isinstance(asked.because, Missing):
        if money is not None and asked.cell in _ASK_IN:
            return _ASK_IN[asked.cell].format(in_money=f", in {money}" if money else "")
        return _ASK[asked.cell]
    return f"The {asked.cell.value} cannot be used ({asked.because.value}); what should it be?"


def _ledger_sentence(asked: AskCell | AskWhichCell, asset: AssetWord) -> str | None:
    """这个函数在内置句子说 coin 的地方，给出账本的表自己的句子；别处返回 None。"""
    if isinstance(asked, AskWhichCell):
        return None if asked.cells == AMOUNT_CELLS else _LEDGER_FEE_BELOW
    if asked.because in _LEDGER_BECAUSE:
        return _LEDGER_BECAUSE[asked.because]
    if asked.because in _BECAUSE:
        return None
    if isinstance(asked.because, Missing):
        if asked.cell is Cell.QUANTITY:
            return _LEDGER_QUANTITY[asset]
        return _LEDGER_ASK.get(asked.cell)
    name = cell_name(asked.cell, ledger=True)
    because = problem_words(asked.because, ledger=True)
    return f"The {name} cannot be used ({because}); what should it be?"
