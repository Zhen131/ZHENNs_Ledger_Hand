"""这个文件放第四版抽取提示词的例子：第一版的十个，再加七个新写的。
它们是 few-shot 用的例子，新写的七个都是编的。
``FOURTH_EXAMPLES`` 先是第一版的那些例子，对象和顺序都一样。
后面再跟上 ``ADDED_EXAMPLES``。
这七个例子里的每段话、每笔买卖、每句看法都是编的。
没有一个抄自真实买卖、测试句子或别的版本的例子。
每一个都是在 OKX 上买入，手续费用买到的币付。
带中文的五个照产品负责人写字的方式写：中文和数字之间不空格。
另外两个只用英文，该有的空格都有。

这些例子合起来覆盖了：

- 数后面紧跟 U，这个数是成交金额，没说数量
  ("补了60U", "45U买了点LINK", "再补30U")；
- 一段好几句的长看法，里面的百分数不是这笔买卖的成交价。
  看法说在买卖之前或之后，整段照抄，但不抄把它和买卖隔开的那个标点；
- 数量、成交价和手续费都紧贴着中文写
  ("成交1.42个", "15.3一个", "手续费0.00142AVAX")；
- 买到、买了点、补仓，还有成交了的限价单，每一样都算买入；
- 一段话里两笔买卖，共用时间和交易所，各自那部分里各有自己的看法；
- 用中文数字写的成交价（"五万九千八"），照写的抄，从不改成阿拉伯数字；
- 英文的话带英文时间（"this morning"、"yesterday"），照英文抄，从不改成中文。
  数量写成光秃秃的数（"20"）或带英文币名（"3.2 ATOM"），照写的抄。
  不加「个」，也不加中文。

每一行里的每一栏，要么一字不差地抄自那段话，要么因为那段话没说而不写。
写在数旁边的币种，不再另抄进它自己那一栏。
这里定义的名字：``FOURTH_EXAMPLES`` 和 ``ADDED_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES

ADDED_EXAMPLES: tuple[Example, ...] = (
    Example(
        "这个月工资到账了，照老规矩拿出10%换成币。周日晚上10点在OKX补了60U的SOL，138.4一个，"
        "手续费0.00043SOL",
        (
            example_row(
                side="buy",
                coin="SOL",
                price="138.4",
                total="60U",
                fee="0.00043SOL",
                time="周日晚上10点",
                platform="OKX",
                opinion="这个月工资到账了，照老规矩拿出10%换成币",
            ),
        ),
    ),
    Example(
        "昨晚21:15在OKX用45U买了点LINK，15.3一个，手续费0.0029LINK。"
        "它上个月涨了20%又全跌回去，想先拿一点慢慢加",
        (
            example_row(
                side="buy",
                coin="LINK",
                price="15.3",
                total="45U",
                fee="0.0029LINK",
                time="昨晚21:15",
                platform="OKX",
                opinion="它上个月涨了20%又全跌回去，想先拿一点慢慢加",
            ),
        ),
    ),
    Example(
        "上周给AVAX挂了个限价单，打算拿去参加链上活动。"
        "前天下午2点OKX提示触发后成交1.42个，均价28.15，共40USDT，手续费0.00142AVAX",
        (
            example_row(
                side="buy",
                coin="AVAX",
                quantity="1.42个",
                price="28.15",
                total="40USDT",
                fee="0.00142AVAX",
                time="前天下午2点",
                platform="OKX",
                opinion="上周给AVAX挂了个限价单，打算拿去参加链上活动",
            ),
        ),
    ),
    Example(
        "周五晚上9点在OKX分了两笔：ETH这周回调得有点多，补仓30USDT买到0.0127个，均价2,362，"
        "手续费0.0000127ETH；DOGE纯属手痒，20USDT买了92个，0.2174一个，手续费0.092DOGE",
        (
            example_row(
                side="buy",
                coin="ETH",
                quantity="0.0127个",
                price="2,362",
                total="30USDT",
                fee="0.0000127ETH",
                time="周五晚上9点",
                platform="OKX",
                opinion="ETH这周回调得有点多",
            ),
            example_row(
                side="buy",
                coin="DOGE",
                quantity="92个",
                price="0.2174",
                total="20USDT",
                fee="0.092DOGE",
                time="周五晚上9点",
                platform="OKX",
                opinion="DOGE纯属手痒",
            ),
        ),
    ),
    Example(
        "DOT staking pays about 12% a year, so this morning I bought 20 at 4.15 on OKX, "
        "fee 0.02 DOT",
        (
            example_row(
                side="buy",
                coin="DOT",
                quantity="20",
                price="4.15",
                fee="0.02 DOT",
                time="this morning",
                platform="OKX",
                opinion="DOT staking pays about 12% a year",
            ),
        ),
    ),
    Example(
        "今天凌晨1点半OKX上再补30U的BTC，单价五万九千八，手续费0.0000005BTC，每周一次的定投，雷打不动",
        (
            example_row(
                side="buy",
                coin="BTC",
                price="五万九千八",
                total="30U",
                fee="0.0000005BTC",
                time="今天凌晨1点半",
                platform="OKX",
                opinion="每周一次的定投，雷打不动",
            ),
        ),
    ),
    Example(
        "Bought 3.2 ATOM at 7.84 on OKX yesterday, fee 0.0032 ATOM, a small bet before its upgrade",
        (
            example_row(
                side="buy",
                coin="ATOM",
                quantity="3.2 ATOM",
                price="7.84",
                fee="0.0032 ATOM",
                time="yesterday",
                platform="OKX",
                opinion="a small bet before its upgrade",
            ),
        ),
    ),
)

FOURTH_EXAMPLES: tuple[Example, ...] = FIRST_EXAMPLES + ADDED_EXAMPLES
