"""这个文件放中文版抽取提示词第一版加的三个例子，照产品负责人说话的方式写。
它们是 few-shot 用的例子，话和买卖都是编的，成交价也是编的。
每段话都写成程序交给模型时的样子，已经整理过。
也就是数字词改成了数字，中文说的时间也改用数字写。
这三个例子合起来覆盖了三种情况。
一是花钱买了一个币却没说「买」字。
这个例子里，数量后面说的花了多少钱当成交金额抄。
用数字词写的数量整理不动它，也整个照抄。
二是说在「的」和币前面的钱（"300美金的DOT"）当成交金额抄。
这个例子里，成交价和数量也都说了。
三是手续费的币和它的数分开说。
每一栏都一字不差地抄自那段话，空格也照抄；那段话没说的就不写。
这里定义的名字：``SPOKEN_EXAMPLES_1`` 和 ``SPOKEN_1_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.first3_examples import FIRST_3_EXAMPLES

SPOKEN_EXAMPLES_1: tuple[Example, ...] = (
    Example(
        "那天2026年8月3号晚上21点16分在币安上，零点二五一个ETH，花了612.4U，手续费是零。",
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="零点二五一个ETH",
                total="612.4U",
                fee="零",
                time="2026年8月3号晚上21点16分",
                platform="币安",
            ),
        ),
    ),
    Example(
        (
            "2026年8月19号下午16点40分我又买入了300美金的DOT，均价是4.125 USDT，"
            "成交量72.72个DOT，手续费呢是0.07，手续费的DOT。"
        ),
        (
            example_row(
                side="buy",
                coin="DOT",
                quantity="72.72个DOT",
                price="4.125 USDT",
                total="300美金",
                fee="0.07",
                fee_currency="DOT",
                time="2026年8月19号下午16点40分",
            ),
        ),
    ),
    Example(
        "2026年8月21日09:12买入80美金的XRP，成交价0.5312 USDT，数量150.6 XRP，手续费0.15 XRP。",
        (
            example_row(
                side="buy",
                coin="XRP",
                quantity="150.6 XRP",
                price="0.5312 USDT",
                total="80美金",
                fee="0.15 XRP",
                time="2026年8月21日09:12",
            ),
        ),
    ),
)

SPOKEN_1_EXAMPLES: tuple[Example, ...] = (*FIRST_3_EXAMPLES, *SPOKEN_EXAMPLES_1)
