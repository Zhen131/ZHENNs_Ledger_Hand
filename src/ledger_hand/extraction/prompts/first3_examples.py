"""这个文件放第三版抽取提示词多加的例子，都是用美元买卖股票。
它们是 few-shot 用的例子，例子里的话和买卖都是编的，成交价也是编的。
这些例子合起来覆盖了三种情况。
一是用中文说卖股票，成交价写成「美元一股」，钱前面没有空格。
二是用英文说买股票，时间说成「this morning at」，照英文抄。
这个例子里的数量，股票代码夹在数字和「shares」中间。
三是一段话里既有币又有股票，各用各的钱。
每一栏都一字不差地抄自那段话，空格也照抄；那段话没说的就不写。
这里定义的名字：``SHARE_EXAMPLES_3`` 和 ``FIRST_3_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES

SHARE_EXAMPLES_3: tuple[Example, ...] = (
    Example(
        "上周五晚上10点在富途卖了5股NVDA，131.2美元一股，佣金0.99美元",
        (
            example_row(
                side="sell",
                coin="NVDA",
                quantity="5股",
                price="131.2美元",
                fee="0.99美元",
                time="上周五晚上10点",
                platform="富途",
            ),
        ),
    ),
    Example(
        "Bought 10 GOOG shares on Schwab this morning at 10:12, 172.5 USD each, commission 0",
        (
            example_row(
                side="buy",
                coin="GOOG",
                quantity="10 GOOG shares",
                price="172.5 USD",
                fee="0",
                time="this morning at 10:12",
                platform="Schwab",
            ),
        ),
    ),
    Example(
        (
            "前天上午在OKX买了1.5 ETH，单价2,610 USDT；"
            "晚上8点在富途买了3股NVDA，每股127美元，手续费1美元"
        ),
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="1.5 ETH",
                price="2,610 USDT",
                time="前天上午",
                platform="OKX",
            ),
            example_row(
                side="buy",
                coin="NVDA",
                quantity="3股",
                price="127美元",
                fee="1美元",
                time="晚上8点",
                platform="富途",
            ),
        ),
    ),
)

FIRST_3_EXAMPLES: tuple[Example, ...] = (*FIRST_EXAMPLES, *SHARE_EXAMPLES_3)
