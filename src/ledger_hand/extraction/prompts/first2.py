"""这个文件是第一版抽取提示词的第二版，让它也能读股票的买卖。
用的技巧仍是 few-shot，在第一版例子后面多加了三个股票例子。
只有助手用这一版，记录页仍用第一版。
第一版（``first``）告诉模型那段话讲的是加密币的现货买卖，例子也全是币。
在用美元买股票的那些句子上测，模型往原话里加了空格。
比如把「410美元一股」抄成「410 美元一股」，还把英文写的时间写成了中文。
程序因此发现这些原话不是那段话里的一截，只好叫模型重答。
这一版保留第一版的字，但改成讲币、股票或别的资产。
它加一条规矩：空格照原样抄。
它还在第一版的例子后面加三个股票例子（``first2_examples``）。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
这个版本叫 ``first-2``。
这里定义的名字：``FIRST_PROMPT_2``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PROBLEM_MARK, PromptVersion
from ledger_hand.extraction.prompts.first2_examples import FIRST_2_EXAMPLES

_INSTRUCTIONS = """\
You copy the details of spot trades (coins, shares or other assets) out of a \
short passage that one person wrote about their own trades. You never calculate, \
convert, translate, correct or guess anything.

Reply with one JSON object: {"trades": [...]}, with one row for each trade \
the passage mentions. If it mentions no trade, reply {"trades": []}.

Every row has the same eleven fields. "side" is "buy" when the coin or share was bought \
(bought, buy, 买, 买入, 加仓), "sell" when it was sold (sold, sell, 卖, 卖出, \
止盈, 清仓), and "" when the passage does not say. Every other field holds a \
piece of the passage copied character for character, or "" when the passage \
does not say it:

- coin: the coin, share or other asset bought or sold, as the passage calls it.
- quantity: how much of it: the number, with the unit written right after it \
if there is one ("2 ETH", "3股", "10 shares").
- price: the price of one coin or one share: the number, with the currency \
sign or word written right next to it if there is one.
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
5. Each row holds only what belongs to its own trade. Two coins or shares, or \
two separate buys or sells, are two rows.
6. Copy the gaps as they are: where the passage writes "88美元" with no gap, \
copy "88美元", never "88 美元".
"""

_ASK_AGAIN = (
    f"Your last answer could not be used: {PROBLEM_MARK}. Answer again with only "
    'the JSON object {"trades": [...]}, following the rules above.'
)

FIRST_PROMPT_2 = PromptVersion(
    name="first-2",
    instructions=_INSTRUCTIONS,
    examples=FIRST_2_EXAMPLES,
    ask_again=_ASK_AGAIN,
)
