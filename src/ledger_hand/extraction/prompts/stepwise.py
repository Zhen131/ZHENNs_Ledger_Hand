"""这个文件是 chain of thought 版提示词：要求模型先一步步写分析，再写表。
用的技巧是 chain of thought，指令和例子用第一版的。这是实验用的版本，产品用第一版。
它和 ``first`` 只差一处：指令后面多一段话，叫模型先一步步想。
要想的是：那段话报了几笔买卖；每个数是数量、一个币的成交价、成交金额，
还是手续费。
模型把分析当文字写进单独一栏 ``steps``；回答表里这一栏排在那串行前面。
读回答时把 ``steps`` 放在一边，就像那串行外面的其他键一样。
多出那段话之前的指令、例子和叫模型重答的话，都是 ``first`` 的。
这些直接从 ``first`` 拿来，不另抄一份。
例子里的表没有 ``steps``，只给出那些行。
这一版是做实验用的；产品记一段话时用的是 ``first``。
这里定义的名字：``STEPWISE_PROMPT``、``STEPWISE_TABLE``、``STEPS_KEY``
和 ``THINK_FIRST``。
"""

from __future__ import annotations

from collections.abc import Mapping

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.reply_table import REPLY_TABLE, TRADES_KEY

# 模型写分析的那一栏的键名，排在那串行前面。
STEPS_KEY = "steps"

# 这段话接在第一版的指令后面说；第一版的指令原样放在它前面。
THINK_FIRST = """
Before the table, think step by step, and write your thinking as plain text \
in a field "steps" that comes before "trades": first how many trades the \
passage reports, then, for every number in the passage, whether it is a \
quantity, the price of one coin, the total, the fee, or none of these. Then \
fill "trades" by the rules above. So the reply is one JSON object: \
{"steps": "...", "trades": [...]}.
"""

_ROWS = REPLY_TABLE["properties"]
assert isinstance(_ROWS, Mapping)

STEPWISE_TABLE: Mapping[str, object] = {
    "type": "object",
    "properties": {STEPS_KEY: {"type": "string"}, TRADES_KEY: _ROWS[TRADES_KEY]},
    "required": [STEPS_KEY, TRADES_KEY],
    "additionalProperties": False,
}

STEPWISE_PROMPT = PromptVersion(
    name="stepwise",
    instructions=FIRST_PROMPT.instructions + THINK_FIRST,
    examples=FIRST_PROMPT.examples,
    ask_again=FIRST_PROMPT.ask_again,
    reply_table=STEPWISE_TABLE,
)
