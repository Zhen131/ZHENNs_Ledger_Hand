"""这个文件管一件事：买卖用另一种钱付时，追问「一个单位用资产自己的钱值多少」。

例子：「花了128欧元买了2股KO，换汇费0.19欧元」，KO 用美元标价。
账本要两种钱之间的汇率，汇率要靠一股的美元价算，而这句话没说。
所以程序用自己的一句固定的话追问，模型不写其中任何一个字。

人的回答由程序读，不由模型读（read_said_price）：
- 「skip」或「cancel」和它们的别的说法，和每道追问一样。
- 一个大于 0 的数，旁边没写钱（69.5）：追问里已写明是哪种钱，就当是这个价。
- 一个数加资产自己的钱（69.5美元、69.5 USD）：同上。
- 数加含糊的词（69.5美金）、付款用的钱、别的钱（69.5 USDT）：重新追问并说清答了什么。
  因为 USDT 和美元从不互相代替。
- 别的回答：重新追问，说读不出来。

这个文件不管追问怎么排队，那是 questions 的事。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ledger_hand.asking.question_text import Writer
from ledger_hand.core.assets import AssetTable, MoneyReading
from ledger_hand.core.followup import AskSaidPrice
from ledger_hand.core.numbers import Recognised, read_amount
from ledger_hand.extraction.answer_phrase import Command
from ledger_hand.extraction.answer_words import CANCEL_WORDS, SKIP_WORDS, tidy
from ledger_hand.extraction.unit_currency import currencies_in_unit
from ledger_hand.flows.progress import Question
from ledger_hand.flows.questions import SKIP_OR_CANCEL

# 程序自己的那句话。测试找的关键词是「in {money}?」。
_SENTENCE = (
    "Trade {number} was paid in {paid}, but {asset} is priced in {money}. "
    "How much was one {unit} in {money}?"
)
_LABEL = "[Trade {number} of {of}: price in {money}]"
_ANSWER_NOTE = "Answer with the price of one {unit} in {money}, such as '69.5'."


def said_price_question(
    position: int, trades: int, asked: AskSaidPrice, again: str | None = None
) -> Question:
    """这个函数给第 position 笔买卖（从 0 数起，共 trades 笔）生成这道追问。

    again 不为空时，说明为什么要重新问。
    """
    number = position + 1
    words = {
        "number": number,
        "of": trades,
        "paid": asked.paid,
        "asset": asked.asset,
        "money": asked.money,
        "unit": asked.unit,
    }
    return Question(
        trade=position,
        asked=asked,
        label=_LABEL.format(**words),
        sentence=_SENTENCE.format(**words),
        writer=Writer.PROGRAM,
        notes=(_ANSWER_NOTE.format(**words), SKIP_OR_CANCEL),
        again=again,
    )


@dataclass(frozen=True)
class SaidPriceAnswer:
    """一个回答说了什么：资产自己的钱的价、一个命令，或者为什么没被采用。

    三样里正好有一样。
    """

    price: Decimal | None = None
    command: Command | None = None
    not_used: str | None = None


def read_said_price(text: str, asked: AskSaidPrice, assets: AssetTable) -> SaidPriceAnswer:
    """这个函数按文件头的规则，读出 text 对所问的价说了什么。

    举例："69.5" → 答价 69.5。
    举例："69.5美金" 不被采用，因为「美金」可能是 USDT，也可能是美元。

    什么时候出错：读不出一个大于 0 的数，或钱不对，返回 not_used 和原因，不抛错。
    """
    tidied = tidy(text)
    if not tidied:
        return SaidPriceAnswer(not_used="nothing was answered")
    if tidied in SKIP_WORDS:
        return SaidPriceAnswer(command=Command.SKIP)
    if tidied in CANCEL_WORDS:
        return SaidPriceAnswer(command=Command.CANCEL)
    units = (*assets.money_units, *assets.extra_units)
    reading = read_amount(text.strip(), units, tuple(assets.extra_units), price=True).reading
    if not isinstance(reading, Recognised) or reading.value <= 0:
        return SaidPriceAnswer(
            not_used=f"{text.strip()!r} could not be read as one price above 0 in {asked.money}"
        )
    unit = reading.unit
    if unit is None:
        return SaidPriceAnswer(price=reading.value)
    named = [word.text for word in currencies_in_unit(unit, assets)]
    if not named:
        return SaidPriceAnswer(price=reading.value)
    found = assets.money(named[0]) if len(named) == 1 else None
    if found is not None and found.reading is MoneyReading.ONE and found.code == asked.money:
        return SaidPriceAnswer(price=reading.value)
    if found is not None and found.reading is MoneyReading.VAGUE:
        why = f"{named[0]!r} may mean USDT or the US dollar"
    else:
        why = f"{unit!r} is not {asked.money}"
    return SaidPriceAnswer(
        not_used=f"you said {text.strip()!r}, and {why}; say the price in {asked.money}"
    )
