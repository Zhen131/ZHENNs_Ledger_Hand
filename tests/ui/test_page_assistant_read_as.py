"""这个文件测 Assistant 页上你说的话下面那一行：程序把它读成了什么。

只有整理改动了你的话，才显示这一行。它在你那句话的气泡里，不在回答的区域里。
页面用假模型和演示账本。用到的话、回复和买卖都是编的。
"""

from __future__ import annotations

from ledger_hand.ports import ToolCall, ToolReply
from ledger_hand.ui.assistant_view import READ_AS, exchange_key, read_as_key
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.fakes.usdt_only import usdt_only_ledger
from tests.flows.scripted_flow import row, screened, table
from tests.ui.assistant_harness import captions, open_assistant, say_on_page

RECORD = ToolReply(
    text="", calls=(ToolCall(name="propose_trade_add", arguments={}),), record=scripted_record()
)
SAID = "今天上午九点四十分在币安买了0.02 BTC，价格九万四千九百，手续费2 USDT"
TIDIED = "今天上午9点40分在币安买了0.02 BTC，价格94900，手续费2 USDT"
PLAIN = "今天上午9:40在币安买了0.02 BTC，价格94900，手续费2 USDT"


def _model(time: str, price: str) -> RoutedModel:
    # 造一个假模型：读出 0.02 BTC 的买入，时间和成交价由参数给。
    return RoutedModel(
        tools=[RECORD],
        screen=[screened(("spot_trade", "买了0.02 BTC"))],
        extraction=[
            table(
                row(
                    side="buy",
                    coin="BTC",
                    quantity="0.02 BTC",
                    price=price,
                    fee="2 USDT",
                    time=time,
                    platform="币安",
                )
            )
        ],
    )


def test_words_tidied_show_what_they_were_read_as_beside_them() -> None:
    """说了带中文数字的话，页面在那句话旁边多一行，写整理后读成的话。

    这一行不在回答区里；你原来那句话仍原样显示。
    """
    page = open_assistant(_model("今天上午9点40分", "94900"), ledger=usdt_only_ledger())

    page = say_on_page(page, SAID)

    assert captions(page, read_as_key(1)) == [READ_AS + TIDIED]
    assert not any(line.startswith(READ_AS) for line in captions(page, exchange_key(1)))
    assert SAID in [str(text.value) for text in page.text]


def test_words_not_changed_show_no_such_line() -> None:
    """说的话不用整理时，页面上没有这样的一行。"""
    page = open_assistant(_model("今天上午9:40", "94900"), ledger=usdt_only_ledger())

    page = say_on_page(page, PLAIN)

    assert not any(str(caption.value).startswith(READ_AS) for caption in page.caption)
