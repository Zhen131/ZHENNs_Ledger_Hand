"""这个文件测助手怎么判模型发来的「改一笔买卖」和「删一笔买卖」的调用。

程序只采用模型照抄用户原话的时间和新值，不采用模型自己指的是哪一笔。
它存在是为了防模型自己编日期、编新数字，让账本被改成用户没说过的值。
"""

from __future__ import annotations

from ledger_hand.assistant.edit_calls import EditCall, WrongParts, judge_edit, wrong_parts
from ledger_hand.assistant.judging import Misstep, MisstepKind
from ledger_hand.assistant.tools import ToolName
from ledger_hand.ledger.invented_book import INVENTED_NOW as NOW
from ledger_hand.ledger.invented_book import INVENTED_ZONE as ZONE
from ledger_hand.ports import ToolCall

SAID = ("把10月6号那笔BTC的数量改成0.0081",)


def call(name: str, **arguments: object) -> ToolCall:
    """这个函数造一次工具调用：工具名是 `name`，参数是 `arguments`。"""
    return ToolCall(name=name, arguments=arguments)


def test_a_change_in_the_users_words_is_taken_with_the_asset_apart_and_the_trade_dropped() -> None:
    """用户说「把 10 月 6 号那笔 BTC 的数量改成 0.0081」，调用里的时间、新值都抄自原话，就收下。

    模型写的资产「比特币」单独留着，另核对；它指的买卖编号 `t-05` 丢掉不用。
    """
    verdict = judge_edit(
        call(
            "propose_trade_update",
            period="10月6号",
            asset="比特币",
            side="buy",
            trade="t-05",
            field="quantity",
            new_value="0.0081",
        ),
        SAID,
    )

    assert verdict == EditCall(
        tool=ToolName.PROPOSE_TRADE_UPDATE,
        period="10月6号",
        asset="比特币",
        side="buy",
        field="quantity",
        new_value="0.0081",
    )


def test_a_trade_that_is_not_text_is_dropped_too() -> None:
    """删除调用里，模型指的买卖编号不是文字（写成数字 2）也照样丢掉，不算错步。"""
    verdict = judge_edit(call("propose_trade_delete", period="10月6号", trade=2), SAID)

    assert verdict == EditCall(tool=ToolName.PROPOSE_TRADE_DELETE, period="10月6号")


def test_a_year_the_model_wrote_is_a_wrong_step() -> None:
    """模型把时间写成「2023-10-06」，这不是用户说过的话，算错步，原因是「没抄原话」。"""
    verdict = judge_edit(call("propose_trade_delete", period="2023-10-06"), SAID)

    assert isinstance(verdict, Misstep)
    assert verdict.kind is MisstepKind.NOT_COPIED
    assert verdict.detail.startswith("'period' is ")


def test_an_asset_that_is_not_text_is_a_wrong_step() -> None:
    """资产写成数字 5，不是文字，算错步，原因是「不是文字」。"""
    verdict = judge_edit(call("propose_trade_delete", period="10月6号", asset=5), SAID)

    assert isinstance(verdict, Misstep)
    assert verdict.kind is MisstepKind.NOT_TEXT


def test_a_new_value_cut_from_a_number_is_a_wrong_step() -> None:
    """用户说的新值是 0.0081，模型写成 0.008，只抄了数字的一截，算错步。"""
    verdict = judge_edit(
        call("propose_trade_update", period="10月6号", field="quantity", new_value="0.008"), SAID
    )

    assert isinstance(verdict, Misstep)


def test_which_parts_of_a_wrong_call_are_wrong() -> None:
    """一次错步的调用里，时间和新值是不是各自错了，要分开判。

    四种：时间和新值都错；只有新值错；删除调用没给时间和栏名，三项都不错；栏名「amount」不在清单里。
    """
    both = call("propose_trade_update", period="2023-10-06", field="quantity", new_value="0.008")
    value = call("propose_trade_update", period="10月6号", field="quantity", new_value="0.008")
    unknown = call("propose_trade_delete", when="10月6号")
    no_field = call("propose_trade_update", period="10月6号", field="amount", new_value="0.008")

    assert wrong_parts(both, SAID, now=NOW, zone=ZONE) == WrongParts(
        period_wrong=True, field_taken=True, new_value_wrong=True
    )
    assert wrong_parts(value, SAID, now=NOW, zone=ZONE) == WrongParts(
        period_wrong=False, field_taken=True, new_value_wrong=True
    )
    assert wrong_parts(unknown, SAID, now=NOW, zone=ZONE) == WrongParts(
        period_wrong=False, field_taken=False, new_value_wrong=False
    )
    assert wrong_parts(no_field, SAID, now=NOW, zone=ZONE).field_taken is False
