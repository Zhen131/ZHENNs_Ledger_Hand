"""这个文件管一件事：读用户对追问的回答，先用规则读，读不懂才让模型抄一小段。

read_answer 交回 AnswerReading，结果是五种之一。
Filled 是给某个格子的值（None 表示清空）。Confirmed 是「这是不是币的符号」的是或否。
TwoTimes 是说的时间当天钟走过两遍，要用户选。Commanded 是跳过这笔或放弃整段话。
NotRead 是回答用不了，带着原因，同一个问题可以带上原因再问一遍。

顺序是：空回答不读，命令词先看，再整句用规则读。规则读不懂才让模型抄那一小段。
抄出的片段必须是回答的一部分，再交给同一套规则读。
这个文件不管整段话怎么抽取，那是 extractor.py 的事。它不读时钟，也不写任何东西。
一条决定：买卖用哪种钱计价，只用规则读，从不让模型抄。
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ledger_hand.core.assets import AssetTable, MoneyReading, UnknownAssets
from ledger_hand.core.coins import spoken_key
from ledger_hand.core.followup import AskCell, AskWhichCell, Cell, ConfirmCoin
from ledger_hand.core.ledger_limits import is_symbol
from ledger_hand.core.numbers import (
    Doubt,
    Recognised,
    Unsure,
    per_one_readings,
    read_amount,
    read_number,
)
from ledger_hand.core.timeparse import (
    Refusal,
    TimeRecognised,
    TwoCandidates,
    read_time,
)
from ledger_hand.core.trade import OccurredTime, Side
from ledger_hand.extraction.answer_table import (
    ANSWER_TABLE,
    AnswerPromptVersion,
    CopyProblem,
    CopyReplyUnreadable,
    Wanted,
    read_copy_reply,
)
from ledger_hand.extraction.answer_words import (
    ALL_WORDS,
    CANCEL_WORDS,
    CELL_WORDS,
    CONNECTING_WORDS,
    DONE_WORDS,
    EACH_WORDS,
    FEE_NAMED_NONE,
    FIRST_WORDS,
    LEADING_WORDS,
    NO_FEE_WORDS,
    NO_WORDS,
    NOT_SAID_WORDS,
    NOTHING_WORDS,
    REMOVE_WORDS,
    SECOND_WORDS,
    SIDE_WORDS,
    SKIP_WORDS,
    STATING_WORDS,
    THESE_WORD,
    TRADES_WORD,
    YES_WORDS,
    tidy,
)
from ledger_hand.extraction.extractor import DEFAULT_ASKS_AGAIN, MAX_ASKS_AGAIN
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss, ends_clause
from ledger_hand.extraction.passage_numbers import number_spans
from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.prompts.answer import ANSWER_PROMPT
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity
from ledger_hand.ports import (
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelPort,
    ReplyRecord,
    Role,
)

type CellValue = Side | str | Decimal | OccurredTime | None
type Asked = AskCell | ConfirmCoin | AskWhichCell

# 「去掉第 N 笔」里的 N 最大 1000，比一段话装得下的笔数多得多。
_MOST_TRADES = 1000


class Command(enum.Enum):
    """这个类列出代替回答说的两种命令。"""

    SKIP = "leave this trade out"
    CANCEL = "drop the whole passage"


class Confirmation(enum.Enum):
    """这个类是「是」或「否」。"""

    YES = "yes"
    NO = "no"


class AnswerProblem(enum.Enum):
    """这个类列出回答用不了的各种原因。"""

    NO_ANSWER = "no answer was received"
    NOT_UNDERSTOOD = "the answer could not be read as what was asked"
    NOT_IN_ANSWER = "the model picked out words that are not in the answer"
    NUMBER_UNSURE = "the number cannot be pinned to one value"
    UNIT_NOT_THE_COIN = "the quantity names a coin other than the trade's"
    UNIT_NAMES_SEVERAL = "the unit names more than one currency"
    TIME_REFUSED = "the time cannot be taken"
    NO_CELL_NAMED = "the answer does not name exactly one of the values asked about"
    MODEL_FAILED = "the model could not be asked to read the answer"
    MODEL_REPLY_UNREADABLE = "the model's reply about the answer could not be read"
    MONEY_NAMES_SEVERAL = "the word names more than one currency a trade may be priced in"
    ASSET_NOT_IN_LEDGER = "that asset is not in the ledger; add it there first"


@dataclass(frozen=True)
class Filled:
    """这个类是给 cell 的值，None 表示清空。unit 是和它一起说的货币词。"""

    cell: Cell
    value: CellValue
    unit: str | None = None


@dataclass(frozen=True)
class Confirmed:
    """这个类是对「这是不是币的符号」的回答：是或否。"""

    confirmation: Confirmation


@dataclass(frozen=True)
class TwoTimes:
    """这个类表示说的时间当天钟走过两遍，两个时刻都给，早的在前。"""

    earlier: OccurredTime
    later: OccurredTime


@dataclass(frozen=True)
class Commanded:
    """这个类表示用户说了命令，没有回答。"""

    command: Command


@dataclass(frozen=True)
class NotRead:
    """这个类表示回答用不了。cause 是 core 或模型接口给的具体原因。"""

    problem: AnswerProblem
    cause: Doubt | Refusal | ModelErrorKind | CopyProblem | None = None


Outcome = Filled | Confirmed | TwoTimes | Commanded | NotRead


@dataclass(frozen=True)
class AnswerReading:
    """这个类是读回答的结果：结果本身、模型抄出的那段（问过才有），和每次调用的记录。"""

    outcome: Outcome
    copied: str | None
    calls: tuple[ReplyRecord, ...]


@dataclass(frozen=True)
class AnswerSetting:
    """这个类是读回答时要知道的条件。

    now 和 zone 是那段话的当前时刻和时区。assets 是资产表。
    coin 和 fee_coin 是草稿里这笔买卖的币和手续费的币，数后面可以带它们当单位。
    candidates 是问时间时给用户挑的两个时刻。
    """

    now: datetime
    zone: str
    assets: AssetTable
    coin: str | None = None
    fee_coin: str | None = None
    candidates: tuple[OccurredTime, ...] = ()

    @property
    def coin_words(self) -> tuple[str, ...]:
        return tuple(word for word in (self.coin, self.fee_coin) if word is not None)

    @property
    def unit_words(self) -> tuple[str, ...]:
        """这个属性列出数后面可以带的单位词：币的词、资产表自己的词、钱的词。

        钱的词只有按账本的清单建的表才有，比如「欧元」；内置的表没有。
        """
        return (*self.coin_words, *self.assets.extra_units, *self.assets.money_units)


type _Read = Callable[[str], Outcome | None]
type _Find = Callable[[Passage, str], Piece | PieceMiss]


@dataclass(frozen=True)
class _Reader:
    """这个类说明一种回答怎么读。

    wanted 是要模型抄的东西，None 表示只用规则读。read 是规则。
    find 是怎么在回答里找模型抄出的片段。
    """

    wanted: Wanted | None
    read: _Read
    find: _Find


def _find_plain(passage: Passage, phrase: str) -> Piece | PieceMiss:
    return passage.find(phrase)


def read_answer(
    answer: str,
    asked: Asked,
    model: ModelPort,
    setting: AnswerSetting,
    *,
    prompt: AnswerPromptVersion = ANSWER_PROMPT,
    parameters: ModelParameters | None = None,
    asks_again: int = DEFAULT_ASKS_AGAIN,
) -> AnswerReading:
    """这个函数读 answer 对 asked 这个追问说了什么；读不了就说明原因。

    顺序：空回答不读也不问模型；命令词（跳过、放弃）先看；再整句用规则读。
    规则读数、时间、币和钱，也读买卖、是否、「没有手续费」和「原话没说」。
    规则读不懂，才让模型抄出回答里给出答案的那一小段，再用同一套规则读它。
    回答不合形状就再问，次数由 asks_again 定；模型接口出错，原因交回去。
    规则认得、但不能收的东西（拿不准的数、将来的时间），直接交回原因，不再往下读。

    什么时候出错：asks_again 不在 0 到上限之间，抛 ValueError。
    """
    if not 0 <= asks_again <= MAX_ASKS_AGAIN:
        raise ValueError(f"asks_again must be from 0 to {MAX_ASKS_AGAIN}")
    tidied = tidy(answer)
    if not tidied:
        return AnswerReading(NotRead(AnswerProblem.NO_ANSWER), None, ())
    command = _command(tidied)
    if command is not None:
        return AnswerReading(Commanded(command), None, ())
    reader = _which_cell(answer, asked, setting) if isinstance(asked, AskWhichCell) else None
    if isinstance(reader, Filled | NotRead):
        return AnswerReading(reader, None, ())
    if reader is None:
        reader = _reader(asked, setting)
        by_rule = reader.read(answer)
        if by_rule is not None:
            return AnswerReading(by_rule, None, ())
    if reader.wanted is None:
        return AnswerReading(NotRead(AnswerProblem.NOT_UNDERSTOOD), None, ())
    return _copied_by_model(answer, reader, reader.wanted, model, (prompt, parameters, asks_again))


def _command(tidied: str) -> Command | None:
    if tidied in SKIP_WORDS:
        return Command.SKIP
    if tidied in CANCEL_WORDS:
        return Command.CANCEL
    return None


# --- 每一种追问各有一个读法 -------------------------------------------------

_AMOUNT_WANTED = {
    Cell.QUANTITY: Wanted.QUANTITY,
    Cell.PRICE: Wanted.PRICE,
    Cell.TOTAL: Wanted.TOTAL,
    Cell.FEE: Wanted.FEE,
}


def _reader(asked: AskCell | ConfirmCoin, setting: AnswerSetting) -> _Reader:
    if isinstance(asked, ConfirmCoin):
        return _Reader(Wanted.YES_OR_NO, _read_confirmation, _find_plain)
    cell = asked.cell
    if cell in _AMOUNT_WANTED:
        return _amount_reader(cell, setting)
    if cell is Cell.SIDE:
        return _Reader(Wanted.SIDE, _read_side, _find_plain)
    if cell in (Cell.COIN, Cell.FEE_COIN):
        wanted = Wanted.COIN if cell is Cell.COIN else Wanted.FEE_COIN
        return _Reader(wanted, lambda text: _read_coin(text, cell, setting), _find_plain)
    if cell is Cell.QUOTE:
        return _Reader(None, lambda text: _read_quote(text, setting), _find_plain)
    if cell is Cell.OCCURRED:
        return _Reader(Wanted.TIME, lambda text: _read_time(text, setting), _find_plain)
    return _Reader(None, lambda text: _read_text(text, cell), _find_plain)


def _amount_reader(cell: Cell, setting: AnswerSetting) -> _Reader:
    units = setting.unit_words
    return _Reader(
        _AMOUNT_WANTED[cell],
        lambda text: _read_amount(text, cell, setting),
        lambda passage, phrase: passage.find_number(phrase, units),
    )


def _read_side(text: str) -> Outcome | None:
    side = SIDE_WORDS.get(tidy(text))
    return None if side is None else Filled(Cell.SIDE, side)


def _read_confirmation(text: str) -> Outcome | None:
    tidied = tidy(text)
    if tidied in YES_WORDS:
        return Confirmed(Confirmation.YES)
    if tidied in NO_WORDS:
        return Confirmed(Confirmation.NO)
    return None


def _read_coin(text: str, cell: Cell, setting: AnswerSetting) -> Outcome | None:
    known = setting.assets.find(text)
    if known is not None:
        return Filled(cell, known.symbol)
    money = setting.assets.money(text)
    if money.reading is MoneyReading.ONE:
        return Filled(cell, money.code)
    key = spoken_key(text)
    if money.reading in (MoneyReading.SEVERAL, MoneyReading.VAGUE):
        # 当作买卖的币时，不管是哪种钱都会被拒绝；当作手续费的币时，要用户再说一遍。
        if cell is Cell.COIN:
            return Filled(cell, key)
        return NotRead(AnswerProblem.MONEY_NAMES_SEVERAL)
    if not is_symbol(key):
        return None
    if setting.assets.unknown is UnknownAssets.REFUSE:
        # 只收资产表里有的资产，追问留着不撤。
        return NotRead(AnswerProblem.ASSET_NOT_IN_LEDGER)
    return Filled(cell, key)


def _read_quote(text: str, setting: AnswerSetting) -> Outcome | None:
    """这个函数按资产表读一笔买卖是用哪种钱计价的。

    表里不用来计价的钱，都照用户说的写进草稿。
    账本里没有的钱也一样，比如账本没有欧元时说「欧元」。
    让检查草稿的那一步去说这笔记不了。
    含糊的词（「美金」「刀」）不收，同一个问题再问一遍。
    """
    assets = setting.assets
    money = assets.money(text)
    if money.reading is MoneyReading.ONE:
        return Filled(Cell.QUOTE, money.code)
    if money.reading in (MoneyReading.SEVERAL, MoneyReading.VAGUE):
        return NotRead(AnswerProblem.MONEY_NAMES_SEVERAL)
    if money.reading is MoneyReading.CANNOT_PRICE or assets.missing_money(text) is not None:
        return Filled(Cell.QUOTE, text.strip())
    return None


def _read_text(text: str, cell: Cell) -> Outcome:
    if tidy(text) in NOTHING_WORDS:
        return Filled(cell, None)
    return Filled(cell, text.strip())


def _read_amount(text: str, cell: Cell, setting: AnswerSetting) -> Outcome | None:
    if cell is Cell.FEE and tidy(text) in NO_FEE_WORDS:
        return Filled(Cell.FEE, Decimal(0))
    counters = tuple(setting.assets.extra_units)
    price = cell is Cell.PRICE
    reading = read_amount(text, setting.unit_words, counters, price=price).reading
    if isinstance(reading, Unsure):
        return NotRead(AnswerProblem.NUMBER_UNSURE, reading.reason)
    if not isinstance(reading, Recognised):
        return None
    if reading.unit is None:
        return Filled(cell, reading.value)
    named = currencies_in_unit(reading.unit, setting.assets, setting.coin_words)
    if cell is Cell.QUANTITY:
        coin = None if setting.coin is None else word_identity(setting.coin, setting.assets)
        if any(word.identity != coin for word in named):
            return NotRead(AnswerProblem.UNIT_NOT_THE_COIN)
        return Filled(cell, reading.value)
    if len(named) > 1:
        return NotRead(AnswerProblem.UNIT_NAMES_SEVERAL)
    return Filled(cell, reading.value, named[0].text if named else None)


def _read_time(text: str, setting: AnswerSetting) -> Outcome | None:
    if len(setting.candidates) == 2:
        chosen = tidy(text)
        if chosen in FIRST_WORDS:
            return Filled(Cell.OCCURRED, setting.candidates[0])
        if chosen in SECOND_WORDS:
            return Filled(Cell.OCCURRED, setting.candidates[1])
    reading = read_time(text, setting.now, setting.zone)
    if isinstance(reading, TimeRecognised):
        return Filled(Cell.OCCURRED, reading.time)
    if isinstance(reading, TwoCandidates):
        return TwoTimes(reading.earlier, reading.later)
    if reading.reason is Refusal.UNKNOWN_WORDING:
        return None
    return NotRead(AnswerProblem.TIME_REFUSED, reading.reason)


# --- 好几个格子里哪一个有错 -------------------------------------------------


def _which_cell(answer: str, asked: AskWhichCell, setting: AnswerSetting) -> Outcome | _Reader:
    tidied = tidy(answer)
    named = _named_cell(tidied, asked.cells)
    if named is None:
        return NotRead(AnswerProblem.NO_CELL_NAMED)
    cell, rest = named
    if any(words in tidied for words in NOT_SAID_WORDS):
        return Filled(cell, None)
    by_rule = _read_amount(_value_part(rest), cell, setting)
    return by_rule if by_rule is not None else _amount_reader(cell, setting)


def _named_cell(tidied: str, cells: tuple[Cell, ...]) -> tuple[Cell, str] | None:
    """这个函数找出回答点名的那一个格子，和名字后面跟的话；不是正好一个就返回 None。

    回答从左往右读，每处取最长的名字。
    举例：「总价」算成交金额，不会同时算成成交价。
    """
    names = sorted(
        ((word, cell) for cell, words in CELL_WORDS.items() for word in words),
        key=lambda pair: -len(pair[0]),
    )
    found: list[tuple[Cell, int]] = []
    place = 0
    while place < len(tidied):
        match = next(((w, c) for w, c in names if tidied.startswith(w, place)), None)
        if match is None:
            place += 1
            continue
        found.append((match[1], place + len(match[0])))
        place += len(match[0])
    asked = [(cell, end) for cell, end in found if cell in cells]
    if len({cell for cell, _ in asked}) != 1:
        return None
    cell, end = asked[0]
    return cell, tidied[end:]


def _value_part(rest: str, joining: tuple[str, ...] = CONNECTING_WORDS) -> str:
    """这个函数去掉格子名后面那个连接词（"is"、"是"），留下后面的值。
    不指定 joining 时，所有连接词都去。"""
    text = rest.strip().lstrip(",:=").strip()
    for word in sorted(joining, key=len, reverse=True):
        if text.startswith(word):
            return text[len(word) :].strip()
    return text


# --- 原话里说的「没有手续费」 ---------------------------------------------

# 表示问句结束的符号。一句话在哪结束，由 passage.ends_clause 这条规矩定。
_QUESTION_MARKS = frozenset("？?")


def says_no_fee(text: str) -> bool:
    """这个函数查 text（原话里的一小句，或模型抄的那句）是不是在说没有手续费。

    整句都要说这件事，先去掉一个接上一句的词（LEADING_WORDS）。
    算数的说法有三种。一是直接说「没有手续费」"no fee"。
    二是「手续费」在前，接说明数值的词，再接「没有」或 0（「手续费是零」）。
    三是 0 在前，手续费在后（「0 手续费」）。0 不能带单位，「手续费是0 USD」不算。
    单独一个「没有」不算，问句不算，只是含着这几个字的句子（「没有手续费发票」）不算。
    带纠正口气的也不算，比如「手续费应该是没有」"fee should be none"。

    为什么：以前「没有手续费」只有在回答里才读成 0，原话里的会被追问或留空。
    2026-11-28 产品负责人定：说了没有手续费，就是手续费 0，并打标记。
    「手续费是零」到 2026-11-29 才改成这样读。
    纠正口气的留给回答：原话说的是已发生的事，「应该是没有」是猜的，猜的留空。
    """
    said = _without_leading(tidy(text))
    if said.endswith("?"):
        return False
    if said in FEE_NAMED_NONE:
        return True
    for name in CELL_WORDS[Cell.FEE]:
        if said.startswith(name):
            value = _value_part(said[len(name) :], STATING_WORDS)
            return value in NO_FEE_WORDS or _reads_as_zero(value)
        if said.endswith(name):
            return _reads_as_zero(said[: -len(name)])
    return False


def _reads_as_zero(text: str) -> bool:
    """这个函数查 text 是不是读成不带单位的数 0：「零」「0」「0.0」是，「0 USD」不是。"""
    reading = read_number(text)
    return isinstance(reading, Recognised) and reading.value == 0 and reading.unit is None


class AllTrades(enum.Enum):
    """这个类表示一句话说的是这段话里每一笔买卖，不管有几笔，比如「都没有手续费」。"""

    EVERY = "every"


def fees_none_for(text: str) -> int | AllTrades | None:
    """这个函数查 text 说了几笔买卖没有手续费：每一笔、一个笔数，或者不是这个意思就返回 None。

    整句先去掉接上一句的词。里面要有「都」「全都」这类词（ALL_WORDS），
    后面紧接着是「没有手续费」，前面只能是下面三种。
    什么都没有（「都没有手续费」，每笔）。「每笔」或「每一笔」（每笔）。
    2 以上的笔数加「笔」，前面可有可无「这」。
    举例：「两笔都没有手续费」→ 答 2。「这三笔全都无手续费」→ 答 3。
    别的都不算，比如「前两笔都没有手续费」「一笔都没有手续费」。问句也不算。

    为什么要交回笔数：原话切成的笔数，可能和用户数的不一样。
    那样就不知道这句话说的是哪几笔了（2026-11-29）。
    """
    said = _without_leading(tidy(text))
    for word in ALL_WORDS:
        before, found, after = said.partition(word)
        if found and after in FEE_NAMED_NONE:
            return _trades_counted(before)
    return None


def _trades_counted(words: str) -> int | AllTrades | None:
    """这个函数把「都」前面的 words 数成笔数：空或「每笔」是每一笔，「这两笔」是 2。"""
    if not words:
        return AllTrades.EVERY
    counted = words.removeprefix(THESE_WORD)
    if not counted.endswith(TRADES_WORD):
        return None
    counted = counted.removesuffix(TRADES_WORD)
    if counted in EACH_WORDS:
        return AllTrades.EVERY
    number = _whole_number(counted)
    return number if number is not None and number >= 2 else None


def _whole_number(text: str) -> int | None:
    """这个函数把 text 读成不带单位的整数（「2」「两」）；不是整数（「2.5」）就返回 None。"""
    reading = read_number(text)
    if not isinstance(reading, Recognised) or reading.unit is not None:
        return None
    value = reading.value
    return int(value) if value == value.to_integral_value() else None


def last_clause(passage: str) -> str | None:
    """这个函数取 passage 里最后一个不是空白的小句，照原文；是问句就返回 None。

    小句按逗号、句号、分号、叹号、问号、顿号和换行切开，全角半角都算。
    数字里面的点和逗号不切（"412.5"、"2,650"）。
    交回的小句去掉两头的空格，连接词留着。
    举例："…412.5美元一股，然后没有手续费。" → 答 "然后没有手续费"。
    举例："…，没有手续费？" → 答 None。
    """
    clauses = _clauses(passage)
    if not clauses:
        return None
    start, end, ending = clauses[-1]
    if ending in _QUESTION_MARKS:
        return None
    return passage[start:end].strip()


def said_right_after(passage: str, figures: Iterable[Decimal], units: tuple[str, ...] = ()) -> bool:
    """这个函数查最后一小句前面那一小句，是不是以 figures 里的某个数收尾。

    前一小句要含有某个数在原话里第一次写的位置。
    这个数是这笔买卖的数量、成交价或成交金额，照用户写的。
    从那里到这一小句末尾，要能用读格子数字的同一套办法读成这个数，单位词用 units。
    所以数后面只能跟它自己的单位、钱、资产或量词，再多一个「一股」「一个」"each"。
    没有前一小句，就答否。
    举例：「…买了0.1个ETH，价格2600 USDT，没有手续费」，数是 0.1 和 2600
    → 答是，因为「2600 USDT」读成 2600。
    举例：「…价格2600 USDT转到冷钱包，没有手续费」→ 答否，因为「2600 USDT转到冷钱包」读不成数。

    为什么：紧跟在转账后面说的「没有手续费」，说的是转账，不是这笔买卖。
    中间有没有逗号都一样。2026-11-28 的复审发现两种写法都被填成了 0。
    看前一句怎么收尾就能分开，不用列动词清单，也不用列后面能跟的词。
    """
    clauses = _clauses(passage)
    if len(clauses) < 2:
        return False
    start, end, _ = clauses[-2]
    end = len(passage[:end].rstrip())
    first = _first_written(passage)
    for figure in figures:
        place = first.get(figure)
        if place is None or not start <= place < end:
            continue
        if _ends_with(passage[place:end], figure, units):
            return True
    return False


def _ends_with(tail: str, figure: Decimal, units: tuple[str, ...]) -> bool:
    """这个函数查 tail（从一个数到它那一小句末尾）是不是读成 figure。
    数后面最多多一个「一股」，比如「412.5美元一股」"412.5 USD each"。

    先整段读；读不出再试 numbers.per_one_readings 给的各种读法，
    和成交价格子去掉「一股」的办法一样，units 也当量词用。
    """
    reading = read_number(tail.rstrip(), extra_units=units)
    if isinstance(reading, Recognised) and reading.value == figure:
        return True
    readings, _ = per_one_readings(tail, units, units)
    return any(one.reading.value == figure for one in readings)


def _clauses(passage: str) -> list[tuple[int, int, str]]:
    """这个函数列出 passage 里每个不是空白的小句：起止位置，和紧跟着的符号（句末是空）。"""
    found: list[tuple[int, int, str]] = []
    begun = 0
    for place, character in enumerate(passage):
        if not ends_clause(passage, place):
            continue
        if passage[begun:place].strip():
            found.append((begun, place, character))
        begun = place + 1
    if passage[begun:].strip():
        found.append((begun, len(passage), ""))
    return found


def _first_written(passage: str) -> dict[Decimal, int]:
    """这个函数列出 passage 里写的每个数的值，和它第一次写在哪个位置。"""
    first: dict[Decimal, int] = {}
    for start, end in number_spans(passage):
        reading = read_number(passage[start:end])
        if isinstance(reading, Recognised):
            first.setdefault(reading.value, start)
    return first


def _without_leading(tidied: str) -> str:
    """这个函数去掉 tidied 开头那个接上一句的词（"然后"、"and "），没有就原样返回。"""
    word = next((word for word in LEADING_WORDS if tidied.startswith(word)), None)
    return tidied if word is None else tidied[len(word) :].strip()


# --- 让模型抄出那一小段 -----------------------------------------------------


def _copied_by_model(
    answer: str,
    reader: _Reader,
    wanted: Wanted,
    model: ModelPort,
    how: tuple[AnswerPromptVersion, ModelParameters | None, int],
) -> AnswerReading:
    prompt, parameters, asks_again = how
    calls: list[ReplyRecord] = []
    problems: list[CopyProblem] = []
    for _ in range(asks_again + 1):
        last = problems[-1] if problems else None
        messages = _messages(prompt, wanted, answer, last)
        try:
            reply = model.chat(messages, reply_schema=ANSWER_TABLE, parameters=parameters)
        except ModelError as error:
            failed = NotRead(AnswerProblem.MODEL_FAILED, error.kind)
            return AnswerReading(failed, None, tuple(calls))
        calls.append(reply.record)
        phrase = read_copy_reply(reply)
        if not isinstance(phrase, CopyReplyUnreadable):
            return AnswerReading(_from_phrase(phrase, answer, reader), phrase, tuple(calls))
        problems.append(phrase.problem)
    unreadable = NotRead(AnswerProblem.MODEL_REPLY_UNREADABLE, problems[-1])
    return AnswerReading(unreadable, None, tuple(calls))


def _messages(
    prompt: AnswerPromptVersion, wanted: Wanted, answer: str, problem: CopyProblem | None
) -> tuple[Message, ...]:
    asked = f"Field: {prompt.fields[wanted]}\n\nAnswer:\n{answer}"
    messages = [Message(Role.SYSTEM, prompt.instructions), Message(Role.USER, asked)]
    if problem is not None:
        messages.append(Message(Role.USER, prompt.ask_again.replace(PROBLEM_MARK, problem.value)))
    return tuple(messages)


def _from_phrase(phrase: str, answer: str, reader: _Reader) -> Outcome:
    if not phrase.strip():
        return NotRead(AnswerProblem.NOT_UNDERSTOOD)
    found = reader.find(Passage(answer), phrase)
    if isinstance(found, PieceMiss):
        return NotRead(AnswerProblem.NOT_IN_ANSWER)
    by_rule = reader.read(found.text)
    return by_rule if by_rule is not None else NotRead(AnswerProblem.NOT_UNDERSTOOD)


# --- 每笔买卖都定下来之后 ---------------------------------------------------


class Review(enum.Enum):
    """这个类列出每笔买卖都定下来之后，除了去掉一笔，还能说的两件事。"""

    DONE = "done: keep the records as they are"
    CANCEL = "drop the whole passage"


@dataclass(frozen=True)
class RemoveTrade:
    """这个类表示去掉标着 number 的那笔买卖，从 1 数起，算作跳过。"""

    number: int


def read_review_answer(answer: str) -> Review | RemoveTrade | NotRead:
    """这个函数读每笔买卖都定下来之后的回答，只用规则读，不问模型。

    答案是三种之一：完成（Review.DONE）、放弃整段话（Review.CANCEL）、
    去掉某一笔（RemoveTrade）。读不懂就交回 NotRead。
    """
    tidied = tidy(answer)
    if not tidied:
        return NotRead(AnswerProblem.NO_ANSWER)
    if tidied in DONE_WORDS:
        return Review.DONE
    if tidied in CANCEL_WORDS:
        return Review.CANCEL
    number = _removed(tidied)
    return RemoveTrade(number) if number is not None else NotRead(AnswerProblem.NOT_UNDERSTOOD)


def _removed(tidied: str) -> int | None:
    """这个函数取出 "remove 2" 或「去掉第 2 笔」里的笔号；不是这种说法就返回 None。"""
    word = next((word for word in REMOVE_WORDS if tidied.startswith(word)), None)
    if word is None:
        return None
    rest = tidied[len(word) :].strip()
    for prefix in ("trade", "#", "第"):
        rest = rest.removeprefix(prefix).strip()
    number = _whole_number(rest.removesuffix(TRADES_WORD).strip())
    return number if number is not None and 1 <= number <= _MOST_TRADES else None
