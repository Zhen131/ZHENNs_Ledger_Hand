"""这个文件测 Assistant 页上失败时说的话。测每种失败有没有那一句，回答下面的红框里画的对不对。

它存在是为了防止新增一种失败没人配话，或者红框里的话说错、说漏。
测的有：每张话表对每个枚举成员都有一句。
模型、账本、步数到顶、程序接手没成、记录失败，各自在回答下面的红框里说出来。
还测Record 页自己的话没被改，以及「没问清有没有识图模型」那一句指向服务器。
还查 `assistant_*.py` 界面文件里都不写死「USDT」。用到的值都是编的。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_hand.flows.standing import DemoDone, DemoOutcome
from ledger_hand.flows.uploading import UploadNotRead, UploadProblem
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ports import (
    LedgerError,
    LedgerErrorKind,
    ModelError,
    ModelErrorKind,
    ToolCall,
    ToolReply,
)
from ledger_hand.settings import ModelSettings
from ledger_hand.ui import assistant_failure_words as words
from ledger_hand.ui import failure_words
from ledger_hand.ui.assistant_view import exchange_key
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import screened
from tests.ui.assistant_harness import errors, open_assistant, say_on_page

SETTINGS = ModelSettings()
UI = Path(__file__).resolve().parents[2] / "src" / "ledger_hand" / "ui"


def calls(name: str, **arguments: object) -> ToolReply:
    """这个函数造一条假模型的回复：只调用名为 `name` 的那个工具。"""
    return ToolReply(
        text="", calls=(ToolCall(name=name, arguments=dict(arguments)),), record=scripted_record()
    )


# --- 每一种失败都有那一句 ------------------------------------------------------


def test_every_ledger_failure_kind_has_a_sentence() -> None:
    """账本失败的话表，对 `LedgerErrorKind` 的每个成员都有一句，而且每句都不是空白。"""
    assert set(words.LEDGER_FAILURES) == set(LedgerErrorKind)
    assert all(sentence.strip() for sentence in words.LEDGER_FAILURES.values())


def test_every_way_the_page_stops_has_a_sentence() -> None:
    """页面自己停下的话表，对每种停法都有一句；每句在 `steps` 取 6 时没有剩下没填的 `{`。"""
    assert set(words.STOPS) == set(words.Stop)
    for stop in words.Stop:
        assert "{" not in words.stop_words(stop, 6)


def test_every_demo_outcome_but_done_has_a_sentence() -> None:
    """演示结果的话表，对 `DemoOutcome` 里除了 `DONE` 的每个成员都有一句。"""
    assert set(words.DEMO_WORDS) == set(DemoOutcome) - {DemoOutcome.DONE}


def test_a_demo_failure_says_the_ledgers_words() -> None:
    """演示失败时，那句话末尾接着账本自己的话，例如「(Invented: not pending.)」。"""
    failure = LedgerError(LedgerErrorKind.OTHER, "proposal_not_pending", "Invented: not pending.")

    said = words.demo_words(DemoDone(outcome=DemoOutcome.FAILED, failure=failure))

    assert said.endswith("(Invented: not pending.)")


@pytest.mark.parametrize("problem", list(UploadProblem))
def test_every_screenshot_problem_is_said_as_the_record_page_says_it(
    problem: UploadProblem,
) -> None:
    """念不了截图的每一种原因，Assistant 页说的话和Record 页的一样。

    用的是 3_000_000 字节的文件、上限 2 MB。
    """
    outcome = UploadNotRead(problem=problem, size_bytes=3_000_000, limit_mb=2)

    assert words.screenshot_not_read(outcome, SETTINGS) == failure_words.screenshot_not_read(
        outcome, SETTINGS
    )


@pytest.mark.parametrize(
    "error",
    [
        ModelError(ModelErrorKind.MALFORMED_REPLY, "invented: list unreadable"),
        ModelError(ModelErrorKind.SERVER_ERROR, "invented: refused", status=400),
    ],
    ids=["list not read", "status 400"],
)
def test_the_vision_list_not_clear_is_said_as_the_servers_side(error: ModelError) -> None:
    """问服务器识图模型在不在，答案读不懂或被状态 400 拒绝时，说成服务器那边没答清。

    这句话和Record 页的不同，也不再叫人「换个说法」（不含 "another way"）。
    """
    outcome = UploadNotRead(
        problem=UploadProblem.VISION_MODEL_UNCHECKED, size_bytes=1000, limit_mb=2, error=error
    )

    said = words.screenshot_not_read(outcome, SETTINGS)

    assert said == words.VISION_LIST_UNCLEAR.format(
        address=SETTINGS.base_url, model=SETTINGS.vision_model
    )
    assert "another way" not in said
    assert failure_words.screenshot_not_read(outcome, SETTINGS) != said


def test_the_vision_server_unreachable_is_still_said_the_record_pages_way() -> None:
    """服务器连不上（`UNREACHABLE`）时，Assistant 页说的话仍和Record 页的一样。"""
    error = ModelError(ModelErrorKind.UNREACHABLE, "invented: refused")
    outcome = UploadNotRead(
        problem=UploadProblem.VISION_MODEL_UNCHECKED, size_bytes=1000, limit_mb=2, error=error
    )

    assert words.screenshot_not_read(outcome, SETTINGS) == failure_words.screenshot_not_read(
        outcome, SETTINGS
    )


def test_no_assistant_file_of_the_interface_names_one_money() -> None:
    """界面代码里所有 `assistant_*.py` 文件都不出现「USDT」，不把某一种钱写死。"""
    named = [
        path.name
        for path in sorted(UI.glob("assistant_*.py"))
        if "USDT" in path.read_text(encoding="utf-8")
    ]

    assert named == []


# --- 每一种失败在页面上的样子 -----------------------------------------------------


@pytest.mark.parametrize("kind", list(ModelErrorKind))
def test_each_model_failure_is_said_under_the_reply(kind: ModelErrorKind) -> None:
    """模型每一种失败，发「我现在持有什么」后，第 1 轮的红框里是Record 页说模型出事的那句。"""
    error = ModelError(kind, "invented failure")
    page = open_assistant(RoutedModel(tools=[error]), ledger=FakeLedger())

    page = say_on_page(page, "我现在持有什么")

    assert errors(page, exchange_key(1)) == [failure_words.model_trouble(error, SETTINGS)]


@pytest.mark.parametrize("kind", list(LedgerErrorKind))
def test_each_ledger_failure_is_said_under_the_reply(kind: LedgerErrorKind) -> None:
    """账本每一种失败，发「今天买了0.02 BTC」后，第 1 轮的红框里恰好一句，是账本失败的那句话。"""
    # 记录买卖时先向账本要资产表，账本在这一步失败，这一轮就到此为止。
    failure = LedgerError(kind, "invented", "Invented: the ledger failed.")
    page = open_assistant(
        RoutedModel(tools=[calls("propose_trade_add")]), ledger=FakeLedger(failure=failure)
    )

    page = say_on_page(page, "今天买了0.02 BTC")

    (said,) = errors(page, exchange_key(1))
    assert said == words.ledger_trouble(failure)


def test_the_step_limit_is_said_under_the_reply() -> None:
    """一轮最多问模型 2 次、模型却连着调用两次 `list_assets` 时，红框里说步数到顶。"""
    page = open_assistant(
        RoutedModel(tools=[calls("list_assets"), calls("list_assets")]),
        ledger=FakeLedger(),
        steps=2,
    )

    page = say_on_page(page, "有哪些资产")

    assert errors(page, exchange_key(1)) == [words.stop_words(words.Stop.STEP_LIMIT, 2)]


def test_a_takeover_that_finds_nothing_is_said_under_the_reply() -> None:
    """模型两次调用不存在的工具、程序接手也没做成时，红框里说接手没成那一句。"""
    wrong = calls("no_such_tool")
    page = open_assistant(
        RoutedModel(tools=[wrong, wrong], screen=[screened()]), ledger=FakeLedger()
    )

    page = say_on_page(page, "今天天气不错")

    assert errors(page, exchange_key(1)) == [words.stop_words(words.Stop.TAKEOVER_FAILED, 6)]


def test_a_recording_the_model_failed_is_said_under_the_reply() -> None:
    """记录买卖时模型超时，红框里恰好一句，以「The model gave no usable reply while」开头。"""
    error = ModelError(ModelErrorKind.TIMED_OUT, "invented: too slow")
    page = open_assistant(
        RoutedModel(tools=[calls("propose_trade_add")], screen=[error]), ledger=FakeLedger()
    )

    page = say_on_page(page, "今天买了0.02 BTC")

    (said,) = errors(page, exchange_key(1))
    assert said.startswith("The model gave no usable reply while")
