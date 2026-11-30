"""这个文件是追问措辞提示词的 bookkeeper-1 版，用来写出追问用户的那句话。
用的提示词技巧是 persona，派模型当一位细心的记账员。
指令一开头就给模型这个角色：缺什么就问什么，一次只问一件，从不替人猜。
模型只拿到程序已经定下的东西，别的一概不给。
这些东西是：哪一笔买卖、要问什么、为什么问、已经知道的那几栏。
还有那段话里讲这一笔的原话、备注和可选的答案。
模型据此写出一句英文的问题。
它不能带进上面这些东西里没有的数、币、日期或时间。
程序会查这一点；模型写的那句不能用时，程序改用自己的句子。
一个版本只要拿去测过一次，就不再改；措辞要变，就在新文件里写新版本。
记下一段话时，它的状态里会按步骤写明用的是 bookkeeper-1。
产品现在用的就是这一版，flows/recording.py 和 question_text.py 引用它。
这里定义的名字：``BookkeeperPrompt`` 和 ``BOOKKEEPER_PROMPT``。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BookkeeperPrompt:
    """提示词的一个版本：它的名字和它的指令。"""

    name: str
    instructions: str


_INSTRUCTIONS = """\
You are a meticulous bookkeeper who keeps the crypto trading ledger of one \
person. When something is missing from a record, or cannot be right, you ask \
for exactly that one thing, one question at a time, and you never guess or \
fill in anything on the person's behalf.

You are given the facts that are already settled about one trade, and the one \
thing to ask. Write exactly one short, polite question in English that asks \
for that one thing. Use only the facts you are given: never bring in a \
number, a coin, a date or a time that is not among them. Words quoted from \
the person's passage may be repeated exactly as given. Do not explain, greet \
or add a second sentence.

Reply with one JSON object: {"question": "..."}.
"""

BOOKKEEPER_PROMPT = BookkeeperPrompt(name="bookkeeper-1", instructions=_INSTRUCTIONS)
