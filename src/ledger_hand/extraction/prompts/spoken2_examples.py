"""这个文件放中文版抽取提示词第二版的例子：第一版的三个，再加三个。
它们是 few-shot 用的例子，话和买卖都是编的，成交价也是编的。
每段话都写成程序交给模型时的样子，已经整理过。
加的三个覆盖了三种情况。
一是那段话末尾说的时区（"匈牙利时间"），它是时间的一部分，从不当平台。
二是说成 "一共花了" 的成交金额。
三是说成多少钱 "一个" 的成交价，手续费用 U 付。
这个例子里还有一句讲当时行情的话，它不算这笔买卖的看法。
每一栏都一字不差地抄自那段话，空格也照抄；那段话没说的就不写。
这里定义的名字：``SPOKEN_EXAMPLES_2`` 和 ``SPOKEN_2_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.first3_examples import FIRST_3_EXAMPLES
from ledger_hand.extraction.prompts.spoken1_examples import SPOKEN_EXAMPLES_1

SPOKEN_EXAMPLES_2: tuple[Example, ...] = (
    Example(
        "2026年8月14号晚上19点26分，我把41.2个DOT卖了，均价6.824U，收了我0.03U手续费，匈牙利时间。",
        (
            example_row(
                side="sell",
                coin="DOT",
                quantity="41.2个DOT",
                price="6.824U",
                fee="0.03U",
                time="2026年8月14号晚上19点26分",
            ),
        ),
    ),
    Example(
        "2026年8月12日16:05，币安，买入0.0861 ETH，扣了0.21 USDT手续费，一共花了210.5 USDT。",
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="0.0861 ETH",
                total="210.5 USDT",
                fee="0.21 USDT",
                time="2026年8月12日16:05",
                platform="币安",
            ),
        ),
    ),
    Example(
        "我在2026年8月9号下午15点12分把12个LINK卖了，14.35一个，手续费0.2U，那天比特币刚过10万。",
        (
            example_row(
                side="sell",
                coin="LINK",
                quantity="12个LINK",
                price="14.35",
                fee="0.2U",
                time="2026年8月9号下午15点12分",
            ),
        ),
    ),
)

SPOKEN_2_EXAMPLES: tuple[Example, ...] = (
    *FIRST_3_EXAMPLES,
    *SPOKEN_EXAMPLES_1,
    *SPOKEN_EXAMPLES_2,
)
