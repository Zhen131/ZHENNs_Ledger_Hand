"""这个文件测「问账本」和「改买卖」两种量分。它们遇到指定了考试账本和哪一半的考题集，怎么跑。

指定 `"book": "exam"` 的考题集在考试账本上跑，改动也对着考试账本里的买卖判。
锁起来的那一半只打印各种判分结果的个数。不打印任何一句话或编号，还往跑分记录里加一行。
它存在是为了防止锁起来的考题漏到屏幕或成绩文件里。用替身模型，不调用真模型。
"""

from __future__ import annotations

import io
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

import evals.ask_run as ask_run
import evals.edit_run as edit_run
import evals.run_file as run_file
from evals.ask_set import load_ask_set
from evals.edit_set import Outcome, Verdict, expected_trade, judge_edit, load_edit_set
from evals.exam_book import EXAM_TRADES
from evals.run import Backend
from ledger_hand.core.ledger_records import TradeFilter
from ledger_hand.ports import ChatItem, ModelParameters, ToolCall, ToolReply, ToolResult, ToolSpec
from tests.fakes.scripted_model import scripted_record

SPOKEN = Path(__file__).resolve().parents[2] / "evals" / "sets" / "spoken"


class _SameEveryTurn:
    """替身模型：先调用一次工具，工具结果回来后只说一句话。"""

    def __init__(self, call: ToolCall) -> None:
        self._call = call

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        if items and isinstance(items[-1], ToolResult):
            return ToolReply(text="Here it is.", calls=(), record=scripted_record())
        return ToolReply(text="", calls=(self._call,), record=scripted_record())


def _run(
    measure: str, set_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, list[dict[str, object]], Path]:
    module = ask_run if measure == "ask" else edit_run
    call = (
        ToolCall(name="get_positions", arguments={})
        if measure == "ask"
        else ToolCall(name="propose_trade_delete", arguments={"asset": "SOL"})
    )
    root = tmp_path / "repo"
    (root / "evals" / "sets").mkdir(parents=True)
    set_file = root / "evals" / "sets" / set_name
    shutil.copyfile(SPOKEN / set_name, set_file)
    results = root / "evals" / "tool_results"
    log = tmp_path / "hidden-runs.log"
    backend = Backend(
        model=_SameEveryTurn(call),  # type: ignore[arg-type]
        name="stand-in",
        fingerprint="-",
        server_version="-",
        base_url="-",
        parameters={},
    )
    monkeypatch.setattr(module, "REPO_ROOT", root)
    monkeypatch.setattr(module, "TOOL_RESULTS_DIR", results)
    monkeypatch.setattr(module, "local_backend", lambda _name: backend)
    monkeypatch.setattr(module, "load_assistant_steps", lambda: 6)
    monkeypatch.setattr(run_file, "REPO_ROOT", root)
    monkeypatch.setattr(run_file, "HIDDEN_LOG", log)
    out = io.StringIO()
    assert module.main(["--set", str(set_file)], out=out) == 0
    (written,) = results.glob("*.jsonl")
    lines = [json.loads(line) for line in written.read_text("utf-8").splitlines()]
    return out.getvalue(), lines, log


def _entries(set_name: str) -> list[dict[str, object]]:
    data = json.loads((SPOKEN / set_name).read_text("utf-8"))
    groups = data.get("groups")
    return [entry for group in groups for entry in group] if groups else data["sentences"]


@pytest.mark.parametrize(
    ("measure", "set_name"),
    [("ask", "spoken-asks-hidden.json"), ("edit", "spoken-edits-hidden.json")],
)
def test_a_hidden_half_prints_totals_alone_and_is_logged(
    measure: str, set_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """锁起来的那一半（问账本、改买卖各一份）：打印的内容里没有句子或编号，只说是总数。

    成绩文件只有条件行和结束行，里面写明考试账本和锁起来；跑分记录加一行，总数等于句子数。
    """
    printed, lines, log = _run(measure, set_name, tmp_path, monkeypatch)

    leaked = [
        str(entry["id"])
        for entry in _entries(set_name)
        if str(entry["id"]) in printed or str(entry["text"]) in printed
    ]
    # 只留个数：断言失败时，pytest 会把列表里的编号打印出来。
    leaks = len(leaked)
    assert leaks == 0, f"{leaks} sentences leaked"
    # 下面每项检查都先取成一个简单的值。
    # 断言失败时只显示这个值，不会显示打印内容、成绩文件的行或考题。
    says_totals_only = "totals only" in printed
    assert says_totals_only
    book_and_half = (lines[0]["book"], lines[0]["half"])
    assert book_and_half == ("exam", "hidden")
    records = [line["record"] for line in lines]
    assert records == ["run", "end"]
    (logged,) = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    names_a_results_file = str(logged["results"]).endswith(".jsonl")
    assert names_a_results_file
    logged_of, sentences = logged["totals"]["of"], len(_entries(set_name))
    assert logged_of == sentences


@pytest.mark.parametrize(
    ("measure", "set_name"),
    [("ask", "spoken-asks-practice.json"), ("edit", "spoken-edits-practice.json")],
)
def test_a_practice_half_prints_each_sentence_without_the_first_sentences_line(
    measure: str, set_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """练习那一半（问账本、改买卖各一份）：每一句都打印出来；不打印开头几句必须全对的通过线。

    也不写锁起来那一半的跑分记录。
    """
    printed, _, log = _run(measure, set_name, tmp_path, monkeypatch)

    assert all(f"| {entry['id']} |" in printed for entry in _entries(set_name))
    assert "Q1 to Q6" not in printed and "E1 to E3" not in printed
    assert not log.exists()


def test_a_set_naming_the_exam_book_is_run_against_it() -> None:
    """考题集指定了考试账本时，两种量分用的账本里都有 t-21 和 t-27。
    改买卖用的是考试账本的买卖。
    """
    asks = load_ask_set(SPOKEN / "spoken-asks-practice.json")
    edits = load_edit_set(SPOKEN / "spoken-edits-practice.json")

    for ledger in (ask_run._ledger(asks), edit_run._ledger(edits)):
        listed = {trade.id for trade in ledger.list_trades(TradeFilter()).trades}
        assert {"t-21", "t-27"} <= listed
    assert edit_run._book(edits) == dict(EXAM_TRADES)


def test_a_change_is_judged_against_the_exam_book() -> None:
    """改买卖对着考试账本判。E-05 要先问是哪一笔，问过后删掉 t-24 判「对」。

    E-07 标准答案里改后的那笔，成交价是 64500、成交金额是 64.5。
    """
    book = dict(EXAM_TRADES)
    edits = {one.id: one for one in load_edit_set(SPOKEN / "spoken-edits-practice.json").sentences}
    deleted = Outcome(asked_pick=True, sent_kind="delete", sent_trade="t-24", ending="sent")
    changed = expected_trade(edits["E-07"].gold, book)

    assert judge_edit(edits["E-05"].gold, deleted, book) is Verdict.RIGHT
    assert changed is not None
    assert (str(changed.price), str(changed.total)) == ("64500", "64.5")
