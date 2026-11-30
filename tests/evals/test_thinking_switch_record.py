"""这个文件测成绩记录里「思考开关」那一节。写的要和成绩文件算出来的一样，设置里的默认值也要一样。
`qwen3-vl:8b` 把思考关掉，各量了 debug 集和 voice 集，和第二个模型对比里同一套考题的那次对照。
那次没有发 `think` 这一项。对照要重算一遍，在记录里逐字对上；只读点名的成绩文件。
规则是量之前定好的，这里用 debug 集那两次的汇总再用一遍。
它给出的默认值，要等于设置里用的默认值。
规则保持 `model` 时，记录里要写明没做保底那次量分。这里不调用模型。
"""

from __future__ import annotations

import json
from collections.abc import Mapping

import pytest

from evals.compare_models import comparison_markdown
from evals.records import Results, read_results
from evals.run import RESULTS_DIR
from evals.summarize import summary_path
from ledger_hand.settings import ABOUT, DEFAULT_THINK, Thinking, Variable
from tests.evals.test_model_comparison_record import RUNS as SECOND_MODEL_RUNS
from tests.evals.test_prompt_experiment_four_record import HEADING as FOUR_HEADING

RECORD = RESULTS_DIR.parent / "RESULTS.md"
HEADING = "## 2026-10-19: the thinking switch, `qwen3-vl:8b`"
MODEL = "qwen3-vl:8b"
FINGERPRINT = "901cae73216286ea8c5aba8b46d307ff7188f737285ec500c795a12f05225d28"
PARAMETER = "think"
# 每套考题集的两次成绩文件：先是没发 think 的更早那次，再是把思考关掉的这次。
RUNS: Mapping[str, tuple[str, str]] = {
    "debug": (SECOND_MODEL_RUNS["debug"][1], "run-20261019T122846Z-debug-first.jsonl"),
    "voice": (SECOND_MODEL_RUNS["voice"][1], "run-20261019T123144Z-voice-first.jsonl"),
}
# 规则拿来判断的考题集是 debug；voice 集只摆出来看。
JUDGED = "debug"
# 默认模型关掉思考后的保底那次量分，只有规则给出「关」时才做。
GUARD: tuple[str, str] | None = None
BASELINE_FILE = "run-20261005T150537Z-debug-first.jsonl"
NOT_RUN = "### The guard run\n\nNot run: "


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def section() -> str:
    """取出思考开关在记录里的那一节：从它的标题起，到下一个二级标题前。"""
    text = record()
    start = text.index(HEADING)
    end = text.find("\n## ", start + len(HEADING))
    return text[start:] if end == -1 else text[start:end]


def results(name: str) -> Results:
    return read_results(RESULTS_DIR / name)


def whole_right(name: str) -> int:
    """从存好的汇总里读出「全部要计分的句子」完整对的笔数（`whole_right`）。"""
    summary = json.loads(summary_path(RESULTS_DIR / name).read_text(encoding="utf-8"))
    return int(summary["groups"]["all scored sentences"]["whole_right"])


def ruled() -> Thinking:
    """规则给出的默认值：关掉思考完整对的笔数不比不发 `think` 少，就是关，否则仍是 `model`。"""
    before, off = RUNS[JUDGED]
    return Thinking.OFF if whole_right(off) >= whole_right(before) else Thinking.MODEL


@pytest.mark.parametrize("chosen", list(RUNS))
def test_each_run_with_thinking_off_is_what_it_was_meant_to_be(chosen: str) -> None:
    """debug、voice 两套各一份关掉思考的成绩文件，开头都和预期一致。

    模型和指纹、考题集、提示词、读法都对，工作区干净；除了 `think` 是关，参数和更早那次一样。
    """
    before_name, off_name = RUNS[chosen]
    run, before = results(off_name), results(before_name)
    head, earlier = run.run, before.run

    assert run.end is not None
    assert "only" not in head
    assert (head["model"], head["model_fingerprint"]) == (MODEL, FINGERPRINT)
    assert (earlier["model"], earlier["model_fingerprint"]) == (MODEL, FINGERPRINT)
    assert (head["set"], head["prompt"], head["final_exam_switch"]) == (chosen, "first", False)
    assert head["method"] == "one_list"
    assert head["worktree_clean"] is True
    assert head["base_url"] == "http://127.0.0.1:11434"
    for key in ("server_version", "set_sha256", "prompt_content_sha256", "reply_table_sha256"):
        assert head[key] == earlier[key], key
    parameters, earlier_parameters = head["parameters"], earlier["parameters"]
    assert isinstance(parameters, dict) and isinstance(earlier_parameters, dict)
    assert PARAMETER not in earlier_parameters
    assert parameters == {**earlier_parameters, PARAMETER: Thinking.OFF.value}


@pytest.mark.parametrize("chosen", list(RUNS))
def test_the_record_names_the_commit_each_run_was_made_at(chosen: str) -> None:
    """记录那一节里，每套考题集关掉思考那次的提交号（前 7 位）都写着。"""
    commit = str(results(RUNS[chosen][1]).run["commit"])

    assert f"| {chosen} set, `{MODEL}`, thinking off | `{commit[:7]}` |" in section()


@pytest.mark.parametrize("chosen", list(RUNS))
def test_the_record_shows_each_set_with_thinking_not_sent_and_off(chosen: str) -> None:
    """记录那一节里有每套考题集「不发 `think`」和「关」两次的对比，和从成绩文件重算的一样。"""
    before, off = RUNS[chosen]
    shown = comparison_markdown(
        results(before),
        results(off),
        (f"evals/results/{before}", f"evals/results/{off}"),
        PARAMETER,
    )

    assert shown in section()


def test_the_default_is_the_one_the_rule_gives() -> None:
    """设置里思考开关的默认值，等于规则从 debug 集两次成绩得出的值。"""
    assert DEFAULT_THINK is ruled()


def test_the_guard_run_was_made_only_when_the_rule_gave_off() -> None:
    """保底那次量分只在规则给出「关」时做，那时记录里没有说没跑的那段。

    规则保持 `model` 时没有这份文件，说没跑的那段（`NOT_RUN`）恰好出现 1 次。
    """
    if ruled() is Thinking.MODEL:
        assert GUARD is None
        assert section().count(NOT_RUN) == 1
        return
    assert GUARD is not None
    assert NOT_RUN not in section()


def test_the_record_names_the_numbers_the_rule_was_applied_to_and_what_it_gave() -> None:
    """记录那一节里写着规则用到的两个数，和规则给出的默认值。

    两个数是 debug 集上不发和关各完整对多少笔。
    """
    before, off = RUNS[JUDGED]
    summary = json.loads(summary_path(RESULTS_DIR / off).read_text(encoding="utf-8"))
    trades = summary["groups"]["all scored sentences"]["gold_trades"]
    gave = ruled().value

    assert f"| debug | {whole_right(before)} of {trades} | {whole_right(off)} of {trades} |" in (
        section()
    )
    assert f"so the default {'stays' if ruled() is Thinking.MODEL else 'becomes'} {gave}" in (
        section()
    )


def test_the_settings_say_the_default_was_measured_and_where() -> None:
    """设置里解释思考开关默认值的那段话，以默认值开头（现在是 `Model:`）。

    话里点名 `evals/RESULTS.md` 和这一节的标题，说明出处。
    """
    reason = ABOUT[Variable.THINK].reason

    assert HEADING.removeprefix("## ") in reason
    assert "evals/RESULTS.md" in reason
    assert reason.startswith(f"{DEFAULT_THINK.value.capitalize()}:")


def test_the_section_stands_once_after_prompt_experiment_four() -> None:
    """这一节的标题在记录里只出现一次，而且排在提示词实验四那一节后面。"""
    text = record()

    assert text.count(HEADING) == 1
    assert text.index(FOUR_HEADING) < text.index(HEADING)


def test_the_section_names_no_baseline_file_and_no_earlier_heading_as_a_heading() -> None:
    """这一节里没有出现基线那个成绩文件的文件名，标题行之后也没有别的二级标题。"""
    text = section()

    assert BASELINE_FILE not in text
    for line in text.splitlines()[1:]:
        if line.startswith("## "):
            pytest.fail(f"another heading of two marks inside the section: {line}")
