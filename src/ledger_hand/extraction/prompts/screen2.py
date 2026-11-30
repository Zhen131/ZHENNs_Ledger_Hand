"""这个文件是判断提示词的第二版，不再只限于加密币，股票也算。
用的技巧和第一版一样，是 zero-shot。只有助手用这一版，记录页仍用第一版。
第一版（``screen``）告诉模型，那段话讲的是加密币交易。
它还说，现货买卖就是买或卖一个币。
在用美元买股票的那些句子上测，它把其中一些判成了根本没有买卖。
这一版保留第一版的每一个字，只改这两处。
改成：那段话讲的是这个人自己的交易。
现货买卖是买或卖一个币、一只股票或别的资产。
做法不变：zero-shot，一张固定的种类清单，证据照抄，从不改写。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
记下一段话时，它的状态里会按步骤写明用的是 screen-2。
这个版本叫 ``screen-2``。
这里定义的名字：``SCREEN_PROMPT_2``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion

_INSTRUCTIONS = """\
You read a short passage that one person wrote about their own trading (coins, \
shares or other assets), and you say what kinds of thing it reports. You never \
rewrite, translate or explain the passage.

The kinds:
- "spot_trade": a spot buy or sell of a coin, a share or another asset that \
has already happened: it was bought or sold, and the order is filled.
- "futures_or_leverage": trading futures, perpetual contracts or on margin: \
leverage such as 5x, opening or closing a long or short position, a \
liquidation.
- "coin_for_coin": one coin swapped or exchanged directly for another coin, \
instead of being bought or sold for money such as USDT or dollars.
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

SCREEN_PROMPT_2 = PromptVersion(
    name="screen-2",
    instructions=_INSTRUCTIONS,
    examples=(),
    ask_again=_ASK_AGAIN,
)
