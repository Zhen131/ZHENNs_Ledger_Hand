"""这个文件是抽取提示词的第二版。
它是第一版的指令，加两条规矩，再加六个按产品负责人说话方式写的例子。
用的技巧是 few-shot。
它和 ``first`` 一次差了两处，所以跑一次分不出是哪一处起了作用。

- 第一处：两条规矩接在第一版的指令后面，第一版的指令原样放在前面。
  一条讲产品负责人说「买」时用的词（补, 再补, 补仓, 买到, 买了点）。
  另一条讲后面紧跟 U 或 USDT 的数。
  这个数既没说是手续费，也没说是一个币的成交价，那它就是成交金额。
  它从不当成数量或手续费。
- 第二处：六个例子接在第一版的十个例子后面，那十个原样排在前面。
  这六个在 ``second_examples`` 里，照产品负责人写字的方式写。
  中文和数字之间不空格，只有买入。
  有长看法说在买卖之前或之后的，也有一段话里两笔买卖的。

叫模型重答的话、回答表，还有指令和例子，都是 ``first`` 的。
这些直接从 ``first`` 拿来，不另抄一份。
这里定义的名字：``SECOND_PROMPT``、``BUY_WORDS_RULE`` 和 ``U_TOTAL_RULE``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.second_examples import SECOND_EXAMPLES

# 这条规矩接在第一版的指令后面说；第一版的指令原样放在它前面。
BUY_WORDS_RULE = """\
6. These words say a buy as well: 补, 补了, 再补, 补仓, 买到 and 买了点. A trade \
said with one of them has "side" "buy".
"""

# 这条规矩接在讲「买」的那些词的规矩后面说。
U_TOTAL_RULE = """\
7. A number with U or USDT written right after it, and no 个 and no coin name \
beside it, is the whole amount paid, unless the passage says that this amount \
is the fee (手续费, fee) or the price of one coin (单价, 一个, each, at, @). Copy \
such an amount into total, with its U or USDT, never into quantity or fee, and \
leave quantity "" unless the passage also says how much of the coin.
"""

SECOND_PROMPT = PromptVersion(
    name="second",
    instructions=FIRST_PROMPT.instructions + BUY_WORDS_RULE + U_TOTAL_RULE,
    examples=SECOND_EXAMPLES,
    ask_again=FIRST_PROMPT.ask_again,
    reply_table=FIRST_PROMPT.reply_table,
)
