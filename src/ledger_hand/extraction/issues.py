"""这个文件管一件事：随草稿一起交回的问题清单，每一条问题长什么样。

抽取从不填自己没把握的格子。每个因故留空的格子、每个带提醒保留的值、
每个被丢掉的行，都是清单里的一条 Issue。
原话里没有哪笔买卖用上的数也算一条，因为它可能属于模型漏掉的那一笔。

一条问题说明几件事。它是哪一类，说的是哪份草稿的哪个格子。
相关的片段或单位照原样写什么，core 有没有给具体原因。
问用户什么、怎么问，是后面的事，这个文件只定形状。
没有特别的决定。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.core.numbers import Caution, Doubt
from ledger_hand.core.timeparse import Refusal, TimeCaution
from ledger_hand.core.trade import OccurredTime
from ledger_hand.extraction.reply_table import Field


class IssueKind(enum.Enum):
    """这个类列出问题的各种类别，值就是用话说出来的那句。"""

    NOT_IN_PASSAGE = "the model wrote a phrase that is not a piece of the passage; left empty"
    CUTS_A_NUMBER = "the model copied part of a longer number in the passage; left empty"
    NUMBER_UNSURE = "the phrase cannot be pinned to one number; left empty"
    NOT_A_NUMBER = "the phrase is not a number this program reads; left empty"
    NUMBER_CAUTION = "the number was read and kept, with a caution"
    TIME_REFUSED = "the phrase was not turned into a time; left empty"
    TWO_TIMES = "the clocks showed this time twice that day; left empty until one is chosen"
    TIME_CAUTION = "the time was read and kept, with a caution"
    UNIT_NOT_THE_COIN = "the quantity carries a unit that is not the trade's coin"
    UNIT_NOT_THE_PRICE_CURRENCY = (
        "the price or total carries a unit other than the pricing currency"
    )
    UNIT_NOT_THE_FEE_CURRENCY = "the fee carries a unit other than the currency of the fee"
    UNIT_NAMES_SEVERAL = "the unit names more than one currency, so it is not used"
    MONEY_NOT_CLEAR = (
        "a vague word for money stands where the trade names other money too; asked, not guessed"
    )
    EMPTY_ROW = "the model gave a row with every field empty; it was left out"
    SAME_AS_ANOTHER = "the model gave the same row twice; the passage may mention it only once"
    NUMBERS_LEFT_OVER = "numbers in the passage that no trade used; a trade may be missing"


type Cause = Doubt | Caution | Refusal | TimeCaution
"""The core's own reason, where it gave one."""


@dataclass(frozen=True, kw_only=True)
class Issue:
    """这个类是关于草稿的一条要看的问题。

    draft 是它说的那份草稿的位置，从 0 数起；说整段话或被丢掉的行就是 None。
    field 是它说的格子，没有就空。phrase 是照原样写的相关文字，
    要么是模型写的片段，要么是数后面带的单位。cause 是 core 给的原因。
    candidates 是时间可能的两个时刻。numbers 是没有买卖用上的数，照原话写。
    same_as 是重复的那一行所重复的前一份草稿的位置。
    """

    kind: IssueKind
    draft: int | None = None
    field: Field | None = None
    phrase: str | None = None
    cause: Cause | None = None
    candidates: tuple[OccurredTime, ...] = ()
    numbers: tuple[str, ...] = ()
    same_as: int | None = None
