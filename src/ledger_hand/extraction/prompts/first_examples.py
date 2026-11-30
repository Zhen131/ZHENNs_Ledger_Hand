"""这个文件放第一版抽取提示词的全部例子，一共十个。
它们是 few-shot 用的例子，例子里的话和买卖都是编的，没有抄自真实买卖。
每个例子是一段编的话，加上它应该给出的表；里面的成交价也是编的。
这些例子合起来覆盖了：中文、英文和中英混合；一笔买卖和好几笔；
那段话没说的栏；完全没有买卖的话，有的带数，有的不带数；
用 USDT 以外的币付的手续费；一句话中间夹着自己的看法。
每一行里的每一栏，要么一字不差地抄自那段话，要么因为那段话没说而不写。
这里定义的名字：``FIRST_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row

FIRST_EXAMPLES: tuple[Example, ...] = (
    Example(
        "昨天晚上 9 点 40 在币安买了 0.02 个比特币，价格 61,250，手续费 1.2 USDT，感觉还会涨",
        (
            example_row(
                side="buy",
                coin="比特币",
                quantity="0.02 个比特币",
                price="61,250",
                fee="1.2 USDT",
                time="昨天晚上 9 点 40",
                platform="币安",
                opinion="感觉还会涨",
            ),
        ),
    ),
    Example(
        "Sold 150 SOL at 182.4 on Kraken last night, taking some profit",
        (
            example_row(
                side="sell",
                coin="SOL",
                quantity="150 SOL",
                price="182.4",
                time="last night",
                platform="Kraken",
                opinion="taking some profit",
            ),
        ),
    ),
    Example(
        "今天下午 3 点 buy 了 2 ETH @ 3,420 USDT，fee 付的 BNB 0.004",
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="2 ETH",
                price="3,420 USDT",
                fee="0.004",
                fee_currency="BNB",
                time="今天下午 3 点",
            ),
        ),
    ),
    Example(
        "昨天在 OKX 先买了 0.5 ETH，价格 3,380，又买了 200 个 ARB，0.92 一个，两笔手续费都是 0.1U",
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="0.5 ETH",
                price="3,380",
                fee="0.1U",
                time="昨天",
                platform="OKX",
            ),
            example_row(
                side="buy",
                coin="ARB",
                quantity="200 个 ARB",
                price="0.92",
                fee="0.1U",
                time="昨天",
                platform="OKX",
            ),
        ),
    ),
    Example(
        "Swapped out of LINK today: sold 40 LINK at 14.6, then bought 0.25 ETH at 2,340",
        (
            example_row(
                side="sell",
                coin="LINK",
                quantity="40 LINK",
                price="14.6",
                time="today",
            ),
            example_row(
                side="buy",
                coin="ETH",
                quantity="0.25 ETH",
                price="2,340",
                time="today",
            ),
        ),
    ),
    Example("今天行情好无聊，啥也没做，晚上看会儿书", ()),
    Example("BTC touched 70k this morning, crazy. Not touching it.", ()),
    Example("买了点大饼", (example_row(side="buy", coin="大饼"),)),
    Example(
        "Bought DOGE for 500 USDT in total on Oct 2, fee was 3 DOGE",
        (
            example_row(
                side="buy",
                coin="DOGE",
                total="500 USDT",
                fee="3 DOGE",
                time="Oct 2",
            ),
        ),
    ),
    Example(
        "刚才 sold 0.3 BTC，止盈一部分，at 67.2k",
        (
            example_row(
                side="sell",
                coin="BTC",
                quantity="0.3 BTC",
                price="67.2k",
                time="刚才",
                opinion="止盈一部分",
            ),
        ),
    ),
)
