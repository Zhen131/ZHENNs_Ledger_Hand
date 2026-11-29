"""这个文件管一件事：判断一段话里有没有汉字。

原话规整（spoken_text）遇到没有汉字的话就原样放过。
助手读买卖时，有汉字的话用例子按产品负责人说话方式写的提示词版本
（extraction.prompt_language）。两处问的是同一个判断，所以只在这里写一遍，免得两边不一致。

这个文件不管怎么规整原话，也不管选哪一版提示词。
没有特别的决定。
"""

from __future__ import annotations

import re

# 汉字主区间里的任意一个字，或者圆圈的零「〇」。
CHINESE_CHARACTER = re.compile("[一-鿿〇]")


def holds_chinese(text: str) -> bool:
    """这个函数回答：text 里有没有至少一个汉字。有就返回 True。"""
    return CHINESE_CHARACTER.search(text) is not None
