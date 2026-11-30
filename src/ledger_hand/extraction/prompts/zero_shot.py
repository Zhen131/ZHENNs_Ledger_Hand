"""这个文件是 zero-shot 版提示词：用第一版的指令，但一个例子也不给。
用的技巧是 zero-shot：只给指令。这是实验用的版本，产品用第一版。
它和 ``first`` 只差一处：一个例子也不给模型看。
指令和叫模型重答的话都是 ``first`` 的，直接从它拿来，不另抄一份。
这样两版就不会慢慢变得不一样。
这一版是做实验用的；产品记一段话时用的是 ``first``。
这里定义的名字：``ZERO_SHOT_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first import FIRST_PROMPT

ZERO_SHOT_PROMPT = PromptVersion(
    name="zero_shot",
    instructions=FIRST_PROMPT.instructions,
    examples=(),
    ask_again=FIRST_PROMPT.ask_again,
)
