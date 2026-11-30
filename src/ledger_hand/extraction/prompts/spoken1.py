"""这个文件是中文版抽取提示词的第一版。
它是第三版的指令，加几条规矩，再加三个照产品负责人说话方式写的例子。
用的技巧是 few-shot。
助手读带汉字的话时，用它自己的一个版本（``extraction.prompt_language``）。
英文仍用 ``first-3``。
在照产品负责人说话方式出的那套考题的练习那一半上测，``first-3`` 出了三种错。
一是话里花钱买了币却没说「买」字，它去问这笔是不是买入。
二是把数量后面说的花了多少钱（"…个ETH 花了…U"）放进了成交价。
三是漏掉了说成 "…美金的ADA" 的成交金额，程序只好自己算一个，结果差了一点。
这一版保留 ``first-3`` 的每一个字，为这几种错加几条规矩。
它还加三个照产品负责人说话方式写的例子，已经整理过（``spoken1_examples``）。
加的规矩还说：用数字词写的数量，以「一个」结尾时整理不动它，要整个照抄。
``first-3`` 曾把这样的数量放进了成交价。
一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
这个版本叫 ``spoken-1``。
这里定义的名字：``SPOKEN_PROMPT_1``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.spoken1_examples import SPOKEN_1_EXAMPLES

_SPOKEN_RULES = """\
7. Money spent on a coin or share is a buy, even with no word for buying \
("…个ETH，花了…U" is "buy"); money got for it is a sell.
8. The money spent or got for the whole trade is the total, never the price, \
wherever it stands: "花了612.4U" after the quantity is the total. The price is \
the money for one coin or one share, said with words such as 均价, 成交价, 单价, \
一股 or 每个.
9. Money said before "的" and the coin ("300美金的DOT") is the total.
10. Copy every amount the passage says, the total too, even when the quantity \
and the price are said as well.
11. A number in number words followed by the coin ("零点二五一个ETH") is the \
quantity: copy it whole, words and all.
"""

SPOKEN_PROMPT_1 = PromptVersion(
    name="spoken-1",
    instructions=FIRST_PROMPT_3.instructions + _SPOKEN_RULES,
    examples=SPOKEN_1_EXAMPLES,
    ask_again=FIRST_PROMPT_3.ask_again,
)
