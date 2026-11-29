"""这个文件管一件事：把一条追问写成一句话，由模型措辞，跑偏了就换成程序的句子。

问什么由程序定，模型只管措辞。标签说明问的是哪一笔的哪一栏。
它永远由程序写，放在句子前面，所以句子跑偏也不会让人答错问题。
模型拿到事实和 persona 提示词（见 asking/prompts/bookkeeper.py），
回一个 {"question": "..."}，程序再检查这个回复。

这个文件不管问哪一栏、为什么问，那是 core/followup.py 的事。
程序自己的句子在 templates.py。
一个决定：同一条追问只问模型一次，不会再问第二次。
"""

from __future__ import annotations

import enum
import json
import re
from dataclasses import dataclass

from ledger_hand.asking.prompts.bookkeeper import BOOKKEEPER_PROMPT, BookkeeperPrompt
from ledger_hand.asking.templates import template_sentence
from ledger_hand.core.asset_words import AssetWord, cell_name, problem_words
from ledger_hand.core.coins import CoinTable
from ledger_hand.core.followup import AskCell, AskWhichCell, ConfirmCoin
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelParameters,
    ModelPort,
    ModelReply,
    ReplyRecord,
    Role,
)

# 够一个栏的朴素问句用，又短到一眼读得完。
MAX_SENTENCE_LENGTH = 240
# 回复比任何一条问句都长得多，就根本不去解析。
_MAX_REPLY_CHARACTERS = 10_000

_QUESTION_KEY = "question"
QUESTION_TABLE = {
    "type": "object",
    "properties": {_QUESTION_KEY: {"type": "string"}},
    "required": [_QUESTION_KEY],
    "additionalProperties": False,
}
_DIGITS = re.compile(r"\d+")
_LETTERS_AND_DIGITS = re.compile(r"[A-Za-z0-9]+")
_CHINESE = re.compile(r"[㐀-鿿]+")
_COIN_WORD = re.compile(r"\bcoins?\b", re.IGNORECASE)
_COIN_HANZI = "币"
_QUESTION_MARKS = "?？"
_ARTICLE = {AssetWord.SHARE: "a", AssetWord.COIN: "a", AssetWord.ASSET: "an"}


class Writer(enum.Enum):
    """句子是谁写的。"""

    MODEL = "the model"
    PROGRAM = "the program"


class Fallback(enum.Enum):
    """为什么用了程序自己的句子。"""

    MODEL_FAILED = "the model could not be asked"
    REPLY_UNREADABLE = "the model's reply was not the agreed shape"
    NOT_ONE_QUESTION = "the model did not write one plain question"
    ADDS_FACTS = "the model's sentence holds something that is not among the facts"
    WRONG_ASSET_WORD = "the model's sentence calls the asset by a word that does not fit it"


@dataclass(frozen=True)
class QuestionFacts:
    """这个类装着程序定好的事实，追问只许依据它们。

    trade 从 1 数起，一共 trades 笔。known 是已填的栏，写成（栏名，值）。
    quoted 是原话里说到这一栏的那几个字，没有就是 None。
    notes 是程序摆在问题旁边的提醒，choices 是供选的答案。
    word 是确认币时问到的那个词。
    money 是这笔买卖用哪种钱记价，会交给模型。
    问成交价或成交金额时，程序的句子里要点这个钱的名字。
    不知道是哪种钱时为空；用内置资产表时是 None，句子里写 USDT。
    asset 是账本自己的资产表怎么叫这笔的资产；内置表时是 None。
    """

    trade: int
    trades: int
    asked: AskCell | ConfirmCoin | AskWhichCell
    known: tuple[tuple[str, str], ...] = ()
    quoted: str | None = None
    notes: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()
    word: str | None = None
    money: str | None = None
    asset: AssetWord | None = None


@dataclass(frozen=True)
class WrittenQuestion:
    """一条写好的追问：标签、句子、谁写的、没用模型的原因、模型调用的记录。"""

    label: str
    sentence: str
    writer: Writer
    fallback: Fallback | None
    calls: tuple[ReplyRecord, ...]

    @property
    def text(self) -> str:
        """这个属性把标签和句子拼在一起，就是显示给用户的样子。"""
        return f"{self.label} {self.sentence}"


def label_of(facts: QuestionFacts) -> str:
    """这个函数用程序自己的话，说清这条追问问的是哪一笔的哪一栏。

    举例：两笔买卖里的第一笔，问成交价 → 答 "[Trade 1 of 2: price]"。
    """
    asked = facts.asked
    if isinstance(asked, AskWhichCell):
        about = " or ".join(cell.value for cell in asked.cells)
    elif isinstance(asked, ConfirmCoin):
        about = f"is {facts.word!r} a coin?"
    else:
        about = cell_name(asked.cell, ledger=facts.asset is not None)
    return f"[Trade {facts.trade} of {facts.trades}: {about}]"


def facts_text(facts: QuestionFacts) -> str:
    """这个函数把事实写成交给模型的文字，一行一条。"""
    asked = facts.asked
    ledger = facts.asset is not None
    lines = [f"Trade: {facts.trade} of {facts.trades}"]
    if isinstance(asked, AskWhichCell):
        named = ", ".join(cell_name(cell, ledger=ledger) for cell in asked.cells)
        lines.append(f"Ask: which one of {named} is wrong")
    elif isinstance(asked, ConfirmCoin):
        lines.append(f"Ask: whether {facts.word!r} is the symbol of a coin")
    else:
        lines.append(f"Ask for: the {cell_name(asked.cell, ledger=ledger)}")
    lines.append(f"Why: {problem_words(asked.because, ledger=ledger)}")
    if facts.asset is not None:
        lines.append(f"The asset traded is called: {_ARTICLE[facts.asset]} {facts.asset.value}")
    if facts.known:
        lines.append("Known: " + "; ".join(f"{name}: {value}" for name, value in facts.known))
    if facts.money:
        lines.append(f"Priced in: {facts.money}")
    if facts.quoted is not None:
        lines.append(f"The passage says: {facts.quoted!r}")
    lines.extend(f"Note: {note}" for note in facts.notes)
    lines.extend(f"Choice: {choice}" for choice in facts.choices)
    return "\n".join(lines)


def write_question(
    facts: QuestionFacts,
    model: ModelPort,
    coins: CoinTable,
    *,
    prompt: BookkeeperPrompt = BOOKKEEPER_PROMPT,
    parameters: ModelParameters | None = None,
    money_words: frozenset[str] = frozenset(),
) -> WrittenQuestion:
    """这个函数给 facts 写出追问：模型的句子能用就用，不能用就换程序的。

    换成程序自己的句子，有这几种原因（见 Fallback）：

    - 模型接口出了错：连不上、超时，或别的错。
    - 回复不是约定的样子，或者被截断了。
    - 句子不是一个朴素的问句：空的、多行的、超过 MAX_SENTENCE_LENGTH 的。
    - 句子的结尾不是问号，或者有不止一个问号。
    - 句子带进了事实里没有的数字、币或中文，或者没提过的货币。
    - 用账本自己的资产表时，句子用错资产词，比如把股票叫 coin。

    money_words 是句子不许自己带进来的货币词，写成查表用的样子。
    内置资产表不传这个。
    """
    label = label_of(facts)
    given = facts_text(facts)
    messages = (Message(Role.SYSTEM, prompt.instructions), Message(Role.USER, given))
    try:
        reply = model.chat(messages, reply_schema=QUESTION_TABLE, parameters=parameters)
    except ModelError:
        return _program_s(facts, label, Fallback.MODEL_FAILED, ())
    sentence = _sentence(reply)
    calls = (reply.record,)
    if sentence is None:
        return _program_s(facts, label, Fallback.REPLY_UNREADABLE, calls)
    if not _is_one_question(sentence):
        return _program_s(facts, label, Fallback.NOT_ONE_QUESTION, calls)
    if _adds_facts(sentence, given, coins) or _adds_money(sentence, given, money_words):
        return _program_s(facts, label, Fallback.ADDS_FACTS, calls)
    if _wrong_asset_word(sentence, facts.asset):
        return _program_s(facts, label, Fallback.WRONG_ASSET_WORD, calls)
    return WrittenQuestion(label, sentence, Writer.MODEL, None, calls)


def _program_s(
    facts: QuestionFacts, label: str, why: Fallback, calls: tuple[ReplyRecord, ...]
) -> WrittenQuestion:
    sentence = template_sentence(facts.asked, facts.word, facts.money, facts.asset)
    return WrittenQuestion(label, sentence, Writer.PROGRAM, why, calls)


def _sentence(reply: ModelReply) -> str | None:
    """这个函数取出回复里的句子并去掉首尾空白；回复不是约定的样子就返回 None。"""
    if reply.record.finish is FinishReason.LENGTH_LIMIT or len(reply.text) > _MAX_REPLY_CHARACTERS:
        return None
    try:
        parsed = json.loads(reply.text)
    except (ValueError, RecursionError):
        return None
    sentence = parsed.get(_QUESTION_KEY) if isinstance(parsed, dict) else None
    return sentence.strip() if isinstance(sentence, str) else None


def _is_one_question(sentence: str) -> bool:
    marks = sum(sentence.count(mark) for mark in _QUESTION_MARKS)
    return (
        bool(sentence)
        and "\n" not in sentence
        and "\r" not in sentence
        and len(sentence) <= MAX_SENTENCE_LENGTH
        and sentence[-1] in _QUESTION_MARKS
        and marks == 1
    )


def _adds_facts(sentence: str, given: str, coins: CoinTable) -> bool:
    """这个函数问句子里有没有事实里没有的数字、币或中文。"""
    folded = given.casefold()
    if any(run not in given for run in _DIGITS.findall(sentence)):
        return True
    if any(run not in given for run in _CHINESE.findall(sentence)):
        return True
    for word in _LETTERS_AND_DIGITS.findall(sentence):
        coin = coins.find(word)
        if coin is not None and word.casefold() not in folded and coin.symbol not in given:
            return True
    return False


def _adds_money(sentence: str, given: str, money_words: frozenset[str]) -> bool:
    """这个函数问句子里有没有一个完整的货币词，是事实没提过的。"""
    if not money_words:
        return False
    named = {word.upper() for word in _LETTERS_AND_DIGITS.findall(given)}
    return any(
        word.upper() in money_words and word.upper() not in named
        for word in _LETTERS_AND_DIGITS.findall(sentence)
    )


def _wrong_asset_word(sentence: str, asset: AssetWord | None) -> bool:
    """这个函数问账本的资产表下，句子有没有说「币」，或把不是币的叫 coin。"""
    if asset is None:
        return False
    if _COIN_HANZI in sentence:
        return True
    return asset is not AssetWord.COIN and _COIN_WORD.search(sentence) is not None
