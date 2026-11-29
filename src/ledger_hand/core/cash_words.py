"""这个文件管一件事：认出问现金的问法，和模型在钱旁边编出来的数字。

这个文件只凭用户自己的话，判断他是不是在问现金，不问账本，也不问模型。
助手的八个工具都读不了现金余额、入金或出金。
所以这样的问题由程序自己如实回答（``flows.cash_question``）。

认不出的问法见 ``docs/known-gaps.md``，比如 "我还能买多少BTC"。
点的是币不是钱的（"我还有多少BTC" 是持仓），交给模型。

``unsaid_cash_figure`` 在没查过账本时检查模型的话。
话里点了一种钱，又出现一个用户从没说过的数，就挡下。
这样模型编的数永远不会被当成现金说出去。

为什么词放在一处：问法和检查必须用同一份词，否则一个认识的钱，另一个不认识。
（产品负责人 2026-11-25 定：问现金，就如实说查不了。）
"""

from __future__ import annotations

import enum
import re
import unicodedata
from collections.abc import Iterable, Sequence
from decimal import Decimal, InvalidOperation

from ledger_hand.core.ledger_records import Asset, AssetKind
from ledger_hand.core.ledger_table import VAGUE_MONEY_CODES, names_of, words_naming
from ledger_hand.core.numbers import Recognised, read_number


class CashAsk(enum.Enum):
    """问现金的哪一种问法。

    - CASH：直接说到现金或余额，如 "现金"、"余额"、"可用资金"、"cash"、"buying power"。
    - LEFT：问还剩多少某种钱，如 "我还有多少USDT"、"账上还剩多少美元"、"USDT还剩多少"。
    - DEPOSIT：问存进来的钱，如 "入金"、"入了多少金"、"充值"、"deposit"、"top up"。
      "买入金额"、"收入金额"、"买入了30美金" 不算。
    - WITHDRAWAL：问取出去的钱，如 "出金"、"提现"、"withdraw"。"卖出金额"、"支出金额" 不算。
    """

    CASH = "cash or a balance"
    LEFT = "how much of a money is still had"
    DEPOSIT = "money put in"
    WITHDRAWAL = "money taken out"


# 不管账本把什么列成现金，都算钱的词。有表里指 USDT 或美元的每个词，含糊的也算
# （"美金"、"bucks" 可能是任一种），再加 "钱"、"money"、"cash"。
# 和记录时读的是同一份词，所以模型在 "50 bucks" 旁边编的数也会被挡下（2026-11-28）。
BASE_MONEY_WORDS: tuple[str, ...] = (
    *words_naming(VAGUE_MONEY_CODES),
    "钱",
    "money",
    "cash",
)

_CASH = (
    r"现金",
    r"可用资金",
    r"(?<![a-z])cash(?![a-z])",
    r"(?<![a-z])buying power(?![a-z])",
)
# "余额" 和 "balance"：除非句子点了手里的资产，否则算现金（见 ``_balance_is_cash``）。
_BALANCE = r"(?:余额|(?<![a-z])balances?(?![a-z]))"
_DEPOSIT = (
    r"(?<![收投买录输转加])入金(?!额)",
    r"(?<!买)入了[^，,。.?？!！]{0,3}?金(?!额)",
    r"充值",
    r"存入",
    r"(?<![a-z])deposit(?:s|ed|ing)?(?![a-z])",
    r"(?<![a-z])top(?:ped)?[ -]?up(?![a-z])",
)
_WITHDRAWAL = (
    r"(?<![卖支付售])出金(?!额)",
    r"(?<![卖售])出了[^，,。.?？!！]{0,3}?金(?!额)",
    r"提现",
    r"取现",
    r"(?<![a-z])withdr(?:aw|aws|awn|awal|awals|awing|ew)(?![a-z])",
)
# 问「还剩多少」的句式（"还有多少"、"how much ... have"），点没点东西都行。
_LEFT_SHAPES = (
    r"(?:还有|还剩|剩下|剩余|还剩下|剩|有)(?:多少|几)",
    r"(?:还有|还剩|剩下|剩余|剩)",
    r"(?<![a-z])how (?:much|many)(?![a-z]).*"
    r"(?<![a-z])(?:have|got|hold|own|left|remaining)(?![a-z])",
    r"(?<![a-z])(?:do|have) (?:i|we) (?:still )?(?:have|got)(?![a-z])",
)
_CHINESE_NUMERALS = "零〇一二两三四五六七八九十百千万亿点"
_NUMBER = rf"(?:[0-9][0-9,]*(?:\.[0-9]+)?|[{_CHINESE_NUMERALS}]+)"


def _normal(text: str) -> str:
    """这个函数把 ``text`` 转成匹配用的样子：全角变普通，字母统一大小写。"""
    return unicodedata.normalize("NFKC", text).casefold()


def money_words(assets: Iterable[Asset] = ()) -> tuple[str, ...]:
    """这个函数给出所有算钱的词：基础词，加上账本里每个现金资产的代码和名字。

    LEFT 问法里的钱，是这里的词之一。钱的词都从 ``ledger_table`` 来，不在这里写死。
    举例：账本里有现金资产 EUR，名叫 "Euro"，"EUR" 和 "Euro" 也算钱的词。
    """
    found = list(BASE_MONEY_WORDS)
    for asset in assets:
        if asset.kind is AssetKind.CASH:
            found += [asset.code, asset.name]
    return tuple(dict.fromkeys(word for word in found if word.strip()))


def _money(words: Sequence[str]) -> str:
    """这个函数给出匹配 ``words`` 里任何一个词的正则；纯拉丁字母的词要自成一个词。"""
    parts = []
    for word in sorted({_normal(word) for word in words}, key=len, reverse=True):
        escaped = re.escape(word)
        if word[-1].isascii() and word[-1].isalnum():
            escaped += r"(?![a-z])"
        if word[0].isascii() and word[0].isalpha():
            escaped = r"(?<![a-z])" + escaped
        parts.append(escaped)
    return "(?:" + "|".join(parts) + ")"


def _any(patterns: Sequence[str], text: str) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


def names_a_balance(said: str) -> bool:
    """这个函数回答：``said`` 里有没有 "余额" 或 "balance"；有的话调用方要去问手里的资产。"""
    return re.search(_BALANCE, _normal(said)) is not None


def may_ask_what_is_left(said: str) -> bool:
    """这个函数回答：不管点了什么，``said`` 的句式像不像在问还剩多少。

    只有这个答 True 时，调用方才去问账本它的现金资产。
    """
    return _any(_LEFT_SHAPES, _normal(said))


def _left(text: str, words: Sequence[str]) -> bool:
    money = _money(words)
    patterns = (
        rf"(?:还有|还剩|剩下|剩余|还剩下|剩|有)(?:多少|几)(?:个|块)?\s*{money}",
        rf"{money}\s*(?:还有|还剩|剩下|剩余|还剩下|剩)",
        rf"(?<![a-z])how (?:much|many) {money} (?:do|does|did|have|can) (?:i|we) "
        r"(?:still )?(?:have|got|hold|own)(?![a-z])",
        rf"{money} (?:left|remaining)(?![a-z])",
        rf"(?<![a-z])(?:do|have) (?:i|we) (?:still )?(?:have|got) (?:any |enough |some )?{money}",
    )
    return _any(patterns, text)


def held_names(assets: Iterable[Asset]) -> tuple[str, ...]:
    """这个函数给出账本里不是现金的资产的所有名字：代码、名字和借来的叫法。

    举例：账本里有 BTC，答 "BTC"、"Bitcoin"、"比特币"、"大饼"。
    """
    listed = tuple(assets)
    held = {asset.code for asset in listed if asset.kind is not AssetKind.CASH}
    sayings = names_of(listed).sayings()
    return tuple(dict.fromkeys(name for name, code in sayings if code in held and name.strip()))


# 问钱够不够买东西：这样问的余额算现金。
_AFFORD = (
    r"够不够",
    r"够[^，,。.?？!！]{0,6}买",
    r"(?<![a-z])enough(?![a-z]).*(?<![a-z])buy(?![a-z])",
    r"(?<![a-z])afford(?![a-z])",
)
# 数资产的词：和这样的词一起说的余额，是那个资产的，不是现金。
_COUNTERS = (
    r"股",
    r"币",
    r"个",
    r"枚",
    r"份",
    r"(?<![a-z])(?:shares?|coins?|stocks?|tokens?)(?![a-z])",
)


def _balance_is_cash(text: str, held: Sequence[str]) -> bool:
    """这个函数回答：``text`` 里点到的余额，问的是不是现金（2026-11-25 第二次返工）。

    先看问的是不是够不够买：是，不管点了什么都算现金。
    再看句子里任何地方有没有非现金资产的名字，
    或者有数资产的词（"股"、"个"、"shares"）：有，不算现金。
    都没有就算现金。
    """
    if _any(_AFFORD, text):
        return True
    if held and re.search(_money(held), text):
        return False
    return not _any(_COUNTERS, text)


def cash_question(
    said: str, words: Sequence[str] = BASE_MONEY_WORDS, held: Sequence[str] = ()
) -> CashAsk | None:
    """这个函数判断 ``said`` 是哪一种问现金的问法；都不是就返回 ``None``。

    ``words`` 是钱的词（``money_words``）。``held`` 是不是现金的资产的名字
    （``held_names``），这样 "余额里 ETH 还有几个" 算持仓，不算现金。
    按 ``CashAsk`` 的顺序一种种试，第一个对上的就是答案。
    """
    text = _normal(said)
    if _any(_CASH, text):
        return CashAsk.CASH
    if re.search(_BALANCE, text) and _balance_is_cash(text, held):
        return CashAsk.CASH
    if _left(text, words):
        return CashAsk.LEFT
    if _any(_DEPOSIT, text):
        return CashAsk.DEPOSIT
    if _any(_WITHDRAWAL, text):
        return CashAsk.WITHDRAWAL
    return None


_CASH_NAMES = r"(?:现金|余额|(?<![a-z])(?:cash|balances?)(?![a-z]))"
_SAID_NUMBER = re.compile(
    rf"[0-9][0-9,]*(?:\.[0-9]+)?(?:[万亿千]|[kw](?![a-z]))?|[{_CHINESE_NUMERALS}]+"
)
_ONES = {
    word: value
    for value, word in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ]
    )
}
_TENS = {
    word: value * 10
    for value, word in enumerate(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], start=2
    )
}
_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000}
_WORD_NUMBER = re.compile(
    r"(?<![a-z])(?:(?:a|and|" + "|".join((*_ONES, *_TENS, *_SCALES)) + r")(?:[ -]+|(?![a-z])))+",
)


def _spelled(words: str) -> Decimal | None:
    """这个函数把用英文单词拼出的数读成值，读不成就返回 ``None``。

    举例："fifty" → 答 50。"a thousand" → 答 1000。"twenty-five" → 答 25。
    """
    total, current, seen = 0, 0, False
    parts = [part for part in re.split(r"[ -]+", words.strip()) if part]
    for index, part in enumerate(parts):
        if part in _ONES or part in _TENS:
            current += _ONES.get(part, 0) + _TENS.get(part, 0)
            seen = True
        elif part in _SCALES:
            scale = _SCALES[part]
            if scale == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * scale
                current = 0
            seen = True
        elif part == "a" and index + 1 < len(parts) and parts[index + 1] in _SCALES:
            current = 0
    return Decimal(total + current) if seen else None


def figures_in(text: str) -> tuple[tuple[str, Decimal], ...]:
    """这个函数给出 ``text`` 里的每个数，连同写出来的样子和值：数字、中文数字、英文单词都算。

    举例："1万美元" 的值是 10000，"一千" 是 1000，"fifty" 是 50，"1,000.0" 是 1000。
    读不出的中文数字不收。英文单词只读 0 到 99、hundred、thousand、million。
    """
    normal = _normal(text)
    found: list[tuple[str, Decimal]] = []
    for match in _SAID_NUMBER.finditer(normal):
        written = match.group(0)
        reading = read_number(written)
        if isinstance(reading, Recognised):
            found.append((written, reading.value))
            continue
        digits = re.match(r"[0-9][0-9,]*(?:\.[0-9]+)?", written)
        if digits is not None:
            try:
                found.append((digits.group(0), Decimal(digits.group(0).replace(",", ""))))
            except InvalidOperation:
                continue
    for match in _WORD_NUMBER.finditer(normal):
        value = _spelled(match.group(0))
        if value is not None:
            found.append((match.group(0).strip(), value))
    return tuple(found)


def unsaid_cash_figure(
    reply: str, words: Sequence[str] = BASE_MONEY_WORDS, user_said: Sequence[str] = ()
) -> str | None:
    """这个函数找出 ``reply`` 里一个用户从没说过的数，前提是 ``reply`` 还点了一种钱。

    没有这样的数就返回 ``None``。

    点一种钱，是出现钱的词（``words``），或 "现金"、"余额"、"cash"、"balance"，在哪都行。
    数不用紧挨着它（2026-11-25 第二次返工）。数按值比，"一千" 就是用户说的 "1000"。
    举例：回复 "你的 USDT 余额是 50"，用户从没说过 50 → 答 "50"。
    """
    normal = _normal(reply)
    if not (re.search(_money(words), normal) or re.search(_CASH_NAMES, normal)):
        return None
    said = {value for text in user_said for _, value in figures_in(text)}
    for written, value in figures_in(reply):
        if value not in said:
            return written
    return None
