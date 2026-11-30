"""这个文件测手动试助手的脚本 `scripts/try_assistant.py`，用照剧本说话的假模型和假账本。
只给 `--help` 时，脚本打印说明。
没有话可说，或者设了云端插头却没给地址时，脚本在叫模型之前就以状态码 2 停下。
一轮对话先打印固定的「现在」，再逐步打印。
每一步有用的工具、参数、账本交回什么或为什么是错步；最后是助手的话和收场。
几句话算同一段聊天。每一轮都有回答，状态码是 0；有一轮没有回答，状态码是 1。
"""

from __future__ import annotations

import io

import pytest

from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import ModelError, ModelErrorKind, ToolCall, ToolReply
from ledger_hand.settings import Variable
from scripts import try_assistant
from tests.fakes.scripted_model import ScriptedModel, scripted_record
from tests.flows.scripted_flow import screened


def asks(name: str, **arguments: object) -> ToolReply:
    """这个函数造假模型的一次回复：没有文字，只调用名为 `name` 的工具，参数是 `arguments`。"""
    return ToolReply(
        text="", calls=(ToolCall(name=name, arguments=arguments),), record=scripted_record()
    )


def run(arguments: list[str], model: ScriptedModel) -> tuple[int, str, ScriptedModel]:
    """这个函数用 `arguments` 和假账本跑一遍脚本，返回状态码、打印的全部文字和那个假模型。"""
    out = io.StringIO()
    status = try_assistant.main(arguments, out=out, model=model, ledger=FakeLedger(), max_steps=6)
    return status, out.getvalue(), model


def test_help_alone_prints_the_description() -> None:
    """只给 `--help` 时，脚本打印说明，状态码 0。"""
    out = io.StringIO()

    assert try_assistant.main(["--help"], out=out) == 0
    assert "Try the assistant by hand" in out.getvalue()


def test_nothing_to_say_stops_the_script() -> None:
    """一句话都没给时，脚本说没有话可说，状态码 2。"""
    out = io.StringIO()

    assert try_assistant.main([], out=out) == 2
    assert "nothing to say" in out.getvalue()


def test_a_cloud_plug_without_its_address_stops_the_script_before_any_model_is_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """插头设成云端却没给地址时，脚本点名要设的那个地址变量，状态码 2，没有叫模型。"""
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    out = io.StringIO()

    assert try_assistant.main(["我现在手里有哪些币"], out=out) == 2
    assert Variable.URL.value in out.getvalue()


def test_a_turn_prints_the_fixed_now_each_step_and_the_ending() -> None:
    """问「我现在手里有哪些币」：先打印固定的「现在」和用户的话。
    再打印查持仓这一步和账本交回的内容；最后两行是助手的话和收场「answered」，状态码 0。
    """
    status, printed, _ = run(
        ["我现在手里有哪些币"], ScriptedModel([asks("get_positions"), "You hold four assets."])
    )

    assert status == 0
    lines = printed.splitlines()
    assert lines[0] == (
        "now:    2026-11-24T23:55:00+01:00 in Europe/Budapest (the invented book's moment)"
    )
    assert "you said: 我现在手里有哪些币" in lines
    assert "  get_positions {}" in lines
    handed_back = next(line for line in lines if line.startswith("    handed back:"))
    assert '"asset":"BTC"' in handed_back
    assert lines[-2:] == ["assistant: You hold four assets.", "ending: answered"]


def test_arguments_dropped_unread_are_named() -> None:
    """模型给了数量和成交价这两个没被读的参数时，脚本打印「dropped, unread」点出它们，不算错步。"""
    status, printed, _ = run(
        ["Bought 0.02 BTC at 94900"],
        ScriptedModel(
            [
                asks("propose_trade_add", quantity="0.02", price="94900"),
                screened(("open_order", "Bought 0.02 BTC at 94900")),
            ]
        ),
    )

    assert status == 0
    assert "    dropped, unread: quantity, price" in printed
    assert "wrong step" not in printed


def test_a_wrong_step_is_printed_with_why() -> None:
    """模型查账本时写了用户没说过的日期「2023-10-06」，脚本把这一步打印成错步，写明是没照抄。"""
    status, printed, _ = run(
        ["我上个月买了多少比特币"],
        ScriptedModel([asks("list_trades", period="2023-10-06"), "Sorry."]),
    )

    assert status == 0
    assert "    wrong step (not_copied): 'period' is '2023-10-06'" in printed


def test_several_sentences_make_one_chat_and_a_failure_gives_status_1() -> None:
    """说两句话是同一段聊天：第二句时，模型收到的聊天里带着第一句和它的回答。
    第二句模型连不上，脚本打印失败原因，收场「model_failed」，状态码 1。
    """
    model = ScriptedModel(
        ["Hello.", ModelError(ModelErrorKind.UNREACHABLE, "the server is not running")]
    )

    status, printed, _ = run(["你好", "我现在手里有哪些币"], model)

    assert status == 1
    assert "failure: ModelError: unreachable: the server is not running" in printed
    assert printed.rstrip().endswith("ending: model_failed")
    assert [item.content for item in model.calls[1].items[1:3]] == [  # type: ignore[union-attr]
        "你好",
        "Hello.",
    ]
