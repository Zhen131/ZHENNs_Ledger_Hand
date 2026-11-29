"""这个文件管一件事：用户问现金的问题，在问模型之前就拦住，照实回答。

助手查不了现金余额、入金或出金，模型拿到的八个工具里没有一个能读它们。
被问「我还有多少USDT」，模型可能自己编个数，或把持仓成本当成剩下的钱。
所以程序先读用户的话（``core.cash_words``）：

- ``caught`` 判断这句话是不是在问现金。
- ``CASH_WORDS`` 是这时告诉用户的话，替换模型本会说的。
  意思是助手还查不了现金，余额在账本首页，也不从买卖里算。不摆表，不说数。
- ``withheld_cash`` 是后面的检查。问题没被拦住、模型又没查就回答，
  回答里带一个用户没说过的数，就不显示，改说 ``CASH_WORDS``。

告诉用户的话永远是程序自己的，不是模型的。
2026-11-25 产品负责人定：助手被问到现金就照实说查不到，不要自己从买卖里推。
"""

from __future__ import annotations

from collections.abc import Sequence

from ledger_hand.assistant.explanation import Withheld
from ledger_hand.core.cash_words import (
    BASE_MONEY_WORDS,
    CashAsk,
    cash_question,
    held_names,
    may_ask_what_is_left,
    money_words,
    names_a_balance,
    unsaid_cash_figure,
)
from ledger_hand.core.ledger_records import Asset
from ledger_hand.core.ledger_table import names_of
from ledger_hand.ports import LedgerError, LedgerPort

CASH_WORDS = (
    "This assistant cannot look up cash yet: it has no way to read a cash balance, "
    "a deposit or a withdrawal, so I cannot tell you this, and I will not work a figure "
    "out from your trades. Your cash balance is on the ledger's home page. You can ask "
    "me about what you hold, your trades, or the sums of a stretch of time."
)


def _assets(ledger: LedgerPort) -> tuple[Asset, ...] | None:
    """这个函数返回账本的资产清单，账本问不了就返回 ``None``。"""
    try:
        return ledger.list_assets()
    except LedgerError:
        return None


def _words(ledger: LedgerPort) -> tuple[str, ...]:
    """这个函数返回钱的词；账本问得了就把它的现金资产也算进去。"""
    assets = _assets(ledger)
    return money_words(assets) if assets is not None else BASE_MONEY_WORDS


def caught(said: str, ledger: LedgerPort) -> CashAsk | None:
    """这个函数判断 ``said`` 是哪一种现金问题；不是，就返回 ``None``，话交给模型。

    钱的词是基础词。只有句子点到余额、或问还剩多少，才去问账本的资产清单。
    这时再加上每个现金资产的代码和名字；别的资产的名字，让「ETH 余额」仍算持仓。
    账本问不了时，用基础词和内置币的名字。
    """
    if not (may_ask_what_is_left(said) or names_a_balance(said)):
        return cash_question(said)
    assets = _assets(ledger)
    if assets is None:
        built_in = tuple(name for name, _ in names_of(()).built_in)
        return cash_question(said, BASE_MONEY_WORDS, built_in)
    return cash_question(said, money_words(assets), held_names(assets))


def withheld_cash(reply: str, ledger: LedgerPort, user_said: Sequence[str] = ()) -> Withheld | None:
    """这个函数说模型的 ``reply`` 为什么不能显示；能显示就返回 ``None``。

    前提是模型没查任何东西。回答点到钱，又带一个用户在这次聊天里没说过的数，就不显示
    （``unsaid_cash_figure``），比如「你的 USDT 余额是 50」。
    用户自己说过的数，可以被问回去（「手续费是 1 USDT 吗？」）。
    只有回答里有数字，才去问账本的现金资产。
    """
    words = _words(ledger) if any(c.isdigit() for c in reply) else BASE_MONEY_WORDS
    found = unsaid_cash_figure(reply, words, user_said)
    if found is None:
        return None
    return Withheld(f"{found!r} is a number the user never said, beside words for a money")
