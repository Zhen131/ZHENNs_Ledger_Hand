"""这个文件是抽取提示词的第三版：第一版的指令，加第二版的两条规矩，不再多加例子。
用的技巧是 few-shot，例子只有第一版的十个。
它和 ``first`` 只差一处：``second`` 的两条规矩接在第一版的指令后面。
第一版的指令原样放在前面。
两条规矩，一条讲产品负责人说「买」时用的词。
另一条讲后面紧跟 U 或 USDT 的数。
这个数既没说是手续费，也没说是一个币的成交价，那它就是成交金额。
它从不当成数量或手续费。
它和 ``second`` 也只差一处：不要 ``second`` 加的六个例子。
所以它的例子只有第一版的十个。
和 ``second`` 放在一起比，就能看出没有那些例子时，两条规矩起什么作用。
规矩用 ``second`` 的，例子和叫模型重答的话用 ``first`` 的。
这些都是直接拿来，不另抄一份；回答表用的是各版共用的那一张。
这里定义的名字：``THIRD_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.second import BUY_WORDS_RULE, U_TOTAL_RULE

THIRD_PROMPT = PromptVersion(
    name="third",
    instructions=FIRST_PROMPT.instructions + BUY_WORDS_RULE + U_TOTAL_RULE,
    examples=FIRST_PROMPT.examples,
    ask_again=FIRST_PROMPT.ask_again,
    reply_table=FIRST_PROMPT.reply_table,
)
