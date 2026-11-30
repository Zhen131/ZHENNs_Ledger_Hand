"""这个文件是抽取提示词的第四版。
它是第一版的指令，加第二版的两条规矩，再加七个新例子，用的技巧是 few-shot。
它和 ``first`` 一次差了两处，所以跑一次分不出是哪一处起了作用。
第一处：``second`` 的两条规矩接在第一版的指令后面，第一版的指令原样放在前面。
两条规矩，一条讲产品负责人说「买」时用的词。
另一条讲后面紧跟 U 或 USDT 的数。
这个数既没说是手续费，也没说是一个币的成交价，那它就是成交金额。
它从不当成数量或手续费。
第二处：七个例子接在第一版的十个例子后面，那十个原样排在前面。
这七个在 ``fourth_examples`` 里。
其中五个照产品负责人写字的方式写，有一个的成交价用中文数字写。
另外两个只用英文，带英文的时间，数量写成光秃秃的数或带英文币名。
它和 ``third`` 只差这七个例子，``third`` 没有它们。
它和 ``second`` 也只差例子：这七个顶替了 ``second`` 加的六个。
那六个这里一个都不用。
规矩用 ``second`` 的，叫模型重答的话用 ``first`` 的。
这些都是直接拿来，不另抄一份；回答表用的是各版共用的那一张。
这里定义的名字：``FOURTH_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.fourth_examples import FOURTH_EXAMPLES
from ledger_hand.extraction.prompts.second import BUY_WORDS_RULE, U_TOTAL_RULE

FOURTH_PROMPT = PromptVersion(
    name="fourth",
    instructions=FIRST_PROMPT.instructions + BUY_WORDS_RULE + U_TOTAL_RULE,
    examples=FOURTH_EXAMPLES,
    ask_again=FIRST_PROMPT.ask_again,
    reply_table=FIRST_PROMPT.reply_table,
)
