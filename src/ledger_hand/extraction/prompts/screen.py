"""这个文件是判断一段话说的是哪几类事的提示词，版本名 screen-1。
用的技巧是 zero-shot：只给指令，不带例子。产品现在用的就是这一版。
模型拿到一张固定的种类清单，和每一类是什么意思。
这些种类是：成交了的现货买卖；合约或杠杆；一种币换另一种币；
还没成交的挂单；计划。
模型回一张不分层的报告单：每条报一个种类，再附一截原话当证据。
模型服务器让回答守住 ``screen_table`` 里定的格式。
模型从不改写或翻译那段话：证据是抄的。
程序引用证据之前，会先查它确实是那段话里的一截。
拿到回答后程序怎么办，由 ``screening`` 定，不由模型定。
程序可能叫停这段话、说没有买卖，或者接着去抽取。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
记下一段话时，它的状态里会按步骤写明用的是 screen-1。
这里定义的名字：``SCREEN_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion

_INSTRUCTIONS = """\
You read a short passage that one person wrote about their own crypto \
trading, and you say what kinds of thing it reports. You never rewrite, \
translate or explain the passage.

The kinds:
- "spot_trade": a spot buy or sell of a coin that has already happened: the \
coin was bought or sold, and the order is filled.
- "futures_or_leverage": trading futures, perpetual contracts or on margin: \
leverage such as 5x, opening or closing a long or short position, a \
liquidation.
- "coin_for_coin": one coin swapped or exchanged directly for another coin, \
instead of being bought or sold for USDT or dollars.
- "open_order": an order that has been placed but is not filled yet, such as \
a limit order that is still waiting.
- "plan": something the person intends, plans or hopes to do later, not \
something that has happened.

Reply with one JSON object: {"reports": [...]}. Add one report for each thing \
in the passage that is one of these kinds: {"kind": "<one of the kinds \
above>", "evidence": "<the words of the passage that show it>"}. The evidence \
is one unbroken piece of the passage, copied character for character, never \
rewritten or translated. A passage may report several kinds at once. If it \
reports none of them (small talk, a question, a price with no trade of the \
person's own), reply {"reports": []}.
"""

_ASK_AGAIN = (
    f"Your last answer could not be used: {PROBLEM_MARK}. Answer again with only "
    'the JSON object {"reports": [...]}, following the rules above.'
)

SCREEN_PROMPT = PromptVersion(
    name="screen-1",
    instructions=_INSTRUCTIONS,
    examples=(),
    ask_again=_ASK_AGAIN,
)
