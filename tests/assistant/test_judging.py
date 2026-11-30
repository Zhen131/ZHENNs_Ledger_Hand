"""这个文件测助手怎么判模型发来的一次工具调用：收下什么，哪些算错步。

六种情况各算一种错步，并说明原因。
工具不在清单里；给了工具没有的参数；漏了必填的参数；参数不是文字；选项不在清单里；
抄的参数不是用户说过的话。
「抄」是一字不差，和抽取买卖时的判法一样：大小写要对，一个数只抄一截不算。
不带参数的工具，模型硬塞的参数丢掉不读；空白的可选参数当作没给。
它存在是为了防模型的调用悄悄改变查询范围。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.judging import Accepted, Misstep, MisstepKind, judge
from ledger_hand.assistant.tools import ToolName
from ledger_hand.ports import ToolCall

SAID = ("10月6号那天我都做了什么交易",)


def call(name: str, **arguments: object) -> ToolCall:
    """这个函数造一次工具调用：工具名是 `name`，参数是 `arguments`。"""
    return ToolCall(name=name, arguments=arguments)


def misstep(verdict: Accepted | Misstep) -> MisstepKind:
    """这个函数断定判决是错步，并返回错在哪一种。"""
    assert isinstance(verdict, Misstep), verdict
    return verdict.kind


def test_a_call_with_copied_words_is_taken() -> None:
    """查买卖的调用，时间「10月6号」抄自原话，买卖方向「buy」在选项里，就收下。"""
    verdict = judge(call("list_trades", period="10月6号", side="buy"), SAID)

    assert verdict == Accepted(
        tool=ToolName.LIST_TRADES, arguments={"period": "10月6号", "side": "buy"}
    )


def test_a_tool_not_on_the_list_is_a_wrong_step() -> None:
    """叫的工具 `place_order` 不在清单里，算错步，种类是「未知工具」。"""
    assert misstep(judge(call("place_order"), SAID)) is MisstepKind.UNKNOWN_TOOL


def test_an_argument_a_tool_with_arguments_does_not_take_is_a_wrong_step() -> None:
    """查买卖的工具没有 `from_date` 这个参数，给了就算错步，种类是「未知参数」。"""
    verdict = judge(call("list_trades", from_date="2026-10-06"), SAID)

    assert misstep(verdict) is MisstepKind.UNKNOWN_ARGUMENT


@pytest.mark.parametrize(
    "name", ["list_assets", "get_positions", "get_proposal_status", "propose_trade_add"]
)
def test_arguments_given_to_a_tool_that_takes_none_are_dropped_unread(name: str) -> None:
    """四个不带参数的工具，模型硬塞的数量、成交价、资产，一律不读、丢掉，并记下丢了哪几个。"""
    verdict = judge(call(name, quantity="0.02", price=94900, asset="BTC"), SAID)

    assert verdict == Accepted(
        tool=ToolName(name), arguments={}, dropped=("quantity", "price", "asset")
    )


def test_a_choice_not_on_the_list_is_a_wrong_step() -> None:
    """买卖方向写成「bought」，不在选项里，算错步，种类是「不是选项」。"""
    assert misstep(judge(call("list_trades", side="bought"), SAID)) is MisstepKind.NOT_A_CHOICE


def test_a_required_argument_left_out_is_a_wrong_step() -> None:
    """改买卖的调用只给了栏名「fee」，漏了必填的参数，算错步，种类是「漏参数」。"""
    verdict = judge(
        call("propose_trade_update", field="fee"), ("把10月6号那笔的手续费改成0.000002",)
    )

    assert misstep(verdict) is MisstepKind.MISSING_ARGUMENT


def test_an_argument_that_is_not_text_is_a_wrong_step() -> None:
    """时间写成数字 6，不是文字，算错步，种类是「不是文字」。"""
    assert misstep(judge(call("list_trades", period=6), SAID)) is MisstepKind.NOT_TEXT


def test_a_date_the_model_wrote_itself_is_not_copied() -> None:
    """模型自己写的日期「2023-10-06」不是用户说过的话，算错步，说明里写「没抄自用户的话」。"""
    verdict = judge(call("list_trades", period="2023-10-06"), SAID)

    assert misstep(verdict) is MisstepKind.NOT_COPIED
    assert isinstance(verdict, Misstep)
    assert "not copied from what the user said" in verdict.detail


@pytest.mark.parametrize(
    ("said", "value"),
    [("帮我把那笔BTC的数量改成0.00167", "0.0016"), ("改成 1.2k", "1.2")],
    ids=["half of a number", "a number without its unit"],
)
def test_a_number_cut_in_two_is_not_copied(said: str, value: str) -> None:
    """一个数只抄了一截，不算抄。

    两种：0.00167 只抄成 0.0016；「1.2k」只抄成 1.2，丢了单位。
    """
    verdict = judge(call("propose_trade_update", field="quantity", new_value=value), (said,))

    assert misstep(verdict) is MisstepKind.NOT_COPIED


def test_case_counts_and_width_does_not() -> None:
    """用户写全角的「１０月６号」「ＢＴＣ」，模型写半角的就算抄对。

    模型把资产写成小写的 btc，大小写不对，不算。
    """
    said = ("１０月６号那笔ＢＴＣ",)

    assert isinstance(judge(call("list_trades", period="10月6号", asset="BTC"), said), Accepted)
    assert misstep(judge(call("list_trades", asset="btc"), said)) is MisstepKind.NOT_COPIED


def test_another_name_for_the_asset_is_not_copied() -> None:
    """用户说「比特币」，模型写资产代码「BTC」，不是原话，算没抄。"""
    verdict = judge(call("list_trades", asset="BTC"), ("我上个月买了多少比特币",))

    assert misstep(verdict) is MisstepKind.NOT_COPIED


def test_a_blank_optional_argument_counts_as_not_given() -> None:
    """资产和买卖方向写成空字符串，当作没给，收下的参数里只剩时间。"""
    verdict = judge(call("list_trades", period="10月6号", asset="", side=""), SAID)

    assert verdict == Accepted(tool=ToolName.LIST_TRADES, arguments={"period": "10月6号"})


def test_words_from_an_earlier_message_of_the_chat_count_as_copied() -> None:
    """用户在本次聊天里说了两句话，「第二笔」和新值 0.000002 抄自第二句，栏名 fee 在选项里，就收下。

    （名字说「前一句」，可三个参数都出自第二句，没试到第一句。）
    """
    said = ("10月6号那天我都做了什么交易", "第二笔改成0.000002")

    verdict = judge(
        call("propose_trade_update", trade="第二笔", field="fee", new_value="0.000002"), said
    )

    assert isinstance(verdict, Accepted)
