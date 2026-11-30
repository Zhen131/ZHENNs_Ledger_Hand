"""这个文件是「从账本清单里挑资产」的第二版提示词，名字是 asset-pick-2。
用的技巧和第一版一样，是 few-shot，多了一句规矩和一个例子。
这一版要说清的是：一样产品不等于做它的公司。
在名字那套测试题的练习那一半上测，第一版（``asset_pick``）出了错。
它把一种汽水的名字，当成了做另一种饮料的上市公司。
这一版保留第一版的字和例子，再加一句话：产品或牌子不是做它的公司的股票。
还加一个例子：一家上市公司的饮料，答的是空代码。
例子里仍然没有程序任何一次测量用过的公司、产品或币。
一个版本只要测过一次，就不再改；措辞或例子要变，就在新文件里写新版本。
这个版本叫 ``asset-pick-2``。
这里定义的名字：``ASSET_PICK_PROMPT_2``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompts.asset_pick import (
    ASSET_PICK_PROMPT,
    AssetPickPrompt,
    PickExample,
)

_INSTRUCTIONS = ASSET_PICK_PROMPT.instructions.replace(
    "Never pick an asset only because its name looks or sounds like the words.",
    "A product, a drink or a brand that a company sells is not that company's share, "
    "unless the words are the company's own name. "
    "Never pick an asset only because its name looks or sounds like the words.",
)

_LIST = ASSET_PICK_PROMPT.examples[0].listing

_EXAMPLES = (
    *ASSET_PICK_PROMPT.examples,
    PickExample(words="星冰乐", listing=_LIST, said="星冰乐", code=""),
)

ASSET_PICK_PROMPT_2 = AssetPickPrompt(
    name="asset-pick-2", instructions=_INSTRUCTIONS, examples=_EXAMPLES
)
