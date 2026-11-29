"""这个文件管一件事：按原话里有没有汉字，决定用哪一版抽取提示词。

助手用两个版本抽取用户说的买卖。整理后带汉字的话，交给传进来的「中文版」，
它的例子是照产品负责人说话的方式写的。不带汉字的话，用 first-3，
那一版是按英文量过分的，不为这件事改。

这个文件不管提示词内容，那是 prompts 文件夹的事。这条规矩只放在这里，
助手和给中文版起名的量分都问它。
一条决定：2026-11-24 产品负责人定，两边没法都顾到时，他说话的方式排第一。
带汉字的话用他的写法的例子，英文的话保持原来的版本。
"""

from __future__ import annotations

from ledger_hand.core.chinese import holds_chinese
from ledger_hand.extraction.prompting import PromptVersion
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3

# 不带汉字的话用的版本。
ENGLISH_EXTRACT_PROMPT = FIRST_PROMPT_3


def extract_prompt_for(passage: str, chinese: PromptVersion) -> PromptVersion:
    """这个函数选 passage 抽取用的版本：带汉字用 chinese，不带用 first-3。

    passage 是流程交来的话，已经整理过。
    如果给 chinese 传的也是 first-3，那每段话都用 first-3。
    """
    return chinese if holds_chinese(passage) else ENGLISH_EXTRACT_PROMPT
