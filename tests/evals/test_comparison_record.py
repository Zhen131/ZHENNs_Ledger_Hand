"""这个文件测第一轮提示词实验的记录 `evals/RESULTS.md`：里面的比较表和成绩文件算出来的是否一致。

记录里有这些内容。调试集五个版本的两张表和规则挑中的版本，数字写法集的几张表。
还有两组换参数的比较，第一版和基准的逐句对比，以及最终考题集的那一次成绩。
这里只用 `evals/results/` 里的成绩文件重新算一遍，每一项都必须原样出现在记录里。
它存在是为了防止记录被手改，或者和成绩文件对不上。不调用真模型。
"""

from __future__ import annotations

from pathlib import Path

from evals.compare import Row, choice_markdown, choose, row_of, rows_markdown, writing_markdown
from evals.gold import Split, load_set
from evals.records import read_results
from evals.run import RESULTS_DIR
from evals.same_replies import compare_markdown, compare_runs
from evals.writings import WRITINGS_SET, coverage_markdown

RECORD = RESULTS_DIR.parent / "RESULTS.md"
# 规则比较的五份成绩，每个版本一份，次序同表。
MAIN = (
    "run-20261009T023225Z-debug-first.jsonl",
    "run-20261009T023459Z-debug-zero_shot.jsonl",
    "run-20261009T023708Z-debug-persona.jsonl",
    "run-20261009T023913Z-debug-stepwise.jsonl",
    "run-20261009T024223Z-debug-price_total.jsonl",
)
WRITINGS = (
    "run-20261009T024502Z-writings-first.jsonl",
    "run-20261009T024611Z-writings-zero_shot.jsonl",
    "run-20261009T024737Z-writings-persona.jsonl",
    "run-20261009T024858Z-writings-stepwise.jsonl",
    "run-20261009T025103Z-writings-price_total.jsonl",
)
# 每组换参数的比较：一份主成绩，和只换了一个参数的那一份。
PARAMETERS = (
    ("run-20261009T023225Z-debug-first.jsonl", "run-20261009T025243Z-debug-first.jsonl"),
    ("run-20261009T023913Z-debug-stepwise.jsonl", "run-20261009T025506Z-debug-stepwise.jsonl"),
)
BASELINE = "run-20261005T150537Z-debug-first.jsonl"
# 最终考题集的那一次成绩，用的是规则挑中的版本。
FINAL = "run-20261009T030436Z-final-first.jsonl"


def rows(names: tuple[str, ...]) -> list[Row]:
    return [row_of(read_results(RESULTS_DIR / name), f"evals/results/{name}") for name in names]


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def test_the_five_versions_on_the_debug_set_and_the_pick() -> None:
    """五份成绩依次是 `first`、`zero_shot`、`persona`、`stepwise`、`price_total`，都是调试集。
    它们的两张比较表和规则挑中的版本，都原样写在记录里。
    """
    main = rows(MAIN)

    assert [row.prompt for row in main] == [
        "first",
        "zero_shot",
        "persona",
        "stepwise",
        "price_total",
    ]
    assert {row.set for row in main} == {Split.DEBUG.value}
    assert rows_markdown(main) in record()
    assert choice_markdown(choose(main)) in record()


def test_the_runs_compared_share_every_condition_but_the_prompt() -> None:
    """调试集和数字写法集的十份成绩，模型、模型指纹、服务器版本、参数都相同。

    每份跑的时候代码目录都是干净的（没有未提交的改动）。
    """
    heads = [read_results(RESULTS_DIR / name).run for name in MAIN + WRITINGS]
    shared = ("model", "model_fingerprint", "server_version", "parameters", "worktree_clean")

    for key in shared:
        assert len({repr(head[key]) for head in heads}) == 1, key
    assert all(head["worktree_clean"] is True for head in heads)


def test_the_writings_set() -> None:
    """数字写法集五份成绩的成绩表、各写法对几笔的表、考题覆盖表，都原样写在记录里。"""
    runs = [(name.split("-")[-1].removesuffix(".jsonl"), name) for name in WRITINGS]
    results = [(prompt, read_results(RESULTS_DIR / name)) for prompt, name in runs]

    assert rows_markdown(rows(WRITINGS)) in record()
    assert writing_markdown(results) in record()
    assert coverage_markdown(load_set(WRITINGS_SET, Split.WRITINGS)) in record()


def test_each_parameter_comparison_beside_the_run_it_changes() -> None:
    """两组换参数的比较，每组两份成绩的提示词版本相同，两行的表原样写在记录里。"""
    for pair in PARAMETERS:
        before, after = rows(pair)
        assert before.prompt == after.prompt
        assert rows_markdown([before, after]) in record()


def test_the_first_prompt_against_the_baseline() -> None:
    """第一版提示词和基准成绩的逐句对比，原样写在记录里。"""
    compared = compare_runs(
        read_results(RESULTS_DIR / BASELINE), read_results(RESULTS_DIR / MAIN[0])
    )

    assert compare_markdown(compared) in record()


def test_the_final_exam_ran_the_picked_version_and_is_recorded() -> None:
    """最终考题集那份成绩：考题集是最终集，开了最终考试开关，版本是规则挑中的。
    它有结束行，成绩行原样写在记录里。
    """
    final = read_results(RESULTS_DIR / FINAL)
    picked = choose(rows(MAIN)).prompt

    assert (final.run["set"], final.run["final_exam_switch"]) == (Split.FINAL.value, True)
    assert final.run["prompt"] == picked
    assert final.end is not None
    assert rows_markdown(rows((FINAL,))) in record()


def test_every_run_named_here_is_in_the_results_directory() -> None:
    """这里点名的每一份成绩文件，都在成绩文件夹里。"""
    named = {*MAIN, *WRITINGS, BASELINE, FINAL, *(name for pair in PARAMETERS for name in pair)}

    assert all(Path(RESULTS_DIR / name).is_file() for name in named)
