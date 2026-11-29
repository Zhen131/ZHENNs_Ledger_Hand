"""这个文件管一件事：读回答要对照的几张固定词表，和读之前怎么整理回答。

追问的回答先用规则读。回答是一个词，不是数、时间或币的时候，就到下面某张词表里查。
表里有买或卖、是或否、没有手续费、跳过这笔、放弃整段话。
还有好几个格子里哪一个，和每笔都定下来之后的命令。表里有的才算数。
表里没有的词一概不猜，回答交给模型去抄，或者再问一遍。

查之前先整理。全角和兼容写法变成普通字符，大小写不分。
一串空白当一个空格，两头的空白去掉。
末尾一个句号或叹号也去掉，"skip." 就是 "skip"。
词表里的词都是整理好的样子。

这个文件不管词表怎么用，那是 answer_phrase.py 的事。
没有特别的决定。
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping

from ledger_hand.core.followup import Cell
from ledger_hand.core.trade import Side

_ENDING_MARKS = ".。!！"


def tidy(answer: str) -> str:
    """这个函数把 answer 整理成查词表用的样子。

    举例："  Skip!  " → 答 "skip"。全角的「ＢＵＹ」→ 答 "buy"。
    """
    text = " ".join(unicodedata.normalize("NFKC", answer).casefold().split())
    if text and text[-1] in _ENDING_MARKS:
        text = text[:-1].rstrip()
    return text


SIDE_WORDS: Mapping[str, Side] = {
    **dict.fromkeys(("buy", "bought", "买", "买了", "买入", "买的", "买进"), Side.BUY),
    **dict.fromkeys(("sell", "sold", "卖", "卖了", "卖出", "卖的", "卖掉"), Side.SELL),
}

YES_WORDS = frozenset(
    {"yes", "y", "yeah", "yep", "correct", "right", "是", "是的", "对", "对的", "没错", "确认"}
)
NO_WORDS = frozenset({"no", "n", "nope", "wrong", "不", "不是", "不对", "错", "错了"})

# 点名说手续费没有。这些词不管在哪说都是「没有手续费」，
# 所以原话里也可以找它们，不只在回答里找。
# 「零手续费」和「0手续费」是 2026-11-28 加的：
# 模型会原样抄进手续费格，而它们以前读不出数。
FEE_NAMED_NONE = frozenset({"no fee", "没有手续费", "无手续费", "免手续费", "零手续费", "0手续费"})

# 可以放在小句开头、接上前一句的词：「然后没有手续费」读成「没有手续费」。
# 最多去掉一个。「还有」不算，因为「还有没有手续费」是在问。（2026-11-28 定。）
LEADING_WORDS = ("然后", "而且", "并且", "另外", "最后", "and ", "then ")

# 表示「每一个都」的词，放在「没有手续费」前面。
# 「都没有手续费」说的是这段话里的每一笔买卖。
ALL_WORDS = ("全都", "全部", "都")

# 数笔数用的词，放在 ALL_WORDS 前面。
# 例如「这两笔都没有手续费」「每笔都没有手续费」「每一笔都没有手续费」。
# 它们只数这段话里的买卖，不说这些买卖后来怎么处理。（2026-11-29 加。）
THESE_WORD = "这"
EACH_WORDS = ("每一", "每")
TRADES_WORD = "笔"

# 单独一个「没有」。只有回答手续费的追问时它才是「没有手续费」，
# 在原话里它可能说别的事。
NONE_WORDS = frozenset({"no", "none", "zero", "free", "没有", "没", "无", "免费"})

# 被问到手续费时的回答：没有，所以手续费是 0。
NO_FEE_WORDS = FEE_NAMED_NONE | NONE_WORDS

# 被问到平台或备注时的回答：不填。
NOTHING_WORDS = frozenset({"none", "nothing", "no", "leave it out", "没有", "无", "不填", "不要"})

# 说好几个格子里某一个：原话没给。回答里哪里出现都算，
# 所以 "the price was not said" 和「价格原话没说」都行。
NOT_SAID_WORDS = (
    "not said",
    "wasn't said",
    "not given",
    "not stated",
    "原话没说",
    "原话没有",
    "没说",
    "没有说",
    "没写",
)

SKIP_WORDS = frozenset(
    {
        "skip",
        "skip it",
        "skip this",
        "skip this trade",
        "跳过",
        "跳过这笔",
        "这笔跳过",
        "这笔不记",
        "不记这笔",
    }
)
CANCEL_WORDS = frozenset(
    {
        "cancel",
        "cancel all",
        "abandon",
        "discard",
        "取消",
        "取消整段",
        "放弃",
        "放弃整段",
        "都不记",
        "全部不记",
    }
)
DONE_WORDS = frozenset({"done", "finish", "finished", "ok", "完成", "好了", "就这样"})
# 后面跟这笔买卖的号：「remove 2」「去掉第 2 笔」。
REMOVE_WORDS = ("remove", "drop", "delete", "去掉", "删掉", "删除", "拿掉")

# 钟走过两遍的那个时间，选的是哪一个时刻。
FIRST_WORDS = frozenset(
    {"1", "first", "the first", "earlier", "the earlier", "第一个", "第一", "前一个", "早的那个"}
)
SECOND_WORDS = frozenset(
    {"2", "second", "the second", "later", "the later", "第二个", "第二", "后一个", "晚的那个"}
)

# 回答要说哪个格子有错时，点格子名字用的词。
CELL_WORDS: Mapping[Cell, tuple[str, ...]] = {
    Cell.QUANTITY: ("quantity", "qty", "数量", "个数"),
    Cell.PRICE: ("unit price", "price", "价格", "单价", "价"),
    Cell.TOTAL: ("total", "总额", "总价", "总共", "一共", "合计", "总金额"),
    Cell.FEE: ("fee", "手续费"),
}

# 说明一个格子的值的词：「price is 94900」「手续费：没有」。
# 读原话只用这些词，因为原话说的是已发生的事，不改任何东西。
STATING_WORDS = ("is", "was", "=", ":", "是", "为")

# 改一个格子的值的词：「price should be 94900」「手续费改为无」。
# 只有对追问的回答才会改格子。
CORRECTING_WORDS = ("should be", "应该是", "应为", "改成", "改为")

# 回答里格子名和值中间可以放的词：上面两种都行。
CONNECTING_WORDS = CORRECTING_WORDS + STATING_WORDS
