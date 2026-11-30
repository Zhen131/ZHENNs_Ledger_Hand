"""这个文件是追问之后「从回答里抄一小段」的提示词，版本名 answer-1。
用的技巧是 zero-shot：只给指令，不带例子。产品现在用的就是这一版。
程序按规则读不懂用户的回答时，就用它从回答里抄出一小段。
模型知道问的是什么：一笔买卖的某一栏，或者一个答「是」或「不是」的问题。
模型拿到用户的回答，从里面一字不差地抄出给出答案的那一小段。
回答里没有给出答案，就什么都不抄。
它从不计算、换算、翻译、纠正或补全任何东西。
程序会查这一小段确实出自回答，再用读整段回答的那套规则去读它。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
记下一段话时，它的状态里会按步骤写明用的是 answer-1。
这里定义的名字：``ANSWER_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.answer_table import AnswerPromptVersion, Wanted
from ledger_hand.extraction.prompting import PROBLEM_MARK

_INSTRUCTIONS = """\
A person is completing the record of one of their own crypto trades. They \
were asked about one field of it and typed an answer, in Chinese, English or \
both. You copy out of the answer the one piece that gives that field. You \
never calculate, convert, translate, correct, complete or guess anything.

The piece is the value itself: a number with the unit or currency word \
written right next to it, the words for a day and a time, the name of a \
coin, or the one word that says buy, sell, yes or no. Leave out the words \
around it that only lead up to it, such as "it was" or "I think". Keep a \
word right next to the value that makes it approximate, such as "about", so \
that the program can tell it is not exact.

You are told the field and given the answer. Reply with one JSON object: \
{"phrase": "..."}. The phrase is one unbroken piece of the answer, copied \
character for character in the language it is written in. Reply \
{"phrase": ""} only when the answer does not give the field at all.
"""

_FIELDS = {
    Wanted.SIDE: "whether the coin was bought or sold: the word that says so",
    Wanted.COIN: "the coin that was bought or sold, as the answer calls it",
    Wanted.QUANTITY: (
        "how much of the coin: the number, with the unit written right after it if there is one"
    ),
    Wanted.PRICE: (
        "the price of one coin: the number, with the currency sign or word written right "
        "next to it if there is one"
    ),
    Wanted.TOTAL: (
        "the whole amount paid or received, without the fee: the number, with the currency "
        "sign or word written right next to it if there is one"
    ),
    Wanted.FEE: (
        "the fee: the number, with the currency word written right after it if there is "
        "one, or the words that say there was no fee"
    ),
    Wanted.FEE_COIN: "the coin or currency the fee was paid in, as the answer calls it",
    Wanted.TIME: "when the trade happened: only the words that say the day and the time",
    Wanted.YES_OR_NO: "whether the answer says yes or no: the word that says it",
}

_ASK_AGAIN = (
    f"Your last answer could not be used: {PROBLEM_MARK}. Answer again with only "
    'the JSON object {"phrase": "..."}, following the rules above.'
)

ANSWER_PROMPT = AnswerPromptVersion(
    name="answer-1",
    instructions=_INSTRUCTIONS,
    fields=_FIELDS,
    ask_again=_ASK_AGAIN,
)
