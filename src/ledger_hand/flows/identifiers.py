"""这个文件管一件事：给要保存的一笔买卖起一个新编号。

编号是 hand- 加一个随机 UUID（第 4 版）。不用问小账，也不会和账本里
别处来的编号重复。它只用随机数，不用时钟（第 1 版 UUID 会读时钟）。

这个文件不管编号存到哪里，那是保存那一步的事。
没有特别的决定。
"""

from __future__ import annotations

import uuid

IDENTIFIER_PREFIX = "hand-"


def new_identifier() -> str:
    """这个函数返回一个新的买卖编号，共 41 个字符，两头没有空白，符合账本的规矩。

    举例：返回 hand-3f6c1e2a-9b7d-4c58-a1e0-5d2b8f4c7a93。
    """
    return f"{IDENTIFIER_PREFIX}{uuid.uuid4()}"
