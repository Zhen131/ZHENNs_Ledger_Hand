"""这个文件是「从账本清单里挑资产」的第三版提示词。
用的技巧和前两版一样，是 few-shot，又多了一句规矩和一个例子。
这一版要说清的是：只认资产自己的名字。
在名字那套测试题的练习那一半上测，第二版（``asset_pick2``）仍把一种汽水的名字当成了上市公司。
这一版在回答的规矩前面加一句话：只认资产自己的名字。
也就是清单上写的名字、它的译名，或者大家都知道的简称。
产品或牌子一律不认，哪怕做它的公司就在清单上。
它还多加一个例子：一家上市公司的产品，答的是空代码。
例子里仍然没有程序任何一次测量用过的公司、产品或币。
一个版本只要测过一次，就不再改；措辞或例子要变，就在新文件里写新版本。
这个版本叫 ``asset-pick-3``。
这里定义的名字：``ASSET_PICK_PROMPT_3``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompts.asset_pick import AssetPickPrompt, PickExample
from ledger_hand.extraction.prompts.asset_pick2 import ASSET_PICK_PROMPT_2

_INSTRUCTIONS = ASSET_PICK_PROMPT_2.instructions.replace(
    'Reply with one JSON object: {"said": "...", "code": "..."}.',
    "Match only the asset's own name: its name as listed, a translation of that name, "
    "or its well-known short name. The name of a product, a drink or a brand is never "
    "a match, not even when the company that sells it is on the list.\n\n"
    'Reply with one JSON object: {"said": "...", "code": "..."}.',
)

_LIST = ASSET_PICK_PROMPT_2.examples[0].listing

_EXAMPLES = (
    *ASSET_PICK_PROMPT_2.examples,
    PickExample(words="汰渍", listing=_LIST, said="汰渍", code=""),
)

ASSET_PICK_PROMPT_3 = AssetPickPrompt(
    name="asset-pick-3", instructions=_INSTRUCTIONS, examples=_EXAMPLES
)
