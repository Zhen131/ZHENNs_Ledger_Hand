"""这个文件测记录 `evals/RESULTS.md` 里「两个模型并排比较」那一节，是不是成绩文件算出来的。

记录里，调试、最终、语音三个考题集各有两个模型的比较表。
还有 `qwen2.5:7b` 和它更早成绩的逐句对比，以及 `qwen3-vl:8b` 换一个参数的比较。
这些都用下面点名的成绩文件重新算一遍，必须原样写在记录里。
只读点名的文件，不扫整个成绩文件夹，所以以后为别的目的跑的成绩不会影响这里。
每份成绩的第一行必须写明它是哪个模型、哪个考题集、用的什么提示词和条件。
模型指纹是否和模型服务器列出的一致，由人手工核，这里没有测试去问服务器。不调用真模型。
"""

from __future__ import annotations

import pytest

from evals.compare import row_of, rows_markdown
from evals.compare_models import comparison_markdown
from evals.records import Results, read_results
from evals.run import RESULTS_DIR
from evals.same_replies import compare_markdown, compare_runs

RECORD = RESULTS_DIR.parent / "RESULTS.md"
HEADING = "## 2026-10-13: second model, `qwen2.5:7b` and `qwen3-vl:8b`"
FIRST_MODEL = "qwen2.5:7b"
SECOND_MODEL = "qwen3-vl:8b"
FINGERPRINTS = {
    FIRST_MODEL: "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e",
    SECOND_MODEL: "901cae73216286ea8c5aba8b46d307ff7188f737285ec500c795a12f05225d28",
}
# 每个考题集的两份成绩：先是第一个模型的，再是第二个模型的。
RUNS = {
    "debug": (
        "run-20261013T092724Z-debug-first.jsonl",
        "run-20261013T093206Z-debug-first.jsonl",
    ),
    "final": (
        "run-20261013T093036Z-final-first.jsonl",
        "run-20261013T100136Z-final-first.jsonl",
    ),
    "voice": (
        "run-20261013T092941Z-voice-first.jsonl",
        "run-20261013T095344Z-voice-first.jsonl",
    ),
}
# 第二轮实验的调试集成绩，和第一轮实验的最终集成绩。
# 它们是第一个模型更早的成绩，提示词和读法相同。
EARLIER = {
    "debug": "run-20261009T055241Z-debug-first.jsonl",
    "final": "run-20261009T030436Z-final-first.jsonl",
}
# 第二个模型在调试集上换参数的比较。每个文件配上它比上面那份多换的那个参数。
PARAMETER_RUNS = (
    ("run-20261013T101512Z-debug-first.jsonl", "max_reply_tokens"),
    ("run-20261013T105345Z-debug-first.jsonl", "max_reply_tokens"),
)


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def results(name: str) -> Results:
    return read_results(RESULTS_DIR / name)


def every_run() -> list[tuple[str, str, str]]:
    """比较里的每份成绩：它的文件、它跑的考题集和模型。"""
    named = [
        (name, chosen, model)
        for chosen, pair in RUNS.items()
        for name, model in zip(pair, (FIRST_MODEL, SECOND_MODEL), strict=True)
    ]
    named += [(name, "debug", SECOND_MODEL) for name, _ in PARAMETER_RUNS]
    return named


@pytest.mark.parametrize(("name", "chosen", "model"), every_run(), ids=lambda x: str(x))
def test_each_run_is_what_it_was_meant_to_be(name: str, chosen: str, model: str) -> None:
    """八份成绩每份都是该有的样子：跑完了、没有只跑部分句子、模型和指纹对、考题集对。
    最终集才开最终考试开关；提示词 `first`、一份清单读法；代码目录干净；服务器在本机。
    提示词内容和回话表格同第二轮；调试集和最终集的文件内容同更早的成绩。
    """
    run = results(name)
    head = run.run

    assert run.end is not None
    assert "only" not in head
    assert (head["model"], head["model_fingerprint"]) == (model, FINGERPRINTS[model])
    assert (head["set"], head["final_exam_switch"]) == (chosen, chosen == "final")
    assert (head["prompt"], head["method"]) == ("first", "one_list")
    assert head["worktree_clean"] is True
    assert head["base_url"] == "http://127.0.0.1:11434"
    shared = results(EARLIER["debug"]).run
    for key in ("prompt_content_sha256", "reply_table_sha256"):
        assert head[key] == shared[key], key
    if chosen in EARLIER:
        assert head["set_sha256"] == results(EARLIER[chosen]).run["set_sha256"]


def test_every_run_of_the_matrix_has_the_same_parameters() -> None:
    """三个考题集、两个模型共六份成绩，参数都完全相同。"""
    heads = [results(name).run for pair in RUNS.values() for name in pair]

    assert all(head["parameters"] == heads[0]["parameters"] for head in heads)


def test_each_parameter_comparison_changes_one_parameter_of_the_second_models_debug_run() -> None:
    """第二个模型换参数的两份成绩，和它的调试集成绩相比，正好只有 `max_reply_tokens` 不同。"""
    base = results(RUNS["debug"][1]).run["parameters"]
    assert isinstance(base, dict)

    for name, parameter in PARAMETER_RUNS:
        changed = results(name).run["parameters"]
        assert isinstance(changed, dict)
        differing = sorted(key for key in {*base, *changed} if base.get(key) != changed.get(key))
        assert differing == [parameter], name


@pytest.mark.parametrize("chosen", list(RUNS))
def test_the_record_shows_the_comparison_of_each_set(chosen: str) -> None:
    """每个考题集（调试、最终、语音）两个模型的比较，原样写在记录里。"""
    first, second = RUNS[chosen]
    text = comparison_markdown(
        results(first),
        results(second),
        (f"evals/results/{first}", f"evals/results/{second}"),
    )

    assert text in record()


@pytest.mark.parametrize("chosen", list(EARLIER))
def test_the_record_shows_the_first_model_against_its_earlier_run(chosen: str) -> None:
    """第一个模型这次的成绩和它更早的成绩（调试集、最终集）的逐句对比，原样写在记录里。"""
    compared = compare_runs(results(EARLIER[chosen]), results(RUNS[chosen][0]))

    assert compare_markdown(compared) in record()


def test_the_record_shows_each_parameter_comparison_beside_the_run_it_changes() -> None:
    """换参数的每组比较是一张两行的表，原样写在记录里。

    一行是第二个模型的调试集成绩，一行是换了参数的那份。
    """
    base = RUNS["debug"][1]

    for name, _ in PARAMETER_RUNS:
        rows = [row_of(results(each), f"evals/results/{each}") for each in (base, name)]
        assert rows_markdown(rows) in record()


def test_the_section_is_in_the_record_after_every_earlier_one() -> None:
    """这一节的标题在记录里只出现一次，而且排在更早的三节之后。"""
    text = record()

    assert text.count(HEADING) == 1
    earlier = (
        "## 2026-10-05: baseline",
        "## 2026-10-09: prompt experiment one",
        "## 2026-10-09: prompt experiment two",
    )
    assert all(text.index(heading) < text.index(HEADING) for heading in earlier)
