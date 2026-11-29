"""这个文件管一件事：一段话送给模型之前，先查它能不能送。

不能送的有三种：空的、太长的、里面有不是合法文字的字符。
太长的线是 16384 个字符，和账本存一笔买卖原话的上限一样，数法也和账本一样。
每一步送话给模型之前都问这同一个函数，所以各步说法不会不一样。

这个文件不管模型怎么读这段话，那是 extraction/screening.py 的事。
没有特别的决定。
"""

from __future__ import annotations

import enum

from ledger_hand.core.ledger_limits import RAW_TEXT_MAX_LENGTH, text_length, trim


class PassageProblem(enum.Enum):
    """这个类列出一段话没送给模型的三种原因。"""

    EMPTY = "the passage is empty"
    TOO_LONG = "the passage is longer than the ledger keeps as the original text"
    NOT_VALID_TEXT = "the passage holds a character that is not valid Unicode text"


def passage_problem(passage: str) -> PassageProblem | None:
    """这个函数说一段话为什么不能送给模型；能送就返回 None。

    举例：空字符串或只有空格 → 答 EMPTY。
    举例：16385 个字符的一段话 → 答 TOO_LONG。

    长度线是 16384 个字符，和账本存一笔买卖原话的上限相同。
    空和太长以外，再查有没有不是合法文字的字符，有就答 NOT_VALID_TEXT。
    """
    # 先按字符数数：字符数超了上限，按账本的数法也一定超，不用再量。
    if len(passage) > RAW_TEXT_MAX_LENGTH or text_length(passage) > RAW_TEXT_MAX_LENGTH:
        return PassageProblem.TOO_LONG
    if not trim(passage).strip():
        return PassageProblem.EMPTY
    try:
        passage.encode("utf-8")
    except UnicodeEncodeError:
        return PassageProblem.NOT_VALID_TEXT
    return None
