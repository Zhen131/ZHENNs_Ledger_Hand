"""这个文件是「先切分」用的提示词：为每笔买卖抄出它要用的原话片段。
用的技巧是 few-shot：给指令，再带五个编出来的例子。
只有先切分再抽取这条实验路用它，产品只调一次抽取。
先切分再抽取（``splitting``）是实验拿来和产品的「只调一次」作比较的。
模型拿到指令和五个编出来的例子，例子摆成对话里前几轮的问答。
它的回答一笔买卖一项，每项是从那段话里抄出的几截原话。
模型服务器让回答守住 ``split_table`` 里定的格式。

这一版的要点：

- 模型只抄：每一截都是那段话里连着的一段，从不改写或翻译。
  程序会查每一截确实出自那段话，再用那段话自己的字拼出每笔买卖的片段。
- 几笔买卖共用的细节只说了一次，就抄进每一笔的那几截里。
  比如日子、交易所、共付的手续费；这样每笔的片段里仍然都有它。
- 只报一笔买卖的话，答一项，里面一截都没有，因为没什么可切。
  没有买卖的话，回答一个空的列表，一项都没有。

一个版本只要测过一次，就不再改；措辞要变，就在新文件里写新版本。
例子都是编的，没有一个抄自真实买卖或测试句子。
这个版本叫 ``split-1``。
这里定义的名字：``SPLIT_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import PROBLEM_MARK
from ledger_hand.extraction.split_table import SplitExample, SplitPromptVersion

_INSTRUCTIONS = """\
You read a short passage that one person wrote about their own crypto spot \
trades, and you cut it into one part for each trade it reports. You never \
rewrite, translate, correct, calculate or explain anything.

Reply with one JSON object: {"trades": [{"pieces": [...]}, ...]}, with one item \
for each trade the passage reports, in the order the passage reports them. If \
it reports no trade, reply {"trades": []}.

The "pieces" of a trade are the pieces of the passage that this trade needs:
- the words that say whether it was bought or sold, which coin, how much, and \
its price or total;
- every detail said once for several trades, such as the day and the time, the \
exchange, a shared fee, or a feeling about all of them: copy it into the pieces \
of each of those trades.
Leave out what belongs only to another trade, and words that only count the \
trades.

Rules:
1. Copy, never rewrite. Each piece is one unbroken run of the passage, copied \
character for character: keep every digit, comma, point, space, letter and word \
exactly as written, and leave no word out of the middle of a piece. Never \
translate.
2. Never join words that stand apart in the passage into one piece. A word said \
once for several trades is a piece of its own in each of them: in "sold 1 X and \
2 Y", the pieces of the second trade are "sold" and "2 Y", never "sold 2 Y".
3. Give the pieces of a trade in the order they stand in the passage.
4. Two coins, or two separate buys or sells, are two trades. A feeling, a reason \
or a plan is never a trade of its own: it goes into the pieces of the trades it \
is about.
5. When the passage reports one trade only, there is nothing to cut: reply \
{"trades": [{"pieces": []}]}.
"""

_ASK_AGAIN = (
    f"Your last answer could not be used: {PROBLEM_MARK}. Answer again with only "
    'the JSON object {"trades": [{"pieces": [...]}, ...]}, following the rules above.'
)

_EXAMPLES = (
    SplitExample(
        "昨天晚上在 Gate 操作了两次：先卖了 3 个 AVAX，价格 27.5，后来又买了 60 个 ATOM "
        "单价 6.9，手续费各 0.2U，都是短线",
        (
            ("昨天晚上在 Gate", "卖了 3 个 AVAX，价格 27.5", "手续费各 0.2U，都是短线"),
            ("昨天晚上在 Gate", "买了 60 个 ATOM 单价 6.9", "手续费各 0.2U，都是短线"),
        ),
    ),
    SplitExample(
        "This afternoon on Bitstamp I sold 2 LTC at 72.4, then bought 1.5 BNB at 591 and "
        "40 DOT at 4.35, fee 0.2 USDT on every trade",
        (
            ("This afternoon on Bitstamp", "sold 2 LTC at 72.4", "fee 0.2 USDT on every trade"),
            (
                "This afternoon on Bitstamp",
                "bought 1.5 BNB at 591",
                "fee 0.2 USDT on every trade",
            ),
            (
                "This afternoon on Bitstamp",
                "bought",
                "40 DOT at 4.35",
                "fee 0.2 USDT on every trade",
            ),
        ),
    ),
    SplitExample(
        "上午买了 0.1 个 ETH，价格 3,050，又花了 200U 买了 SUI，都在币安",
        (
            ("上午买了 0.1 个 ETH，价格 3,050", "都在币安"),
            ("上午", "又花了 200U 买了 SUI", "都在币安"),
        ),
    ),
    SplitExample("前天 sold 0.4 个 BNB at 593 on OKX，fee 0.05 USDT", ((),)),
    SplitExample("今天一直在看盘，一单都没下", ()),
)

SPLIT_PROMPT = SplitPromptVersion(
    name="split-1",
    instructions=_INSTRUCTIONS,
    examples=_EXAMPLES,
    ask_again=_ASK_AGAIN,
)
