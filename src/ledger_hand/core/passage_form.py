"""这个文件管一件事：把一段话改成拿来比较的写法，用来判断这段话以前存过没有。

两段话只在人不在意的地方不同，就算同一段。
不在意的有三样：两头的空白。连着的空白有几个。一个字是全角还是半角
（０．５ 和 0.5，ＢＴＣ 和 BTC，全角空格和普通空格）。
别的差别都算：字母大小写、标点（宽窄除外）、有没有空白（"买了0.5" 和 "买了 0.5" 不同）。

只有 Unicode 自己标成全角或半角的字才折成普通写法。
上标、带圈数字这类别的兼容字符保持原样。

这个文件只改写文字，不做指纹，也不下判断。
把这个写法变成指纹、匹配上了怎么办，是各流程的事。
没有特别的决定。
"""

from __future__ import annotations

import unicodedata

# Unicode 里的全角（F）和半角（H）：和普通字符只差占多宽。
_WIDTH_FORMS = frozenset({"F", "H"})


def comparison_form(passage: str) -> str:
    """这个函数把一段话折成比较用的写法。

    全角折成半角，连着的空白变成一个空格，两头的空白去掉。

    举例："  买了０．５ BTC " → 答 "买了0.5 BTC"。
    """
    folded = "".join(
        unicodedata.normalize("NFKC", character)
        if unicodedata.east_asian_width(character) in _WIDTH_FORMS
        else character
        for character in passage
    )
    return " ".join(folded.split())
