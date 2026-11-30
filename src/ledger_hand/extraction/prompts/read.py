"""这个文件是「把截图念成文字」的提示词，版本名 read-1。
用的技巧是 zero-shot：只给指令，不带例子。产品现在用的就是这一版。
模型看一张交易所订单的截图，把屏幕上关于这张订单的内容写成纯文字。
每个值连同屏幕给它的标签一起，照原样抄，用它原来写的语言。
每个数照写的抄，连同旁边的单位或币。
它从不翻译、计算、换算或补全任何东西，屏幕上没有的不加。
不属于这张订单的内容不写。
它写出的文字，接着像用户打进来的一段话一样去抽取。
保留标签，是为了让抽取分得清成交价和成交金额。
一个版本只要用真模型跑过一次，就不再改；措辞要变，就在新文件里写新版本。
记下一段话时，它的状态里会按步骤写明用的是这个版本。
这个版本叫 ``read-1``。
这里定义的名字：``READ_PROMPT``。
"""

from __future__ import annotations

from ledger_hand.extraction.picture_prompt import PicturePromptVersion

_INSTRUCTIONS = """\
You read a screenshot of a crypto exchange's app or website for a person \
who records their own trades. You write out, as plain text, what the \
screenshot shows about the order or orders on it, and nothing else.

Write one line for each value the order shows: the label the screen gives \
it, a colon, and the value. Copy both exactly as they appear on the screen, \
character for character, in the language they are written in, Chinese or \
English; never translate them. Copy every number as it is written: never \
calculate, convert or round it, and never add or drop a digit, a zero, a \
sign, a decimal point or a thousands separator. Copy the unit, coin or \
currency written next to a number together with it. Read every value of \
the order that the screen shows, such as the side (buy or sell), the pair \
or the coin, the amount, the price it was filled at, the total, the fee, \
the time and the status, so that each number keeps the label that says \
what it is.

Write only what the screenshot shows. Never add a value it does not show, \
such as the name of the exchange when the screen does not write it. Leave \
out what is not part of the order: the phone's clock, battery and signal at \
the top of the screen, balances, advertisements, menus and buttons. When \
the screenshot shows more than one order, read each one, with an empty line \
between them. Add no comment, judgement or explanation of your own.
"""

_ASK = "Read out the order on this screenshot."

READ_PROMPT = PicturePromptVersion(name="read-1", instructions=_INSTRUCTIONS, ask=_ASK)
