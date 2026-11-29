"""这个文件管一件事：把人的回答填回草稿，填哪一格，以及回答里一起说的钱怎么处理。

fill 把一个 Filled 回答放进草稿：那一格取这个值（None 就清空）。
价或成交金额旁边说的货币词，成为计价货币。手续费旁边说的，成为手续费的币。
这和抽取时数字旁边的单位一样。回答「按哪种货币计价」，就填那一格。
confirm 把「是不是这个币」的是或否放进资产表或草稿：
答是，这个币在本次运行里加进资产表。答否，清空那一格，之后再问。

fill_from_ledger 用在从账本列表做的资产表上，对价、成交金额、手续费旁边的钱多一条规矩。
这条规矩让回答不会悄悄改掉买卖用的钱（2026-11-25 定）：
- 明说的钱正是买卖自己的钱，就填数字。程序之前猜过这个钱，猜的标记就去掉，因为人现在亲口说了。
- 明说的钱和买卖自己的不一样，什么也不填，返回 MoneyClash，再问人是哪种钱。
- 含糊的词（刀）填数字，跟着买卖已有的钱。买卖还没有钱，就仍然问，不猜。

这个文件不管追问怎么排，那是 questions 的事。
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.followup import AMOUNT_CELLS, Cell, ConfirmCoin, value_of, with_value
from ledger_hand.core.trade import Amount, Inferred, TradeDraft
from ledger_hand.extraction.answer_phrase import Confirmation, Filled
from ledger_hand.extraction.unit_currency import word_identity
from ledger_hand.flows.progress import MoneyClash

# 数字旁边说的钱，说的是哪一格，以及那一格的「猜的」标记。
_MONEY_CELL = {
    Cell.PRICE: (Cell.QUOTE, Inferred.QUOTE),
    Cell.TOTAL: (Cell.QUOTE, Inferred.QUOTE),
    Cell.FEE: (Cell.FEE_COIN, Inferred.FEE_COIN),
}
_MARK_OF = {Cell.QUOTE: Inferred.QUOTE, Cell.FEE_COIN: Inferred.FEE_COIN}
_AMOUNT_OF = {Cell.QUANTITY: Amount.QUANTITY, Cell.PRICE: Amount.PRICE, Cell.TOTAL: Amount.TOTAL}


def fill(draft: TradeDraft, answer: Filled) -> TradeDraft:
    """这个函数返回填入回答之后的草稿。"""
    draft = with_value(draft, answer.cell, answer.value)
    if answer.unit is None:
        return draft
    if answer.cell in (Cell.PRICE, Cell.TOTAL):
        return dataclasses.replace(draft, quote=answer.unit)
    if answer.cell is Cell.FEE:
        return with_value(draft, Cell.FEE_COIN, answer.unit)
    return draft


def fill_from_ledger(
    draft: TradeDraft, answer: Filled, assets: AssetTable, trade: int
) -> TradeDraft | MoneyClash:
    """这个函数返回填入回答后的草稿，回答里的钱和买卖自己的不一样时，返回 MoneyClash。

    trade 是这笔买卖的位置，从 0 数起，会记在 MoneyClash 里。
    举例：买卖用 USDT 计价，人答「69.5美元」，这就是冲突，要再问是哪种钱。
    """
    if answer.cell in _MARK_OF:
        return _unmarked(fill(draft, answer), _MARK_OF[answer.cell])
    if (
        answer.unit is None
        or answer.cell not in _MONEY_CELL
        or not isinstance(answer.value, Decimal)
    ):
        return fill(draft, answer)
    target, mark = _MONEY_CELL[answer.cell]
    current = value_of(draft, target)
    settled = isinstance(current, str) and not _is_vague(current, assets)
    if _is_vague(answer.unit, assets):
        return with_value(draft, answer.cell, answer.value)
    if not settled or not isinstance(current, str):
        return fill(draft, answer)
    said = word_identity(answer.unit, assets)
    before = word_identity(current, assets)
    if said == before:
        return _unmarked(with_value(draft, answer.cell, answer.value), mark)
    return MoneyClash(
        trade=trade,
        cell=answer.cell,
        value=answer.value,
        said=answer.unit,
        said_code=said,
        before=before,
        guessed=mark in draft.inferred,
    )


def settle_clash(
    draft: TradeDraft, clash: MoneyClash, chosen: str, assets: AssetTable
) -> TradeDraft:
    """这个函数在人说清冲突里是哪种钱之后，返回改好的草稿，chosen 是人答的那个词。

    答的钱放进那一格，猜的标记去掉。
    答的是冲突里那个回答的钱：把那个数填进去。
    买卖之前用另一种钱说过（不是猜的）的价或成交金额，清空重问。
    答的是以前那种钱：冲突里的数不填，重问。
    """
    target, mark = _MONEY_CELL[clash.cell]
    draft = _unmarked(with_value(draft, target, chosen), mark)
    if word_identity(chosen, assets) != clash.said_code:
        return draft
    draft = with_value(draft, clash.cell, clash.value)
    if target is Cell.QUOTE and not clash.guessed:
        for cell in AMOUNT_CELLS:
            if cell not in (Cell.QUANTITY, clash.cell) and value_of(draft, cell) is not None:
                draft = _emptied(draft, cell)
    return draft


def _emptied(draft: TradeDraft, cell: Cell) -> TradeDraft:
    """这个函数清空草稿里的数额格 cell，并去掉「程序算的」标记。"""
    draft = with_value(draft, cell, None)
    return dataclasses.replace(draft, derived=draft.derived - {_AMOUNT_OF[cell]})


def _unmarked(draft: TradeDraft, mark: Inferred) -> TradeDraft:
    """这个函数去掉草稿上的猜测标记 mark，一个标记都不剩时，连「猜自哪一笔」也去掉。"""
    if mark not in draft.inferred:
        return draft
    left = draft.inferred - {mark}
    source = draft.inferred_from if left else None
    return dataclasses.replace(draft, inferred=left, inferred_from=source)


def _is_vague(word: str, assets: AssetTable) -> bool:
    return assets.money(word).reading is MoneyReading.VAGUE


def confirm(
    draft: TradeDraft, assets: AssetTable, asked: ConfirmCoin, answer: Confirmation
) -> tuple[TradeDraft, AssetTable]:
    """这个函数返回人对 asked.cell 里的币词答是或否之后的草稿和资产表。"""
    word = value_of(draft, asked.cell)
    if answer is Confirmation.YES and isinstance(word, str):
        return draft, assets.with_confirmed(word)
    return with_value(draft, asked.cell, None), assets
