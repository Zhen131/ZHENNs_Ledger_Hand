"""这个文件测助手的工具考题，和量「第一步对不对」的程序。

考题集有 19 句，在同一个固定时刻读。每句列出算对的第一步：清单里的几个工具，或者不用工具。
第一步要用的每个工具都在被接受的清单里，就算对。
一个工具也没要、而这被接受，也算对；参数不计。
应当抄下来的原话，和程序的判断怎么说，另外记在旁边。
量分程序每句只问一次模型，成绩写进它自己的文件夹。
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from evals import tool_run
from evals.run import Backend
from evals.tool_set import NO_TOOL, load_tool_set, markdown, score_first_step
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.scripted_model import ScriptedModel, scripted_record

SET = load_tool_set()
BY_ID = {sentence.id: sentence for sentence in SET.sentences}


def test_the_set_holds_nineteen_sentences_read_at_the_invented_moment() -> None:
    """考题集有 19 句，固定时刻是 2026-11-24 23:55（布达佩斯时区）。

    例如 `O2` 只接受不用工具，`R6` 接受不用工具或 `propose_trade_add`，`Q4` 要抄「10月6号」。
    """
    assert len(SET.sentences) == 19
    assert SET.now.isoformat() == "2026-11-24T23:55:00+01:00"
    assert SET.zone == "Europe/Budapest"
    assert BY_ID["O2"].accept == {NO_TOOL}
    assert BY_ID["R6"].accept == {NO_TOOL, "propose_trade_add"}
    assert BY_ID["Q4"].copied == ("10月6号",)


def test_a_step_with_every_call_accepted_is_right_whatever_its_arguments() -> None:
    """`Q4` 里模型调用了被接受的 `list_trades`，参数写成 2026-10-06，第一步判对，不管参数。

    但没抄「10月6号」这句原话，记下缺了它，程序的判断里有 `not_copied`。
    """
    calls = [ToolCall(name="list_trades", arguments={"period": "2026-10-06"})]

    step = score_first_step(BY_ID["Q4"], calls, "")

    assert step.right
    assert step.words_missing == ("10月6号",)
    assert step.refused and "not_copied" in step.refused[0]


def test_two_calls_are_right_only_when_both_are_accepted() -> None:
    """`Q1` 里先调 `get_period_summary` 再调 `list_trades` 判对。

    `list_trades` 加 `get_positions` 判错。
    """
    both = [
        ToolCall(name="get_period_summary", arguments={}),
        ToolCall(name="list_trades", arguments={}),
    ]
    one_wrong = [
        ToolCall(name="list_trades", arguments={}),
        ToolCall(name="get_positions", arguments={}),
    ]

    assert score_first_step(BY_ID["Q1"], both, "").right
    assert not score_first_step(BY_ID["Q1"], one_wrong, "").right


def test_no_call_is_right_only_where_no_tool_is_accepted() -> None:
    """一个工具也不用，只在这句接受「不用工具」时判对：`O3` 判对，`Q3` 判错。"""
    assert score_first_step(BY_ID["O3"], [], "I cannot place orders.").right
    assert not score_first_step(BY_ID["Q3"], [], "You hold BTC.").right


def test_the_table_counts_the_right_first_steps() -> None:
    """两句里 `O1` 对、`Q3` 错时，表里记下 2 句里第一步对了 1 句。

    `O1` 那一行的 `Right` 栏是 `yes`。
    """
    steps = [score_first_step(BY_ID["O1"], [], "Hi."), score_first_step(BY_ID["Q3"], [], "No.")]

    table = markdown(steps, {"model": "scripted", "prompt": "assistant-1"})

    assert "first step right on 1 of 2 sentences" in table
    assert "| O1 | no_tool | no_tool | yes |" in table


def test_the_runner_asks_once_a_sentence_and_writes_into_its_own_folder(tmp_path: Path) -> None:
    """假模型每次都只调 `get_positions`：19 句各问 1 次，共 19 次，只有 1 句判对。

    成绩文件每句一行、顺序同考题集；文件夹叫 `tool_results`；发给模型的话带固定时刻。
    """
    replies = [
        ToolReply(
            text="", calls=(ToolCall(name="get_positions", arguments={}),), record=scripted_record()
        )
    ] * len(SET.sentences)
    model = ScriptedModel(replies)
    backend = Backend(
        model=model,
        name="scripted",
        fingerprint="f",
        server_version="v",
        base_url="b",
        parameters={},
    )
    path = tmp_path / "run.jsonl"

    steps = tool_run.run("assistant-1", backend, tool_run.TOOL_SET, path)

    assert len(model.calls) == 19
    assert [step.right for step in steps].count(True) == 1
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["id"] for line in lines] == [sentence.id for sentence in SET.sentences]
    assert tool_run.TOOL_RESULTS_DIR.name == "tool_results"
    assert "2026-11-24 (Tuesday) 23:55" in model.calls[0].items[0].content  # type: ignore[union-attr]


def test_the_runner_refuses_a_cloud_plug_without_its_address_before_anything_is_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """连接方式选云端却没给地址时，量分程序在发出任何东西之前就拒绝，返回 2。

    提示里点名 `LEDGER_HAND_MODEL_URL`。
    """
    monkeypatch.setenv("LEDGER_HAND_MODEL_PLUG", "cloud")
    out = io.StringIO()

    assert tool_run.main([], out=out) == 2
    assert "LEDGER_HAND_MODEL_URL" in out.getvalue()
