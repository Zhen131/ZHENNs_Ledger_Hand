"""这个文件管一件事：查完账本后，模型写的话能不能给用户看，还是换成程序的话。

查完账本，程序自己把表摆出来（lookups.py），模型只在旁边写一两句。
这些话给用户看之前要检查（check_explanation）。
话里每个阿拉伯数字，都得在这一轮交给模型的东西里，或者在用户刚说的话里。
数字按值比，去掉千位逗号。中文数字（「一共」「两笔」）不算数字。

话里有一个数对不上，或者话超过 LONGEST_EXPLANATION，就不用模型的话。
程序改说 AFTER_A_TABLE，不用的原因记下来。
这一轮没查任何东西时，回答里不许有像金额的数（check_plain_answer）。
这样查宁可错拒好话，不放过一个编出来的数。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# 中文或英文的一两句话，300 个字符足够。这是猜的，要核。
# 要拿真实的解释对一对。
LONGEST_EXPLANATION = 300

AFTER_A_TABLE = "Here is what the ledger returned."
NO_TABLE = (
    "I can only answer from your ledger: your trades, the sums of a stretch of time, "
    "what you hold now, and the assets it knows. Please ask about one of those."
)

# 全角数字和全角小数点当成普通的读，别的都不动。
_DIGITS = str.maketrans({chr(0xFF10 + digit): str(digit) for digit in range(10)} | {"．": "."})
_NUMBER = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?![0-9])(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?")


@dataclass(frozen=True)
class Withheld:
    """模型的话没被用，以及为什么，一句话，留给记录。"""

    reason: str


def numbers_in(text: str) -> tuple[str, ...]:
    """这个函数找出 text 里每一个用阿拉伯数字写的数，保持原来的写法。

    全角数字先当普通数字读。
    举例："共 61,940，手续费 0.5" → 答 ("61,940", "0.5")。
    """
    return tuple(_NUMBER.findall(text.translate(_DIGITS)))


def _value(number: str) -> Decimal | None:
    try:
        return Decimal(number.replace(",", ""))
    except InvalidOperation:
        return None


def check_explanation(words: str, checked_against: Iterable[str]) -> Withheld | None:
    """这个函数问 words 能不能摆在表旁边给用户看；能就返回 None，不能就说为什么。

    checked_against 是核对的范围。
    它是这一轮交给模型的表头和表格里的数字，加上用户刚说的话。
    日子、笔数、每一行的时间都算在表头和表格里。
    日期拆成几部分：「2026-10-06」给出 2026、10 和 6。数字前的正负号不看。

    举例：表里有 61,940，模型写「共 61,940 USDT」→ 能；写「共 61,950」→ 不能。

    什么时候出错：不抛错。话太长，或有一个数在范围里找不到，返回 Withheld。
    """
    if len(words) > LONGEST_EXPLANATION:
        return Withheld(f"longer than {LONGEST_EXPLANATION} characters")
    allowed = {
        value
        for text in checked_against
        for number in numbers_in(text)
        if (value := _value(number)) is not None
    }
    for number in numbers_in(words):
        if _value(number) not in allowed:
            return Withheld(f"{number} is not in what the ledger returned")
    return None


def check_plain_answer(words: str) -> Withheld | None:
    """这个函数问没查账本时的回答里有没有像金额的数；没有返回 None，有就说为什么。

    像金额的数：带小数点的，或者有三位以上数字的。
    举例："61000"、"0.5"、"2026" 都算；「你可以问我 10 月的交易」里的 10 不算。

    什么时候出错：不抛错。有像金额的数就返回 Withheld，调用方改说 NO_TABLE。
    """
    for number in numbers_in(words):
        if "." in number or sum(character.isdigit() for character in number) >= 3:
            return Withheld(f"{number} looks like an amount, and nothing was looked up")
    return None
