"""这个文件是中文版抽取提示词的第二版。
它在第一版基础上收窄一条规矩，再多几条规矩和三个例子。
用的技巧是 few-shot。
它用 ``first-3`` 的字，加上照产品负责人说话方式定的规矩，例子也更多。
在照产品负责人说话方式出的那套考题的练习那一半上测，``spoken-1`` 修好了它要修的错。
但它把一段话末尾说的时区（"布达佩斯时间"）抄成了平台。
还有一次，它把说成 "一共花了" 的成交金额放进了成交价。
在最终那套题上，它把一句讲行情的话当成这笔买卖的看法写了进去。
这算编出来的值。
因为它那条「抄下那段话说的每个数额」的规矩，没说是「这笔买卖的」数额。
这一版保留 ``first-3`` 的每一个字。
它的规矩是 ``spoken-1`` 的，但把那一条收窄到只管这笔买卖自己的数额。
它还把说成交价和成交金额的词列得更全，并加两条规矩。
一条是时区从不当平台；另一条是讲行情的话不算这笔买卖的看法。
它保留 ``spoken-1`` 的三个例子，再加三个（``spoken2_examples``）。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
这个版本叫 ``spoken-2``。
这里定义的名字：``SPOKEN_PROMPT_2``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.spoken2_examples import SPOKEN_2_EXAMPLES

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
13. The opinion is only the person's own view of this trade. A remark about \
the market or another coin at the time ("那天比特币刚过10万") is not an \
opinion: leave it out.
"""

SPOKEN_PROMPT_2 = PromptVersion(
    name="spoken-2",
    instructions=FIRST_PROMPT_3.instructions + _SPOKEN_RULES,
    examples=SPOKEN_2_EXAMPLES,
    ask_again=FIRST_PROMPT_3.ask_again,
)
