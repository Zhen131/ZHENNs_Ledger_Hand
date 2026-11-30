"""这个文件是「成交价和成交金额」版提示词：在第一版指令后面多加一条规矩。
那条规矩说怎么分清一个的成交价和一笔买卖的成交金额，用的技巧仍是 few-shot。
这是实验用的版本，产品用第一版。
它和 ``first`` 只差一处：指令后面多了第六条规矩。
这条规矩说怎么分清一个币的成交价和一笔买卖的成交金额。
它还说：当成交金额说出来的数，从不抄进成交价那一栏。
这条规矩前面的指令、例子和叫模型重答的话，都是 ``first`` 的。
这些直接从 ``first`` 拿来，不另抄一份。
这一版是做实验用的；产品记一段话时用的是 ``first``。
这里定义的名字：``PRICE_TOTAL_PROMPT`` 和 ``PRICE_TOTAL_RULE``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT

# 这段话接在第一版的指令后面说；第一版的指令原样放在它前面。
PRICE_TOTAL_RULE = """\
6. Price and total are two different fields. The price is what one coin \
cost; the total is what the whole trade came to. An amount said as a total \
("一共", "总共", "花了", "total", "in total", or "for" an amount of money \
rather than "at" a price) goes into total, never into price. Leave price "" \
unless the passage also says what one coin cost.
"""

PRICE_TOTAL_PROMPT = PromptVersion(
    name="price_total",
    instructions=FIRST_PROMPT.instructions + PRICE_TOTAL_RULE,
    examples=FIRST_PROMPT.examples,
    ask_again=FIRST_PROMPT.ask_again,
)
