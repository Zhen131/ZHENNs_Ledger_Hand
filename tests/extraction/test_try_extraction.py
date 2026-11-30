"""这个文件测手工试抽取用的脚本 `scripts/try_extraction.py`，假模型代替真模型。
脚本自己做的事是：读原话、读本机时区和设置、把结果打印出来。
抽取本身在别处测，这里不重复。
它存在是为了防脚本出错：原话没读对，失败时退出码不对，
时区不对还硬往下跑。
原话都是编的，不连任何真的模型服务。
"""

from __future__ import annotations

import io

import pytest
import tzlocal

from ledger_hand.ports import ModelError, ModelErrorKind
from scripts import try_extraction
from tests.extraction.scripted_runs import NOW, ZONE, row, table
from tests.fakes.scripted_model import ScriptedModel

PASSAGE = "9:40 买了 0.02 BTC，价格 94,900，手续费 2 USDT，还买了 1 ETH"
ROW = row(side="buy", coin="BTC", quantity="0.02 BTC", price="94,900", fee="2 USDT", time="9:40")


def run_script(
    arguments: list[str], *steps: object, stdin: str = "", zone: str | None = ZONE
) -> tuple[int, str, ScriptedModel]:
    """这个函数用假模型跑一次脚本：`arguments` 是命令行的字，`stdin` 是标准输入。
    交回退出码、打印出来的文字和用过的假模型。
    """
    model = ScriptedModel(steps)  # type: ignore[arg-type]
    out = io.StringIO()
    status = try_extraction.main(
        arguments, read_input=lambda: stdin, out=out, model=model, now=NOW, zone=zone
    )
    return status, out.getvalue(), model


def test_the_drafts_issues_and_calls_are_printed() -> None:
    """读出一笔买卖时，脚本打印草稿的每个字段、带提醒的时间、没用上的数和调用记录。
    退出码是 0，只问模型一次。例如成交价 94900、手续费 2 USDT、时间 2026-10-05 09:40。
    """
    status, shown, model = run_script([PASSAGE], table(ROW))

    assert status == 0
    assert len(model.calls) == 1
    for expected in [
        "trade 1",
        "  side            buy",
        "  coin            BTC",
        "  quantity        0.02",
        "  price           94900",
        "  total           -",
        "  fee             2",
        "  fee currency    USDT",
        "  time            2026-10-05T09:40:00+02:00 (minute)",
        "trade 1, time: the time was read and kept, with a caution",
        "passage: numbers in the passage that no trade used; a trade may be missing: 1",
        "call 1: scripted, 0.00 s, None tokens read, None written, stopped",
    ]:
        assert expected in shown, expected


def test_the_arguments_are_joined_and_standard_input_is_the_fallback() -> None:
    """命令行给了好几个字时，用空格接成一句话。
    一个字也没给时，读标准输入，原样带上末尾的换行。
    """
    _, _, from_arguments = run_script(["卖了", "2", "ETH"], '{"trades": []}')
    _, _, from_input = run_script([], '{"trades": []}', stdin="卖了 2 ETH\n")

    assert from_arguments.calls[0].messages[-1].content == "卖了 2 ETH"
    assert from_input.calls[0].messages[-1].content == "卖了 2 ETH\n"


def test_no_trade_is_said_and_is_still_a_success() -> None:
    """原话没有买卖时，脚本打印「no trade」和「issues: none」，退出码仍是 0。"""
    status, shown, _ = run_script(["今天没交易"], '{"trades": []}')

    assert status == 0
    assert "no trade" in shown
    assert "issues: none" in shown


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ((ModelError(ModelErrorKind.UNREACHABLE, "invented"),), "model failed: unreachable"),
        (("not JSON", "still not"), "no reply could be read: the reply is not valid JSON"),
    ],
)
def test_a_failure_is_said_and_ends_with_status_one(
    steps: tuple[object, ...], expected: str
) -> None:
    """抽取没成时，脚本说明原因，退出码是 1，两组。
    一组是模型连不上，一组是两次回复都不是 JSON。
    """
    status, shown, _ = run_script([PASSAGE], *steps)

    assert status == 1
    assert expected in shown


def test_a_refused_passage_is_not_sent() -> None:
    """原话只有空白时，脚本说没发出去，退出码是 1，一次也没问模型。"""
    status, shown, model = run_script(["   "])

    assert status == 1
    assert "not sent: the passage is empty" in shown
    assert model.calls == []


@pytest.mark.parametrize("name", ["localtime", "europe/budapest", "Factory", ""])
def test_a_machine_zone_the_program_does_not_take_stops_the_script(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """本机的时区名程序不认时，脚本停下，退出码是 2，也不问模型，四组。
    例如「localtime」、全小写的「europe/budapest」、「Factory」、空字符串。
    """
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: name)

    status, shown, model = run_script([PASSAGE], zone=None)

    assert status == 2
    assert "cannot tell the machine's time zone" in shown
    assert model.calls == []


def test_a_machine_zone_that_cannot_be_read_stops_the_script(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """读本机时区时出错（`LookupError`），脚本停下，退出码是 2。"""

    def unreadable() -> str:
        raise LookupError("no zone")

    monkeypatch.setattr(tzlocal, "get_localzone_name", unreadable)

    status, _, _ = run_script([PASSAGE], zone=None)

    assert status == 2


def test_the_machine_zone_is_used_as_tzlocal_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """本机时区读出 Asia/Shanghai 时，原样使用，脚本打印这个时区，退出码是 0。"""
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Asia/Shanghai")

    status, shown, _ = run_script([PASSAGE], '{"trades": []}', zone=None)

    assert status == 0
    assert "zone:    Asia/Shanghai" in shown
