"""这个文件放中文版抽取提示词第三版的例子：第二版的，再加一个。
它们是 few-shot 用的例子，话和买卖都是编的，成交价也是编的。
那段话写成程序交给模型时的样子，已经整理过。
它里面有这个人自己对这笔买卖的看法（"感觉还能涨"），这算看法。
它还有一句讲当天另一个币的话，这不算。
每一栏都一字不差地抄自那段话，空格也照抄；那段话没说的就不写。
这里定义的名字：``SPOKEN_EXAMPLES_3`` 和 ``SPOKEN_3_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.spoken2_examples import SPOKEN_2_EXAMPLES

SPOKEN_EXAMPLES_3: tuple[Example, ...] = (
    Example(
        "2026年8月25号上午10点08分在OKX买了30个SOL，均价148.6U，手续费是0.15个SOL，感觉还能涨，那天以太跌了不少。",
        (
            example_row(
                side="buy",
                coin="SOL",
                quantity="30个SOL",
                price="148.6U",
                fee="0.15个SOL",
                time="2026年8月25号上午10点08分",
                platform="OKX",
                opinion="感觉还能涨",
            ),
        ),
    ),
)

SPOKEN_3_EXAMPLES: tuple[Example, ...] = (*SPOKEN_2_EXAMPLES, *SPOKEN_EXAMPLES_3)
