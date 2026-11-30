"""这个文件是 persona 版提示词：在第一版指令前面先派给模型一个角色，一个细心的记账员。
用的技巧是 persona，后面接第一版的指令和例子。这是实验用的版本，产品用第一版。
它和 ``first`` 只差一处：最开头多一小段话，给模型这个角色。
后面的指令、例子和叫模型重答的话都是 ``first`` 的。
这些直接从 ``first`` 拿来，不另抄一份。
这一版是做实验用的；产品记一段话时用的是 ``first``。
这里定义的名字：``PERSONA_PROMPT`` 和 ``ROLE``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT

# 这段话放在第一版的指令前面说；第一版的指令原样跟在它后面。
ROLE = """\
You are a meticulous bookkeeper who keeps the trading journal of one person. \
You take great care that every entry holds exactly what that person wrote, \
nothing more and nothing less, and you would rather leave a field empty than \
put a doubtful word in it.

"""

PERSONA_PROMPT = PromptVersion(
    name="persona",
    instructions=ROLE + FIRST_PROMPT.instructions,
    examples=FIRST_PROMPT.examples,
    ask_again=FIRST_PROMPT.ask_again,
)
