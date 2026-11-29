"""这个文件管两件事：把一段文字读成一个精确的数，再把一个数写成账本认的文字。

read_number 读一小段话，它应该是一个数（「六万五千」「30 万」「0.02 个」）。
返回三种之一：Recognised 是读准了，带精确的值、数后面的单位词和提醒。
Unsure 是看着像数，但定不下是哪个值，原因是一个 Doubt。NotANumber 是这个程序不读的数。
它从不猜，读不懂的话也不抛错。
write_number 反过来：把精确的数写成账本收的文字，纯数字，没有指数，没有负号。
read_amount 是读一个单独输入的数量的入口，各处读数量都走这里。

这个文件不管一个数是成交价、数量还是手续费，那由调用方说。它也不在整句话里找数。
一条不显然的决定：有歧义的一律给 Unsure，不替用户挑一个读法。
所以「30万一个」可能是 301000，也可能是 30 万一个，这样的话两种都不读（2026-11-29 定）。
各种说法怎么读，细则写在各自的函数上。
"""

from __future__ import annotations

import enum
import itertools
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from ledger_hand.core.arithmetic import without_ending_zeros, working_context
from ledger_hand.core.coins import BUILT_IN_TABLE, means_usdt, spoken_key
from ledger_hand.core.ledger_limits import (
    MAX_DECIMAL_PLACES,
    MAX_SIGNIFICANT_DIGITS,
    SYMBOL_MAX_LENGTH,
    decimal_places,
    fits_digit_limits,
    significant_digits,
)


class Doubt(enum.Enum):
    """这个枚举是一段看着像数的文字没读出值的原因。

    分隔符、乘数、说法、范围、大概、半个或占比、单位、位数太多。
    """

    AMBIGUOUS_SEPARATOR = "the separators can be read in more than one way"
    UNCLEAR_MULTIPLIER = "a letter or word may or may not be meant as a multiplier"
    UNCLEAR_WORDING = "the number words do not add up to one reading"
    RANGE = "a range, not one amount"
    APPROXIMATE = "an approximate amount, not an exact one"
    HALF_OR_SHARE = "a half, a share or a multiple, not a plain amount"
    UNKNOWN_UNIT = "a unit word that is not on the list of units this program knows"
    TOO_MANY_DECIMAL_PLACES = "more decimal places than the ledger holds"
    TOO_MANY_DIGITS = "more digits than the ledger holds"


class Caution(enum.Enum):
    """这个枚举是读准一个数之后要提醒的事：小数点可能其实是千分位的分隔。"""

    POINT_MAY_BE_THOUSANDS_SEPARATOR = "the point may have been meant to group thousands"


@dataclass(frozen=True)
class Recognised:
    """这个类是读准了的一个数。

    unit 是跟在数旁边的货币符号或单位词，照原样写，没有就是 None。
    cautions 是读的时候要提醒的事。
    """

    value: Decimal
    unit: str | None = None
    cautions: tuple[Caution, ...] = ()


@dataclass(frozen=True)
class Unsure:
    """这个类是看着像数、但定不下是哪个数的文字，原因在 reason 里。"""

    reason: Doubt


@dataclass(frozen=True)
class NotANumber:
    """这个类是这个程序不读的文字，它不是一个数。"""


Reading = Recognised | Unsure | NotANumber

# 全角的 ASCII 字符和两个货币符号，各自对应普通写法。
# 一个字符对一个字符，所以折叠后的位置和原文的位置一样。
# 这样单位才能照原样还给调用方。
# 若按 Unicode 的兼容规则折叠，带圈数字和上标数字也会变成普通数字。
# 没有人这样写金额。
_FOLDED = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_FOLDED.update({0xFFE5: 0xA5, 0xFFE1: 0xA3})

_CURRENCY_SIGNS = "$¥€£"

# 汉字：Unicode 叫「CJK 统一表意文字」的那一块，常用的字都在里面。
# 只有连着的这些字才会被切成已知的词。
# 不能因为「不是什么」就当成汉字。
# 假名、谚文、各种字母表的字母，都算字母那一边。
# 拉丁字母的数学体、上标、下标（它们也没有大写）也一样。
_FIRST_CHINESE_CHARACTER = "\u4e00"
_LAST_CHINESE_CHARACTER = "\u9fff"
# Unicode 放在别处的汉字：扩展区的生僻字，和为兼容留的副本。
# 切词时算不算汉字，不同的人划得不一样，所以这个程序不站队。
# 含有这种字的单位，只有整个是一个名字才认，不一块一块地认。
_NAMES_OF_OTHER_IDEOGRAPHS = ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")

# 量词：只说「这么多个」、不说一个值多少钱的词，每个都写了它不改数的理由。
# 加上 USDT 的各种叫法和币表里的名字，一共只有这些单位词。
# 这些词不用别人许可，程序就会照写还给调用方。
_COUNTERS: Mapping[str, str] = {
    "个": "the general counter: 0.5个 is half of one, whatever is counted",
    "個": "the same counter in its traditional form",
    "枚": "the counter for coins and other small flat things",
    "颗": "a counter for small round things, said of coins as well",
    "顆": "the same counter in its traditional form",
    "COIN": "the thing counted itself, one at a time",
    "COINS": "the plural of the same word",
    "TOKEN": "another word for the thing counted itself",
    "TOKENS": "the plural of the same word",
}

# 用中文写的量词。前面有「一」时，它们说的是「一个」（「一个」）。
# 这是它们唯一的清单，在一段话里找数和改一个新值时也用它。
# 所以在这里加一个量词，各处同时认得。
CHINESE_COUNTERS = tuple(word for word in _COUNTERS if not word.isascii())
# 「一共」里的「共」：它前面的「一」不是说出口的数。
ALTOGETHER = "共"
# 「万千百亿」后面紧跟（中间可有空格）的「一」或「1」，可能借下一位的单位。
# read_number 把「30万一」读成 301000。
# 要是它后面紧跟一个量词，同一个「一」也可能是说「一个」。
_BORROWED_ONE = re.compile(r"[万千百亿]\s*[一1]\s*")

# 数后面说「一个」时的开头词：「一股」「每个」，英文是 "per share"、"a coin"。
# "each" 自己就够了。
_PER_ONE_LEADS = ("一", "每", "per ", "a ")
_EACH = "each"


def is_per_one(text: str, extra_units: Iterable[str] = ()) -> bool:
    """这个函数回答：text 是不是只有数后面那个「一个」的说法，没有别的。

    形式是「一」或「每」后面跟一个量词，或英文的 "each"，或 "per"、"a" 后面跟一个量词。
    量词有这个文件自己的（_COUNTERS），和调用方传进来的（extra_units，如「股」"share"）。
    两头的空格、全角半角、大小写都不算。

    举例：「一股」「每个」" each"，传进「股」和 share 时的 "per share" → 答是。
    「一股左右」「一个一个」「一个转到冷钱包」「股」→ 答不是。

    为什么要它：「412.5美元一股」是成交价 412.5，再加上「一股」。
    read_number 不把「一股」当成数的一部分，这个函数把那条尾巴认出来。
    它不改任何数的读法。2026-11-28 由派活会话定。
    """
    said = text.strip().translate(_FOLDED).casefold()
    if said == _EACH:
        return True
    lead = next((lead for lead in _PER_ONE_LEADS if said.startswith(lead)), None)
    if lead is None:
        return False
    counters = {word.casefold() for word in (*_COUNTERS, *extra_units) if word}
    return said[len(lead) :].strip() in counters


@dataclass(frozen=True)
class PerOneReading:
    """这个类是把一段话某一头的「一个」去掉后，对剩下的那部分的一种读法。

    reading 是 read_number 读剩下部分的结果。
    start 和 end 是剩下部分在原文里的位置，两头的空格不算。
    举例：「412.5美元一股」→ 答 412.5，单位「美元」，位置从 0 到 7。
    """

    reading: Recognised
    start: int
    end: int


def per_one_readings(
    text: str, extra_units: Iterable[str] = (), counters: Iterable[str] = ()
) -> tuple[tuple[PerOneReading, ...], bool]:
    """这个函数把 text 开头或结尾的「一个」去掉，读剩下的，返回各种读法和有没有「一个」。

    开头或结尾是「一个」（is_per_one）时，剩下的用 read_number 读。
    读出的每个读法只留一次，值和单位都相同的算同一个，按切的先后排。
    只要有「一个」，第二个返回值就是 True，剩下的读不读得出来都一样。
    整段话本身不读，也不替调用方挑一个读法。

    举例（「股」当量词）：「一个65000」→ 答 65000，True。「412.5美元一股」→ 答 412.5 美元。
    「30万一个」→ 答 300000，整段按 301000 读的那个不看。
    「一个」「一个65000一个」→ 没有读法，True。「65000」「一BTC」→ 没有读法，False。

    只试两头几个字符处的切法，别处切不出「一个」，所以长话也读得快。
    为什么：成交价常说成「412.5美元一股」或「一个65000」。两头在这一处切，
    各个调用方读出来才一样。2026-11-28 由派活会话定。
    """
    units = tuple(extra_units)
    pieces = tuple(counters)
    found: list[PerOneReading] = []
    said = is_per_one(text, pieces)
    # 一个「一个」说法最多含几个非空格字符。
    counters_said = (len(word.casefold()) for word in (*_COUNTERS, *pieces) if word)
    longest_lead = max(len(lead.strip()) for lead in _PER_ONE_LEADS)
    longest = max(len(_EACH), longest_lead + max(counters_said, default=0))
    marks = [place for place, character in enumerate(text) if not character.isspace()]
    heads = {place + 1 for place in marks[:longest]}
    tails = set(marks[-longest:])
    for cut in sorted(cut for cut in heads | tails if 0 < cut < len(text)):
        tries = []
        if cut in heads:
            tries.append((text[:cut], cut, len(text)))
        if cut in tails:
            tries.append((text[cut:], 0, cut))
        for per_one, rest_start, rest_end in tries:
            if not is_per_one(per_one, pieces):
                continue
            said = True
            rest = text[rest_start:rest_end]
            start = rest_start + len(rest) - len(rest.lstrip())
            end = rest_start + len(rest.rstrip())
            if start >= end:
                continue
            reading = read_number(text[start:end], extra_units=units)
            if isinstance(reading, Recognised) and all(
                (one.reading.value, one.reading.unit) != (reading.value, reading.unit)
                for one in found
            ):
                found.append(PerOneReading(reading, start, end))
    return tuple(found), said


@dataclass(frozen=True)
class AmountReading:
    """这个类是一个数量读出来的结果：读法，和读的那个数在原文里的位置。

    start 和 end 覆盖整段话。成交价去掉了「一个」才读的，只覆盖剩下的部分。
    举例：成交价「一个65000」→ 答 65000，位置从 2 到 7。
    two_ways 说这个读法定不下来，是因为说法有两种读法（「30万一个」），不因为别的。
    read_number 对完全凑不成一个数的话（「千一个」）也给同样的 Doubt。
    """

    reading: Reading
    start: int
    end: int
    two_ways: bool = False


def read_amount(
    text: str,
    extra_units: tuple[str, ...] = (),
    counters: tuple[str, ...] = (),
    *,
    price: bool = False,
) -> AmountReading:
    """这个函数读一个单独输入或抄来的数量 text。price 为真表示它是成交价。

    各处读数量、成交价、成交金额、手续费，都走这一个函数。
    extra_units 交给 read_number。counters 是调用方说「一个」的词（「股」）。

    举例：成交价「一个65000」→ 答 65000。「412.5美元一股」→ 答 412.5 美元。「30万一」→ 答 301000。
    「30万一个」→ 两种读法都不取，因为它可能是 301000，也可能是 30 万一个。

    不是成交价的数量，整段按 read_number 读。成交价先试去掉两头的「一个」。
    只有一种读法，整段读不出或读出同一个值，就取那个值。
    读出不止一个值，或整段读出的值不一样，两种都不取。
    读不出但有「一个」，或整段就是「一个」，不是数。
    为什么：数有两种读法时，哪个格子也不替用户挑，所以只在这里写一遍。
    2026-11-29 产品负责人定。成交价的「一个」2026-11-28 定。
    代价：说「30万一个」的人会被再问一遍，不会记错。
    """
    # 成交价可能把量词当单位（「三千一股」），所以整段也带着量词读。
    # 这样两种读法才分得出来。
    whole = read_number(text, extra_units=(*extra_units, *counters) if price else extra_units)
    cut, said = per_one_readings(text, extra_units, counters) if price else ((), False)
    if _reads_two_ways(text, whole, cut, counters):
        return AmountReading(Unsure(Doubt.UNCLEAR_WORDING), 0, len(text), two_ways=True)
    if cut:
        one = cut[0]
        if isinstance(whole, Recognised):
            return AmountReading(one.reading, 0, len(text))
        return AmountReading(one.reading, one.start, one.end)
    if said and isinstance(whole, Recognised):
        return AmountReading(NotANumber(), 0, len(text))
    return AmountReading(whole, 0, len(text))


def _reads_two_ways(
    text: str, whole: Reading, cut: tuple[PerOneReading, ...], counters: tuple[str, ...]
) -> bool:
    """这个函数回答：text 是不是有两种读法。各种数量的这个判断只在这一处做。

    whole 是 read_number 读整段的结果。cut 是成交价去掉「一个」后的各种读法，别的数量没有。
    举例：「30万一个」（301000，或一个 300000）是。成交价「十一个」（11，或一个 10）是。
    「30万一」「三万一U」，以及不是成交价的「十一个」，都不是。
    """
    values = {one.reading.value for one in cut}
    if len(values) > 1:
        return True
    if not isinstance(whole, Recognised):
        return False
    if values and whole.value not in values:
        return True
    said = text.translate(_FOLDED).casefold()
    words = tuple(word.casefold() for word in (*CHINESE_COUNTERS, *counters) if word)
    return any(said[one.end() :].startswith(words) for one in _BORROWED_ONE.finditer(said))


# 中文里表示数的每一个字，只在这里列一次。这个集合是封闭的，新词出现也不往里加。
# 含有其中任何一个字的词，永远不是单位，不管程序在那个位置读不读得懂这个字。
# （半、几是同一类，在后面的「说法提示」里不管出现在哪都被挡掉。）
_NUMBER_WORDS = frozenset(
    # 零到亿的数字和位，程序读得懂的
    "零〇一二三四五六七八九十百千万亿"
    # 亿以上的位
    "兆京垓秭穰沟涧正载极"
    # 两、一对、三个、二十（两种写法）、三十（两种写法）、四十、两百、口语的「一」、小数点
    "两俩仨廿卄卅丗卌皕幺点"
    # 支票和合同用的大写，和它们的旧写法
    "壹贰叁肆伍陆柒捌玖拾佰仟陌阡弌弍弎壱弐貮"
    # 以上所有字的繁体，和日文的「兩」「穰」
    "萬億兩倆貳參叄参陸溝澗載極點幾両穣"
    # 写成零的圆圈，如「二○二六」
    "\N{WHITE CIRCLE}"
)

# 乘数，用 10 的几次方表示。字母只在紧跟最后一个数字时才算。
# 空字符串表示没有乘数。
_LETTER_MULTIPLIERS: Mapping[str, int] = {"k": 3, "w": 4}
_SCALE_WORDS: Mapping[str, int] = {
    "": 0,
    "千": 3,
    "万": 4,
    "十万": 5,
    "百万": 6,
    "千万": 7,
    "亿": 8,
    "十亿": 9,
    "百亿": 10,
    "千亿": 11,
    "万亿": 12,
}

# 口语里的数字字。
_SAID_DIGITS: Mapping[str, int] = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    **{str(digit): digit for digit in range(1, 10)},
}
_SMALL_UNITS: Mapping[str, int] = {"十": 1, "百": 2, "千": 3}
# 最后一个数字不带位时，借用的位。「两万三」的结尾是三千。
_UNIT_BELOW: Mapping[str, str] = {"百": "十", "千": "百", "万": "千", "亿": "千万"}

# 数字一律写成 0-9。因为「任意数字」的简写，也会匹配别种文字的数字。
_DIGIT = "一二两三四五六七八九1-9"
_SCALE = "十百千万亿"
_SAID = f"零{_DIGIT}{_SCALE}点"
# 这些正则里没有两段可选的空白紧挨着。
# 否则一长串空格会在两段之间用各种方式瓜分，匹配的时间会爆炸。
_SHAPE = re.compile(
    rf"\s*(?:(?P<sign>[{_CURRENCY_SIGNS}])\s*)?"
    rf"(?P<body>[0-9{_SAID}](?:[0-9.,\s{_SAID}]*[0-9{_SAID}])?)"
    r"(?P<letters>[A-Za-z]*)(?P<rest>.*)",
    re.DOTALL,
)
_SAID_WHOLE = re.compile(rf"[0-9零{_DIGIT}{_SCALE}]+")
_SAID_DECIMAL = re.compile(
    rf"(?P<whole>[零一二两三四五六七八九{_SCALE}]+)点"
    rf"(?P<fraction>[零一二三四五六七八九]+)(?P<scale>[{_SCALE}]*)"
)
_MISPLACED_TWO = re.compile(r"两(?![百千万亿])")
_SHORTENED = re.compile(rf"[百千万亿][{_DIGIT}]")
_COUNT = re.compile(r"[1-9][0-9]+")
_SECTION = re.compile(rf"(?:零?[{_DIGIT}][十百千]?)*")
_TERM = re.compile(rf"(零?)([{_DIGIT}])([十百千]?)")
_EXPONENT = re.compile(r"[0-9]\.?[eE][+-]?[0-9]")
_SPLIT_DIGITS = re.compile(r"[0-9.,]\s+[0-9.,]")
_DIGITS_THEN_SCALE = re.compile(rf"(?P<digits>[0-9][0-9.,]*)(?P<scale>[{_SCALE}]*)")
_PLAIN = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_GROUPED = re.compile(r"[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?")
_GROUP_LIKE_FRACTION = re.compile(r"[1-9][0-9]{0,2}\.[0-9]{3}")
_LEADING_ZERO = re.compile(r"0[0-9]")


# 说明这段话没指明一个精确数量的说法。
# 每个正则只在含有数字或数字字的文字上试。
_NUMBER_LIKE = re.compile(rf"[0-9零{_DIGIT}{_SCALE}半几]")
_IN_NUMBER = f"0-9零一二两三四五六七八九{_SCALE}"
# 带重音和不带重音的拉丁字母。提示词只有不是这些字母组成的更长词的一部分时才算。
_LATIN = r"a-z\u00c0-\u024f"
_VAGUE_WORDS = (
    "about|around|roughly|approx|approximately|nearly|almost|maybe|over|under|ish"
    "|or so|or more|or less|at most|at least"
)
_WORDING_HINTS: tuple[tuple[Doubt, re.Pattern[str]], ...] = (
    (
        Doubt.HALF_OR_SHARE,
        re.compile(
            rf"半|[%‰]|分之|部分|[{_IN_NUMBER}]\s*[成倍折层](?!交)|[0-9]\s*/\s*[0-9]"
            rf"|(?<![{_LATIN}])(?:half|percent|pct)(?![{_LATIN}])",
            re.IGNORECASE,
        ),
    ),
    (
        Doubt.RANGE,
        re.compile(
            rf"[{_IN_NUMBER}]\s*(?:[^\W\d_]{{1,8}}\s*)?"
            rf"(?:[到至~〜\-–—]|(?<![{_LATIN}])to(?![{_LATIN}]))"
            rf"\s*(?:[{_CURRENCY_SIGNS}]\s*)?[{_IN_NUMBER}]",
            re.IGNORECASE,
        ),
    ),
    (
        Doubt.APPROXIMATE,
        re.compile(
            r"大概|大约|约|差不多|左右|上下|多|来|余|几|些|近|不到|超过|至少|最多|起码|出头"
            r"|以上|以下|以内|[~〜≈±<>≤≥]|[0-9]\s*\+"
            rf"|(?<![{_LATIN}])(?:{_VAGUE_WORDS})(?![{_LATIN}])",
            re.IGNORECASE,
        ),
    ),
)


@dataclass(frozen=True)
class _Tail:
    """这个类是数后面跟的东西：字母乘数（10 的几次方）和单位。"""

    power: int
    unit: str | None


@dataclass(frozen=True)
class _Amount:
    """这个类是数本身说的：一个值，乘以 10 的 power 次方。"""

    value: Decimal
    power: int = 0
    cautions: tuple[Caution, ...] = ()


@dataclass(frozen=True)
class _Place:
    """这个类是用字说的数里的一个数字，或者一段写成阿拉伯数字的数。

    top 和 bottom 是它最高位、和最低的非零位，各是 10 的几次方。单个数字时两者一样。
    digits 是从最高位到最低位的那些数字。
    """

    digits: str
    top: int
    bottom: int
    after_zero: bool


def read_number(text: str, extra_units: Iterable[str] = ()) -> Reading:
    """这个函数把 text 读成一个数，读不成就说明为什么。

    举例：「六万五千」→ 答 65000。「两万三」→ 答 23000（最后的「三」借下一位，是三千）。
    「0.5个」→ 答 0.5，单位「个」。「5 BTC」→ 答 5，单位 BTC。「大概两万」→ 答 Unsure，是大概的数。
    「5 mBTC」→ 答 Unsure，单位不认得。

    extra_units 是调用方这一次另外许可的单位词，比如币表外的一个币名。
    整个单位或其中一块，必须和其中一个一样，不分大小写，每个字符都按普通写法。
    只收字母组成的词，或一个货币符号。
    程序自己当成数的一部分来读的词，也不收，就像没传一样。
    这样的词有含数字字的，和单独作为一个词的 "k"、"w"。

    什么时候出错：读不懂的话不抛错，返回 Unsure 或 NotANumber。
    extra_units 传成一个字符串而不是一组词，是调用方写错了，抛 TypeError。
    """
    if isinstance(extra_units, str):
        raise TypeError("pass the extra unit words as a collection, not as one string")
    allowed = frozenset(spoken_key(word) for word in extra_units if _may_be_allowed(word))
    folded = text.translate(_FOLDED)
    if _EXPONENT.search(folded):
        return NotANumber()
    reading = _strictly_read(folded, text, allowed)
    if reading is None:
        doubt = _wording_doubt(folded)
        return NotANumber() if doubt is None else Unsure(doubt)
    if isinstance(reading, Recognised) and reading.unit is not None:
        # 「多」「左右」这类词说的比「单位不认得」更多，所以先看说法。
        doubt = _wording_doubt(folded)
        if doubt is None and not _is_known_unit(reading.unit, allowed):
            doubt = Doubt.UNKNOWN_UNIT
        if doubt is not None:
            return Unsure(doubt)
    return reading


def write_number(value: Decimal) -> str:
    """这个函数把 value 写成账本要的数字文字：纯数字，没有指数、没有负号、前面没有多余的 0。

    小数点后的 0 照原样留着。
    举例：Decimal("65000") → 答 "65000"。Decimal("0.0100") → 答 "0.0100"。

    什么时候出错：value 不是有限的数、小于 0，或者位数超过账本上限，抛 ValueError。
    不会为了装下而舍入。这样的草稿会被 validation 拒掉，所以到这里是调用方写错了。
    """
    if not value.is_finite():
        raise ValueError(f"the ledger holds only finite numbers, not {value}")
    if value < 0:
        raise ValueError(f"the ledger holds no number below zero, such as {value}")
    if not fits_digit_limits(value):
        raise ValueError(f"{value} has more digits than the ledger holds")
    # Python 自己写小数时，小的数会改用指数，带符号的 0 也会带着符号写出来。
    return format(value.copy_abs(), "f")


def _may_be_allowed(name: str) -> bool:
    """这个函数回答：调用方写的 name，能不能当调用方许可的单位。

    它必须是单位能有的样子：一个货币符号，或换成普通字符后仍是字母的词。
    程序还不能把它当成数的一部分读。「5k」是五千，所以「5 k」不能是五个叫 k 的东西。
    含数字字的词永远不是单位。只是含这样的字母的名字（「kBONK」）和别的名字一样。
    """
    words = [_plain(word) for word in name.split()]
    if len(words) == 1 and words[0] in _CURRENCY_SIGNS:
        return True
    if not words or not all(word.isalpha() for word in words):
        return False
    if any(character in _NUMBER_WORDS for word in words for character in word):
        return False
    blocks = ("".join(run) for word in words for _, run in itertools.groupby(word, key=_is_chinese))
    return not any(block.lower() in _LETTER_MULTIPLIERS for block in blocks)


def _wording_doubt(folded: str) -> Doubt | None:
    """这个函数返回说法里第一个说明「没指明一个精确数量」的原因，没有就返回 None。

    会挡掉三类：范围（「8万到8万5」）、大概（「大概两万」「两万多」）、
    一半、占比或倍数（「半个」「30%」「三成」）。
    这些词表是一张网，不是语法：网漏掉的含糊话，会变成 NotANumber 或单位不认得，不会变成数。
    """
    if _NUMBER_LIKE.search(folded) is None:
        return None
    for doubt, pattern in _WORDING_HINTS:
        if pattern.search(folded):
            return doubt
    return None


def _strictly_read(folded: str, original: str, allowed: frozenset[str]) -> Reading | None:
    """这个函数读唯一认的那种形状：货币符号、数、乘数、单位。

    文字不是这个形状，返回 None。
    先按这个文件自己的规矩检查，再造小数。
    Python 的小数类型自己会收一些写法，这里故意拒绝。
    它们是指数、数字之间的下划线、正负号、NaN、Infinity，和别种文字的数字。
    """
    shape = _SHAPE.fullmatch(folded)
    if shape is None:
        return None
    tail = _tail(shape, original, allowed)
    if isinstance(tail, Doubt):
        return Unsure(tail)
    sign = original[shape.start("sign") : shape.end("sign")] if shape["sign"] else ""
    if tail is None or (sign and tail.unit):
        return None
    amount = _amount(shape["body"], tail.power)
    if amount is None:
        return None
    if isinstance(amount, Doubt):
        return Unsure(amount)
    value = _within_limits(amount)
    if isinstance(value, Doubt):
        return Unsure(value)
    return Recognised(value, sign or tail.unit, amount.cautions)


def _tail(shape: re.Match[str], original: str, allowed: frozenset[str]) -> _Tail | Doubt | None:
    """这个函数读数后面的乘数字母和单位。

    乘数字母是紧跟最后一个数字的 "k"（千）或 "w"（万）。字母 "m" 不当乘数，
    因为有人说它是百万，有人说它是千分之一（像 mBTC）。
    "k" 或 "w" 后面还有字母时，要看数后面的东西。
    只有它本身就是已知单位、而且不是「乘数加已知单位」，才算单位。
    举例：「50u」→ 五十个 u。「1ku」可能是一千个 u，是 Doubt。

    数后面跟的不是一个单位，返回 None。
    """
    letters = shape["letters"].lower()
    # 字母可能换了写法或别种字母表继续写（「5k」后面跟一个数学体的 u）。
    # 凡是字母又不是汉字的，都接在「k」开头的那个词后面。
    next_character = _plain(shape["rest"][:1])[:1]
    go_on = next_character.isalpha() and not _is_chinese(next_character)
    power = 0 if go_on else _LETTER_MULTIPLIERS.get(letters, 0)
    if not power and letters[:1] in _LETTER_MULTIPLIERS:
        # 「5ku」可能是五千个 u，也可能是五个叫 ku 的币。
        # 数字后面的东西，只有本身是已知单位、又不是「乘数加已知单位」时，才算单位。
        after_digits = shape.string[shape.start("letters") :].strip()
        is_unit_as_it_stands = _is_known_unit(after_digits, allowed)
        is_multiplier_and_unit = _is_known_unit(after_digits[1:].strip(), allowed)
        if is_multiplier_and_unit or not is_unit_as_it_stands:
            return Doubt.UNCLEAR_MULTIPLIER
    start = shape.end("letters") if power else shape.start("letters")
    unit = shape.string[start:].strip()
    if not unit:
        return _Tail(power, unit=None)
    if _is_unit(unit, allowed):
        return _Tail(power, unit=original[start:].strip())
    return None


def _is_unit(text: str, allowed: frozenset[str]) -> bool:
    """这个函数回答：text 是不是一个货币符号，或一两个短的字母词。

    数后面的东西必须有单位的形状：长度不超过账本允许的最长币符号。
    任何词都不能含数字字。多于两个词，只有合起来是一个已知或被许可的名字才算单位。
    """
    if len(text) > SYMBOL_MAX_LENGTH:
        return False
    if len(text) == 1 and text in _CURRENCY_SIGNS:
        return True
    words = text.split()
    letters = "".join(words)
    if not all(letter.isalpha() for letter in letters):
        return False
    # 不管写成哪种形式，数字字就是数字字。
    if any(letter in _NUMBER_WORDS for letter in _plain(letters)):
        return False
    return len(words) <= 2 or _is_known_word(text, allowed)


def _is_known_unit(unit: str, allowed: frozenset[str]) -> bool:
    """这个函数回答：unit 是不是程序认得、或调用方许可的单位。

    认得的情况有两种。整个是一个已知名字（可以有几个词，如 "Bitcoin Cash"）。
    或者它切成的每一块都是已知词。切法：先按空白切，每个词换成普通字符，
    再在汉字和别的字符交界处切（「个BTC」是「个」和 BTC）。
    汉字块按已知词一个接一个、不剩字地再切（「个比特币」是「个」和「比特币」）。
    别的块不切，必须是同一类字母，不管它里面是什么。
    含有上面那块以外的汉字的单位，不一块一块地判，只有整个是一个名字才认。

    为什么这样一条规矩：不另存「会改变数的词」的清单。
    「5 mBTC」「100 ksats」「3个w」「2 thousands」都因为有一块不认得而被挡掉，和「三天」一样。
    """
    if len(unit) > SYMBOL_MAX_LENGTH:
        # 最先问这个：下面的事都不对任意长的文字做。
        return False
    words = [_plain(word) for word in unit.split()]
    if len(words) == 1 and words[0] in _CURRENCY_SIGNS:
        return _is_known_word(words[0], allowed)
    # 换成普通字符后，每个词还得是字母词。
    # 有些字符会拆成空白加标点，没写出来的空白不能把一个词切成两半。
    if not words or not all(word.isalpha() for word in words):
        return False
    blocks = [
        (is_chinese, "".join(run))
        for word in unit.split()
        for is_chinese, run in itertools.groupby(word, key=_is_chinese)
    ]
    if not all(is_chinese or _is_in_one_kind_of_letters(block) for is_chinese, block in blocks):
        return False
    if _is_known_word(" ".join(words), allowed):
        return True
    if any(map(_is_ideograph_kept_elsewhere, unit)):
        return False
    return all(
        _is_run_of_known_words(block, allowed) if is_chinese else _is_known_word(block, allowed)
        for is_chinese, block in blocks
    )


def _is_in_one_kind_of_letters(block: str) -> bool:
    """这个函数回答：block 里的字母是不是要么都有大写，要么都没有。

    一个词用同一类字母写。
    普通字母里夹着上标或数学体的字母（「BT」加一个上标的「C」），是两种写法连在一起。
    它不是已知词，不管这一块是单位的一部分还是整个单位。
    """
    return len({letter.lower() != letter.upper() for letter in block}) == 1


def _is_run_of_known_words(run: str, allowed: frozenset[str]) -> bool:
    """这个函数回答：run 能不能切成已知的词，一个字也不剩。"""
    # 一排已知词从开头起，可以在这些位置结束。
    # 词不会比一个单位的上限更长，所以每个位置只往回看固定一段。
    # 这样工作量只和这一串的长度成正比。
    ends = {0}
    for end in range(1, len(run) + 1):
        starts = range(max(0, end - SYMBOL_MAX_LENGTH), end)
        if any(start in ends and _is_known_word(run[start:end], allowed) for start in starts):
            ends.add(end)
    return len(run) in ends


def _is_known_word(text: str, allowed: frozenset[str]) -> bool:
    """这个函数回答：text 是不是 USDT 的叫法、币表里的名字、量词，或者被许可的词。

    一个名字可以有几个词，词之间的空白宽窄不限。
    """
    word = spoken_key(text)
    if word in _COUNTERS or word in allowed or means_usdt(text):
        return True
    return BUILT_IN_TABLE.find(text) is not None


def _is_chinese(character: str) -> bool:
    """这个函数回答：character 是不是上面列出的那一块里的汉字。"""
    return _FIRST_CHINESE_CHARACTER <= character <= _LAST_CHINESE_CHARACTER


def _is_ideograph_kept_elsewhere(character: str) -> bool:
    """这个函数按 Unicode 名字回答：character 是不是那一块以外的汉字。"""
    return not _is_chinese(character) and unicodedata.name(character, "").startswith(
        _NAMES_OF_OTHER_IDEOGRAPHS
    )


def _plain(text: str) -> str:
    """这个函数把 text 每个字符换成普通写法，查名字时就是这样查的。

    全角、上标、下标、数学体的字母，变成它们代表的普通字母。
    兼容区的汉字，变成它是副本的那个字。
    """
    return unicodedata.normalize("NFKC", text)


def _amount(body: str, letter_power: int) -> _Amount | Doubt | None:
    """这个函数读数本身的值，其实不是数就返回 None。

    阿拉伯数字后面可以跟乘数。
    乘数是紧跟的 "k"（千）、"w"（万），或这些词：
    千、万、十万、百万、千万、亿、十亿、百亿、千亿、万亿。
    字母和词一起出现，乘数不明确，就是 Doubt。
    """
    if _SPLIT_DIGITS.search(body):
        return Doubt.AMBIGUOUS_SEPARATOR
    numeral = "".join(body.split())
    written = _DIGITS_THEN_SCALE.fullmatch(numeral)
    if written is not None and written["scale"] in _SCALE_WORDS:
        if letter_power and written["scale"]:
            return Doubt.UNCLEAR_MULTIPLIER
        return _written(written["digits"], _SCALE_WORDS[written["scale"]] + letter_power)
    if letter_power:
        return Doubt.UNCLEAR_MULTIPLIER
    return _said(numeral) or Doubt.UNCLEAR_WORDING


def _written(digits: str, power: int) -> _Amount | Doubt | None:
    """这个函数读带小数点和逗号的数字，乘以 10 的 power 次方。

    逗号只在严格的形式下算千分位：一到三位，后面是整三位一组。
    别的逗号、小数点、空白混在数字之间，都是 Doubt，因为欧洲很多地方逗号是小数点。
    小数点后正好三位数，读成小数点，但带一条提醒：它可能是想分千位。
    举例：「1,234.5」→ 答 1234.5。「1.234」→ 答 1.234，带提醒。「12,34」→ 答 Doubt。
    数字不是数（比如 0 开头的代码或钟点）返回 None。
    """
    if _PLAIN.fullmatch(digits):
        if _GROUP_LIKE_FRACTION.fullmatch(digits):
            caution = Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR
            return _Amount(Decimal(digits), power, (caution,))
        return _Amount(Decimal(digits), power)
    if _GROUPED.fullmatch(digits):
        return _Amount(Decimal(digits.replace(",", "")), power)
    if _LEADING_ZERO.match(digits):
        # 没有人把数量写成前面带 0 的样子，这是一个代码或钟点。
        return None
    return Doubt.AMBIGUOUS_SEPARATOR


def _said(numeral: str) -> _Amount | Doubt | None:
    """这个函数读用汉字数说的数，凑不成唯一读法就返回 None。

    举例：「九万四千九」→ 答 94900。「零点五」→ 答 0.5。「两三千」→ 答 None（两个数字挨着）。
    """
    decimal = _SAID_DECIMAL.fullmatch(numeral)
    if decimal is None:
        whole = _said_whole(numeral)
        return whole if whole is None or isinstance(whole, Doubt) else _Amount(Decimal(whole))
    if decimal["scale"] not in _SCALE_WORDS or _is_shortened(decimal["whole"]):
        return None
    whole = _said_whole(decimal["whole"])
    if whole is None or isinstance(whole, Doubt):
        return whole
    fraction = "".join(str(_SAID_DIGITS[digit]) for digit in decimal["fraction"])
    return _Amount(Decimal(f"{whole}.{fraction}"), _SCALE_WORDS[decimal["scale"]])


def _said_whole(numeral: str) -> int | Doubt | None:
    """这个函数读 numeral 说的整数，没有唯一读法就返回 None。

    口语的两个习惯会读：最后一个数字不带位，借上一位的下一位。
    「两万三」是 23000，「三千五」是 3500。
    「十」「零」后面它是普通数字：「二十三」是 23，「两千零五」是 2005。
    「两」在百、千、万、亿前面或单独说时，是 2。
    借位的短写法接在百万、千亿这类以百或千起头的位后面，是 Doubt。
    举例：「一百万五」可能是五千，也可能是五十万，所以不读。
    """
    if numeral == "零":
        return 0
    if _SAID_WHOLE.fullmatch(numeral) is None:
        return None
    if numeral != "两" and _MISPLACED_TWO.search(numeral):
        return None
    places = _all_places(_spelled_out(numeral))
    if places is None or not _reads_one_way(places):
        return None
    if _is_shortened(numeral) and places[-2].bottom - places[-1].top > 2:
        # 「一百万五」可能结尾是五千，也可能是五十万。
        return None
    if places[0].top - places[-1].bottom >= MAX_SIGNIFICANT_DIGITS:
        # 各位一个在一个下面，所以数的最高位在第一个，最低位在最后一个。
        # 这里不把它们加起来：几千位的数算起来太久，
        # 而且 Python 不肯把超过几千位的数转成整数。
        return Doubt.TOO_MANY_DIGITS
    whole: int = sum(int(place.digits) * 10**place.bottom for place in places)
    return whole


def _all_places(numeral: str) -> list[_Place] | None:
    """这个函数把 numeral 的每个数字放到它的位上，有一节读不了就返回 None。

    阿拉伯数字可以代替汉字数：「9万4」是 94000，「12万3」是 123000。
    单个数字和对应的汉字一样。几个数字连着，是填满一节四位的数（「9万4900」「1亿5000万」）。
    """
    sections = _sections(numeral)
    if sections is None:
        return None
    places: list[_Place] = []
    for words, base in sections:
        if _COUNT.fullmatch(words):
            places.append(_counted(words, base))
        elif _SECTION.fullmatch(words):
            places.extend(_places(words, base))
        else:
            return None
    return places


def _is_shortened(numeral: str) -> bool:
    """这个函数回答：numeral 是不是以一个借位的数字结尾，像「两万三」那样。"""
    return _SHORTENED.fullmatch(numeral[-2:]) is not None


def _spelled_out(numeral: str) -> str:
    """这个函数把口语里省掉的两样东西补回 numeral。

    开头的「十」补上「一」，借位的结尾补上它的位。
    举例：「十五」→ 答「一十五」。「两万三」→ 答「两万三千」。
    """
    if numeral.startswith("十"):
        numeral = "一" + numeral
    if _is_shortened(numeral):
        numeral += _UNIT_BELOW[numeral[-2]]
    return numeral


def _sections(numeral: str) -> list[tuple[str, int]] | None:
    """这个函数在「亿」和「万」处把 numeral 切成每一节四位的字。

    每一节带着它最低位的 10 的次方。
    某个位前面没有数可数，返回 None。同一个位说了两次，留在一节里面，没有东西能读它。
    """
    high, yi, low = numeral.partition("亿")
    if yi and not high:
        return None
    sections: list[tuple[str, int]] = []
    for words, base in [(high, 8), (low, 0)] if yi else [(numeral, 0)]:
        upper, wan, lower = words.partition("万")
        if wan and not upper:
            return None
        sections.extend([(upper, base + 4), (lower, base)] if wan else [(words, base)])
    return sections


def _places(words: str, base: int) -> list[_Place]:
    """这个函数把一节里的数字，每个放到它的位（十、百、千）给它的位置上。"""
    places: list[_Place] = []
    for zero, digit, unit in _TERM.findall(words):
        rank = base + _SMALL_UNITS.get(unit, 0)
        places.append(_Place(str(_SAID_DIGITS[digit]), rank, rank, after_zero=bool(zero)))
    return places


def _counted(count: str, base: int) -> _Place:
    """这个函数把整节写成阿拉伯数字的数当成一个位，如「12万」里的 12、「9万4900」里的 4900。"""
    digits = count.rstrip("0")
    return _Place(
        digits,
        top=base + len(count) - 1,
        bottom=base + len(count) - len(digits),
        after_zero=False,
    )


def _reads_one_way(places: Sequence[_Place]) -> bool:
    """这个函数回答：这些数字是不是按规范说数的方式一个接一个。

    每个数字比前一个低一位。跳过了某位，要用「零」说出来。
    只有一节四位的空尾巴可以不说（「一百万五千」）。别的都有不止一种读法。
    没有这条规矩，「一亿五千」可能是 100005000，也可能是 150000000 的口语短写。
    """
    if not places or places[0].after_zero:
        return False
    for above, below in itertools.pairwise(places):
        if below.after_zero:
            if below.top >= above.bottom - 1:
                return False
        elif below.top not in (above.bottom - 1, 4 * (above.bottom // 4) - 1):
            return False
    return True


def _within_limits(amount: _Amount) -> Decimal | Doubt:
    """这个函数返回乘过乘数的值，前提是账本照原样装得下。

    小数位数或总位数超过账本的上限，就是 Doubt，绝不舍入或截断去凑。
    上限是对乘过乘数的数算的。
    """
    if significant_digits(amount.value) > MAX_SIGNIFICANT_DIGITS:
        # 乘法从不让数变短，在这里把最长的挡掉，下面的乘法才是精确的。
        return Doubt.TOO_MANY_DIGITS
    value = _scaled(amount.value, amount.power)
    if decimal_places(value) > MAX_DECIMAL_PLACES:
        return Doubt.TOO_MANY_DECIMAL_PLACES
    if significant_digits(value) > MAX_SIGNIFICANT_DIGITS:
        return Doubt.TOO_MANY_DIGITS
    return value


def _scaled(value: Decimal, power: int) -> Decimal:
    """这个函数返回 value 乘以 10 的 power 次方，去掉乘出来的小数点后多余的 0。

    没乘过的数原样还回，连 0 也不动，因为那是用户写的。
    举例：6.5 乘 10 的 4 次方 → 答 65000。
    """
    if power == 0:
        return value
    product = working_context().multiply(value, Decimal((0, (1,), power)))
    return without_ending_zeros(product)
