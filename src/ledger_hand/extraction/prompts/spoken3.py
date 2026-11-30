"""这个文件是中文版抽取提示词的第三版：只有用户说了为什么买、怎么看时，才抄备注。
用的技巧是 few-shot，比第二版多一个例子。
这里的备注，就是这笔买卖的看法那一栏。
在照产品负责人说话方式出的那套考题的练习那一半上测，``spoken-2`` 表现不错。
它没送出过一个不带标记的错数。
它没过最终那套题只有一个原因：它仍把讲行情的话当成这笔买卖的看法写进去。
这是编出来的值，虽然它最后那条规矩说了不许这样。
这一版保留 ``first-3`` 的每一个字和 ``spoken-2`` 的每一个例子。
它的规矩是 ``spoken-2`` 的，只把最后一条说得更硬。
除非这个人说了为什么做这笔买卖，或者对它怎么看，否则看法留空。
这类话里常有「感觉」「觉得」「因为」这样的词。
它加一个例子，里面既有这样的看法，又有一句讲另一个币的话。
这个例子在 ``spoken3_examples`` 里。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
这个版本叫 ``spoken-3``。
这里定义的名字：``SPOKEN_PROMPT_3``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.spoken3_examples import SPOKEN_3_EXAMPLES

_SPOKEN_RULES = """\
7. Money spent on a coin or share is a buy, even with no word for buying \
("…个ETH，花了…U" is "buy"); money got for it is a sell.
8. The money spent or got for the whole trade is the total, never the price, \
wherever it stands: "花了612.4U" after the quantity, "一共花了…", "总额…", \
"成交额…" and "委托的价值…" are the total. The price is the money for one coin \
or one share: "均价…", "成交价…", "单价…", "一股…", "每个…", "…一个", "…一股".
9. Money said before "的" and the coin ("300美金的DOT") is the total.
10. Copy each amount of the trade itself (quantity, price, total, fee) that \
the passage says, the total too, even when the quantity and the price are \
said as well. A number about anything else is not copied.
11. A number in number words followed by the coin ("零点二五一个ETH") is the \
quantity: copy it whole, words and all.
12. A time zone said by name ("布达佩斯时间", "匈牙利时间") is never the \
platform. The platform is an exchange or app, such as 币安, OKX or IBKR.
13. Leave the opinion "" unless the person says why they made this trade or \
how they feel about it, in words such as 感觉, 觉得, 因为, 看好, 止盈 or 补仓 \
("感觉还能涨"). What a coin or the market was doing at the time ("那天以太跌了\
不少") is not an opinion: never copy it.
"""

SPOKEN_PROMPT_3 = PromptVersion(
    name="spoken-3",
    instructions=FIRST_PROMPT_3.instructions + _SPOKEN_RULES,
    examples=SPOKEN_3_EXAMPLES,
    ask_again=FIRST_PROMPT_3.ask_again,
)
