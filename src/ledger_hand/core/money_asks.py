"""这个文件管一件事：认出助手不记录的钱的动作，和问任何一种钱还剩多少。

这个文件只读用户自己的话，不问账本，也不问模型，账本列了什么由调用方传进来。
它有两种读法，和问现金（``cash_words``）分开，不改动后者（2026-11-26 定）。
两边只共用钱的词，词取自 ``ledger_table.SPOKEN_MONEYS``。

``statement`` 认出用户说「已经做了」、但助手不记录的事，一共四种，见 ``Manual``。
句子里有提问或请求的句式，就不算陈述。
同一句里还说了买卖时（``with_trade``），买卖照记，其余部分说成要手动记。

``left_asked`` 认出「某种钱还剩多少」，``named_money`` 读出点的是哪种钱。
单独一个 "欧" 只在紧跟数字、或紧挨着「还有多少」这类话时才是欧元。

为什么：入金、出金、换汇、分红由账本在自己的页面上记，助手一律不提议
（产品负责人 2026-11-25 定）。问到问现金不认识的钱，用户仍能拿到账本的余额（2026-11-26 定）。
"""

from __future__ import annotations

import enum
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ledger_hand.core.ledger_table import SPOKEN_MONEYS

_VAGUE = "vague"
# "欧" 只有紧跟数字、或者紧挨「还剩多少」这类句式时才是欧元。
_EURO_SIGN = "欧"


class Manual(enum.Enum):
    """助手不记录的一类钱的动作。枚举的值是它的复数叫法。

    - DEPOSIT 入金："入金"、"充值"、"存入"、"入了500美金"、"转入了500U"、"deposit"。
      "买入金额"、"收入"、"投入"、"买入了30美金"（那是买入）不算。
    - WITHDRAWAL 出金："出金"、"提现"、"取现"、"出了200美金"、"withdraw"。
      "卖出金额"、"卖出了"、"支出"不算。
    - EXCHANGE 换汇：有换的动词（"换成"、"兑换"、"convert"）、点了钱，并且没点任何币或股票。
      "用100 USDT换了0.001个BTC" 是买入。"换汇费"、"FX fee" 是手续费，不是换汇。
    - DIVIDEND 分红："分红"、"派息"、"股息"、"dividend"。
    """

    DEPOSIT = "deposits"
    WITHDRAWAL = "withdrawals"
    EXCHANGE = "currency exchanges"
    DIVIDEND = "dividends"


@dataclass(frozen=True)
class Statement:
    """用户说做了、要手动记的事：每一类，以及旁边有没有说买入或卖出。"""

    kinds: tuple[Manual, ...]
    with_trade: bool


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _any(patterns: Iterable[str], text: str) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


_BREAK = r"[^，,。.?？!！;；]"

_QUESTION = (
    r"多少",
    r"几",
    r"吗",
    r"什么",
    r"怎么",
    r"哪",
    r"[?？]",
    r"(?<![a-z])how(?![a-z])",
    r"(?<![a-z])(?:what|which|whether)(?![a-z])",
    r"(?<![a-z])(?:did|do|does|have|has|can|could|was|were|is|are) (?:i|we|you)(?![a-z])",
)
_REQUEST = (
    r"查",
    r"看",
    r"告诉我",
    r"列出",
    r"列一下",
    r"统计",
    r"算一下",
    r"(?<![a-z])(?:show|list|tell me|check|find|look up)(?![a-z])",
)
_DEPOSIT = (
    r"(?<![收投买录输转加])入金(?!额)",
    rf"(?<![买收投])入了{_BREAK}{{0,8}}?金(?!额)",
    r"转入了?\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:u|usdt)(?![a-z])",
    r"充值",
    r"存入",
    r"(?<![a-z])deposit(?:s|ed|ing)?(?![a-z])",
    r"(?<![a-z])top(?:ped|s)?[ -]?up(?![a-z])",
)
_WITHDRAWAL = (
    r"(?<![卖支付售])出金(?!额)",
    rf"(?<![卖售支付])出了{_BREAK}{{0,8}}?金(?!额)",
    r"提现",
    r"取现",
    r"(?<![a-z])withdr(?:aw|aws|awn|awal|awals|awing|ew)(?![a-z])",
    r"(?<![a-z])cash(?:ed|ing)? out(?![a-z])",
)
_DIVIDEND = (
    r"分红",
    r"派息",
    r"股息",
    r"(?<![a-z])dividends?(?![a-z])",
)
# 换汇的费用是买卖的手续费，不是换汇：先把它们从句子里去掉。
_EXCHANGE_FEES = (
    r"换汇费",
    r"汇率转换的?费用?",
    r"(?<![a-z])(?:fx|exchange|conversion|currency) fees?(?![a-z])",
    r"(?<![a-z])exchange rates?(?![a-z])",
)
_EXCHANGE = (
    r"换成",
    r"兑换",
    r"换了",
    r"换汇",
    r"(?<![a-z])convert(?:s|ed|ing)?(?![a-z])",
    r"(?<![a-z])exchang(?:e|es|ed|ing)(?![a-z])",
)
_TRADE = (
    r"买",
    r"卖",
    r"购",
    r"抛",
    r"建仓",
    r"加仓",
    r"减仓",
    r"清仓",
    r"(?<![a-z])(?:bought|sold|buy|buys|buying|sell|sells|selling|purchas(?:e|ed|es|ing))"
    r"(?![a-z])",
)
# 这几个词看着像某一类、其实不是：买入的金额、收入、卖出的金额。
_NOT_A_KIND = (r"买入金额", r"卖出金额", r"收入金额")


def asks_or_requests(said: str) -> bool:
    """Whether ``said`` has the shape of a question or of a request ("多少", "查", "show")."""
    text = _normal(said)
    return _any(_QUESTION, text) or _any(_REQUEST, text)


def _money_words(extra: Sequence[tuple[str, str]] = ()) -> tuple[tuple[str, str], ...]:
    """这个函数给出每个钱的词和它的代码（含糊的词配 ``_VAGUE``），最长的词排前面。

    单独一个 "欧" 不在里面：它要紧跟数字或某种句式才读。
    """
    pairs = [
        *(
            (word, next(iter(codes)) if len(codes) == 1 else _VAGUE)
            for word, codes in SPOKEN_MONEYS
            if word != _EURO_SIGN
        ),
        *extra,
    ]
    seen: dict[str, str] = {}
    for word, code in pairs:
        if word.strip():
            seen.setdefault(_normal(word), code)
    return tuple(sorted(seen.items(), key=lambda pair: len(pair[0]), reverse=True))


def _escaped(word: str) -> str:
    escaped = re.escape(word)
    if word[-1].isascii() and word[-1].isalnum():
        escaped += r"(?![a-z])"
    if word[0].isascii() and word[0].isalnum():
        escaped = r"(?<![a-z])" + escaped
    return escaped


def _money_pattern(pairs: Sequence[tuple[str, str]]) -> str:
    return "(?:" + "|".join(_escaped(word) for word, _ in pairs) + ")"


_SHAPES = r"(?:还有|还剩|剩下|剩余|还剩下|剩)"


def _euro_places(text: str) -> list[int]:
    """这个函数给出 ``text`` 里单独一个 "欧" 当欧元用的位置。"""
    patterns = (
        rf"[0-9]\s*({_EURO_SIGN})(?![元洲易])",
        rf"{_SHAPES}(?:多少|几)?(?:个|块)?\s*({_EURO_SIGN})(?![元洲易])",
        rf"(?:^|[^\w])({_EURO_SIGN})(?![元洲易])\s*{_SHAPES}",
    )
    return sorted({match.start(1) for pattern in patterns for match in re.finditer(pattern, text)})


def money_named(said: str, extra: Sequence[tuple[str, str]] = ()) -> tuple[str, ...]:
    """这个函数给出 ``said`` 点的每种钱的代码，按第一次点到的顺序；含糊的词给 ``"vague"``。

    ``extra`` 是更多的词和它们的代码：账本里每个现金资产的代码和名字。
    举例："把100欧元换成了108美元" → 答 ("EUR", "USD")。
    举例："100U换成美金" → 答 ("USDT", "vague")。
    """
    text = _normal(said)
    pairs = _money_words(extra)
    codes = dict(pairs)
    found: list[tuple[int, str]] = []
    for match in re.finditer(_money_pattern(pairs), text):
        found.append((match.start(), codes[match.group(0)]))
    found += [(place, "EUR") for place in _euro_places(text)]
    ordered = [code for _, code in sorted(found)]
    return tuple(dict.fromkeys(ordered))


def _held(text: str, held: Sequence[str]) -> bool:
    names = [name for name in held if name.strip()]
    if not names:
        return False
    pattern = "(?:" + "|".join(_escaped(_normal(name)) for name in names) + ")"
    return re.search(pattern, text) is not None


def names_a_holding(said: str, held: Sequence[str]) -> bool:
    """这个函数回答：``said`` 有没有点到 ``held`` 里的名字（币和股票的名字，钱不算）。"""
    return _held(_normal(said), held)


def may_be_exchange(said: str) -> bool:
    """这个函数回答：``said`` 像不像在说换汇，即有换的动词，并且点了钱。

    调用方这时要去问账本它的资产，好知道它持有哪些币和股票，再让 ``statement`` 判断。
    """
    text = _normal(said)
    for fee in _EXCHANGE_FEES:
        text = re.sub(fee, " ", text)
    return _any(_EXCHANGE, text) and bool(money_named(text))


def statement(
    said: str, held: Sequence[str] = (), extra: Sequence[tuple[str, str]] = ()
) -> Statement | None:
    """这个函数判断 ``said`` 说了哪些做过的、要手动记的事；没有就返回 ``None``。

    ``held`` 是账本认识的币和股票的名字，加上内置币的名字。
    ``extra`` 是账本的现金钱，每个词配它的代码。提问或请求不算陈述。
    点了 ``held`` 里任何一个名字，就算旁边说了买卖。
    只有没点币和股票、也没说买卖的陈述，才由程序整个回答。
    原因：买卖动词的清单总会漏，"股息再投资了0.1股KO" 和
    "入金后上车了0.01个BTC" 曾被整句吞掉（2026-11-26 返工）。
    """
    if asks_or_requests(said):
        return None
    text = _normal(said)
    for words in _NOT_A_KIND:
        text = text.replace(words, " ")
    kinds: list[Manual] = []
    if _any(_DEPOSIT, text):
        kinds.append(Manual.DEPOSIT)
    if _any(_WITHDRAWAL, text):
        kinds.append(Manual.WITHDRAWAL)
    if _exchange(text, held, extra):
        kinds.append(Manual.EXCHANGE)
    if _any(_DIVIDEND, text):
        kinds.append(Manual.DIVIDEND)
    if not kinds:
        return None
    beside = _any(_TRADE, text) or _held(text, held)
    return Statement(kinds=tuple(kinds), with_trade=beside)


def _exchange(text: str, held: Sequence[str], extra: Sequence[tuple[str, str]]) -> bool:
    for fee in _EXCHANGE_FEES:
        text = re.sub(fee, " ", text)
    if not _any(_EXCHANGE, text):
        return False
    if not money_named(text, extra):
        return False
    return not _held(text, held)


def left_asked(said: str, extra: Sequence[tuple[str, str]] = ()) -> bool:
    """这个函数回答：``said`` 是不是在问某种钱还剩多少，两张表里的任何钱都行。

    举例："我还有多少欧元"、"我还剩多少EUR"、"欧还剩多少"、"how much euro do I have left"，是。
    "欧易还有多少币"、"我还有多少BTC"，不是。
    """
    text = _normal(said)
    money = _money_pattern(_money_words(extra))
    patterns = (
        rf"{_SHAPES}(?:多少|几)(?:个|块)?\s*{money}",
        rf"{money}\s*{_SHAPES}",
        rf"(?<![a-z])how (?:much|many) {money} (?:do|does|did|have|can) (?:i|we) "
        r"(?:still )?(?:have|got|hold|own)(?![a-z])",
        rf"{money} (?:left|remaining)(?![a-z])",
        rf"(?<![a-z])(?:do|have) (?:i|we) (?:still )?(?:have|got) (?:any |enough |some )?{money}",
    )
    if _any(patterns, text):
        return True
    return _any(
        (
            rf"{_SHAPES}(?:多少|几)(?:个|块)?\s*{_EURO_SIGN}(?![元洲易])",
            rf"(?:^|[^\w]){_EURO_SIGN}(?![元洲易])\s*{_SHAPES}",
        ),
        text,
    )


def named_money(said: str, extra: Sequence[tuple[str, str]] = ()) -> str | None:
    """这个函数给出 ``said`` 明说的那一种钱的代码；不是正好一种就返回 ``None``。

    没点钱、点了含糊的词（"美金"、"刀"、"$"，从不替它选 USDT 还是美元）、
    或者点了不止一种，都返回 ``None``。
    """
    named = money_named(said, extra)
    if len(named) != 1 or named[0] == _VAGUE:
        return None
    return named[0]
