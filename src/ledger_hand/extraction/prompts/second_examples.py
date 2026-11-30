"""这个文件放第二版抽取提示词的例子。
有第一版的十个，再加六个按产品负责人说话方式写的。
它们是 few-shot 用的例子，新写的六个都是编的。
``SECOND_EXAMPLES`` 先是第一版的那些例子，对象和顺序都一样。
后面再跟上 ``OWNER_EXAMPLES``。
这六个例子里的每段话、每笔买卖、每句看法都是编的。
没有一个抄自真实买卖或测试句子。
它们照产品负责人写买卖的方式写：中文和数字之间不空格，只有买入。
都在 OKX 上，手续费用买到的币付，每笔 20 到 100 USDT。

这些例子合起来覆盖了：

- 数后面紧跟 U，这个数是成交金额，没说数量
  ("又补了40U", "再补50U", "35U买了点XRP")；
- 一段好几句的长看法，里面提到的市场价或百分数不是这笔买卖的成交价。
  看法说在买卖之前或之后，整段照抄，但不抄把它和买卖隔开的那个标点；
- 数量、成交价和手续费都紧贴着中文写
  ("成交60.24个", "0.83一个", "手续费0.06024ARB")；
- 买到、买了点、补仓，还有成交了的限价单，每一样都算买入；
- 一段话里两笔买卖，共用时间和交易所，各自那部分里各有自己的看法。

每一行里的每一栏，要么一字不差地抄自那段话，要么因为那段话没说而不写。
写在数旁边的币种，不再另抄进它自己那一栏。
这里定义的名字：``SECOND_EXAMPLES`` 和 ``OWNER_EXAMPLES``。
"""

from __future__ import annotations

from ledger_hand.extraction.prompting import Example, example_row
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES

OWNER_EXAMPLES: tuple[Example, ...] = (
    Example(
        "昨晚22:50在OKX又补了40U的SOL，142.6一个，手续费0.00028SOL。"
        "SOL这个月已经回调了-18%，越跌越想多攒一点，等反弹再说",
        (
            example_row(
                side="buy",
                coin="SOL",
                price="142.6",
                total="40U",
                fee="0.00028SOL",
                time="昨晚22:50",
                platform="OKX",
                opinion="SOL这个月已经回调了-18%，越跌越想多攒一点，等反弹再说",
            ),
        ),
    ),
    Example(
        "夜里睡不着看了眼行情，LINK从16一路跌到12出头，感觉已经跌出性价比了。"
        "今天凌晨1点10分在OKX补仓，50USDT成交4.0485个LINK，均价12.35，手续费0.0040485LINK；"
        "AVAX生态最近挺热闹，先拿小钱试试水，30USDT买了1.2096个，24.8一个，手续费0.0012096AVAX",
        (
            example_row(
                side="buy",
                coin="LINK",
                quantity="4.0485个LINK",
                price="12.35",
                total="50USDT",
                fee="0.0040485LINK",
                time="今天凌晨1点10分",
                platform="OKX",
                opinion="夜里睡不着看了眼行情，LINK从16一路跌到12出头，感觉已经跌出性价比了",
            ),
            example_row(
                side="buy",
                coin="AVAX",
                quantity="1.2096个",
                price="24.8",
                total="30USDT",
                fee="0.0012096AVAX",
                time="今天凌晨1点10分",
                platform="OKX",
                opinion="AVAX生态最近挺热闹，先拿小钱试试水",
            ),
        ),
    ),
    Example(
        "刚才在OKX用35U买了点XRP，0.5821一个，手续费0.0601XRP，它一直在0.6下面磨，等不及了",
        (
            example_row(
                side="buy",
                coin="XRP",
                price="0.5821",
                total="35U",
                fee="0.0601XRP",
                time="刚才",
                platform="OKX",
                opinion="它一直在0.6下面磨，等不及了",
            ),
        ),
    ),
    Example(
        "前天下午5点再补50U的ARB，OKX成交60.24个，0.83一个，手续费0.06024ARB，这次是分批建仓的第三笔",
        (
            example_row(
                side="buy",
                coin="ARB",
                quantity="60.24个",
                price="0.83",
                total="50U",
                fee="0.06024ARB",
                time="前天下午5点",
                platform="OKX",
                opinion="这次是分批建仓的第三笔",
            ),
        ),
    ),
    Example(
        "LTC在66附近反复站稳，前几天就挂了限价单等着。"
        "今晚9点半触发后成交，OKX显示买到0.75个，均价66.2，共49.65USDT，手续费0.00075LTC",
        (
            example_row(
                side="buy",
                coin="LTC",
                quantity="0.75个",
                price="66.2",
                total="49.65USDT",
                fee="0.00075LTC",
                time="今晚9点半",
                platform="OKX",
                opinion="LTC在66附近反复站稳，前几天就挂了限价单等着",
            ),
        ),
    ),
    Example(
        "今天早上8点在OKX分两笔买的：DOT跌到4块以下了，先拿40USDT买到10.25个，均价3.9，"
        "手续费0.01025DOT；ATOM最近被朋友念叨了好几次，也买了4.5个，4.44一个，花了20USDT，"
        "手续费0.0045ATOM",
        (
            example_row(
                side="buy",
                coin="DOT",
                quantity="10.25个",
                price="3.9",
                total="40USDT",
                fee="0.01025DOT",
                time="今天早上8点",
                platform="OKX",
                opinion="DOT跌到4块以下了",
            ),
            example_row(
                side="buy",
                coin="ATOM",
                quantity="4.5个",
                price="4.44",
                total="20USDT",
                fee="0.0045ATOM",
                time="今天早上8点",
                platform="OKX",
                opinion="ATOM最近被朋友念叨了好几次",
            ),
        ),
    ),
)

SECOND_EXAMPLES: tuple[Example, ...] = FIRST_EXAMPLES + OWNER_EXAMPLES
