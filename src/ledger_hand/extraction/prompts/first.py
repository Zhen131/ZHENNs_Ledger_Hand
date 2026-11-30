"""这个文件是抽取买卖的第一版提示词，产品现在抽取用的就是这一版。
用的技巧是 few-shot：给指令，再带一批例子（例子在 first_examples.py）。
这一版的要点是：只抄不算，一笔买卖一行，没说的留空。
模型只抄原话，从不计算、换算、翻译、纠正或猜。
这些事都由程序事后来做；程序还会查每段原话确实出自那段话。
那段话没说的栏就留空：不填市场价、日期、手续费，也不填币种。
抄一个数时，连它紧挨着的单位或币种词一起抄。
所以「6万刀」「2 USDT」都带着单位；在别处说的币种填进它自己那一栏。
一次调用给出整张单子：一笔买卖一行，那段话没报买卖就给空单子。
几笔买卖共用的细节只说了一次，就抄进其中每一笔。
指令是英文的；例子有中文、英文和中英混合三种。
例子摆成对话里前几轮的问答，这就是 few-shot（给几个例子）。
计划、挂单和合约这一版不单独挑出来，也不叫模型去掉；这些在后面再定。
这里定义的名字：``FIRST_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES

_INSTRUCTIONS = """\
You copy the details of crypto spot trades out of a short passage that one \
person wrote about their own trades. You never calculate, convert, translate, \
correct or guess anything.

Reply with one JSON object: {"trades": [...]}, with one row for each trade \
the passage mentions. If it mentions no trade, reply {"trades": []}.

Every row has the same eleven fields. "side" is "buy" when the coin was bought \
(bought, buy, 买, 买入, 加仓), "sell" when it was sold (sold, sell, 卖, 卖出, \
止盈, 清仓), and "" when the passage does not say. Every other field holds a \
piece of the passage copied character for character, or "" when the passage \
does not say it:

- coin: the coin bought or sold, as the passage calls it.
- quantity: how much of the coin: the number, with the unit written right \
after it if there is one.
- price: the price of one coin: the number, with the currency sign or word \
written right next to it if there is one.
- total: the whole amount paid or received, without the fee: the number, with \
the currency sign or word written right next to it if there is one.
- price_currency: the currency of the price or total, only when the passage \
names it apart from those numbers.
- fee: the fee: the number, with the currency word written right after it if \
there is one.
- fee_currency: the currency the fee was paid in, only when the passage names \
it apart from the fee's number.
- time: when the trade happened: only the words that say the day and the time, \
in the passage's own words ("last night", "昨天晚上 9 点 40", "Oct 2 at 14:05").
- platform: the exchange or app the trade was made on.
- opinion: the person's own view, reason or feeling about the trade.

Rules:
1. Copy, never rewrite. Keep every digit, comma, point, letter, unit and word \
exactly as the passage writes it. Never translate: what you copy from English \
words stays English, and what you copy from Chinese words stays Chinese. Do not \
turn Chinese numbers into digits or digits into words, and never drop a "k", a \
"w" or a "万" from a number.
2. Leave a field "" when the passage does not say it. Never fill in a market \
price, a date, a fee or a currency the passage does not write.
3. Each field is one unbroken piece of the passage.
4. A detail said once for several trades, such as the day, the exchange or a \
shared fee, is copied into each of those rows.
5. Each row holds only what belongs to its own trade. Two coins, or two \
separate buys or sells, are two rows.
"""

_ASK_AGAIN = (
    f"Your last answer could not be used: {PROBLEM_MARK}. Answer again with only "
    'the JSON object {"trades": [...]}, following the rules above.'
)

FIRST_PROMPT = PromptVersion(
    name="first",
    instructions=_INSTRUCTIONS,
    examples=FIRST_EXAMPLES,
    ask_again=_ASK_AGAIN,
)
