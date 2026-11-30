"""这个文件测记录 `evals/RESULTS.md` 里「两种读法并排比较」那一节，是不是成绩文件算出来的。

记录里有调试集两份成绩（一份清单、先拆分）的两张表、规则挑中的读法、每句怎么拆。
还有拆分退回时第一块缺的是什么。以及一份清单那份和第一轮同提示词那份的对比。
这些都用成绩文件重新算一遍，必须原样写在记录里。记录还得写明没取得第二个模型。
只有规则挑了先拆分，才跑最终考题集；挑一份清单，最终集那份仍是第一轮的。
两个模型比较的两份、第四轮提示词实验的一份最终集成绩，按文件名不计在内。
它们不属于读法实验。本文件存在是为了防止记录被手改或过时。不调用真模型。
"""

from __future__ import annotations

from evals.compare import row_of, rows_markdown
from evals.compare_methods import (
    MethodRow,
    choose_method,
    method_choice_markdown,
    method_markdown,
    method_row,
    missed_pieces_markdown,
    split_markdown,
)
from evals.methods import Method, method_of
from evals.records import read_results
from evals.run import RESULTS_DIR
from evals.same_replies import compare_markdown, compare_runs

RECORD = RESULTS_DIR.parent / "RESULTS.md"
ONE_LIST = "run-20261009T055241Z-debug-first.jsonl"
SPLIT_FIRST = "run-20261009T055442Z-debug-first-split_first.jsonl"
# 第一轮实验用 `first` 跑的调试集那份和最终集那份。
EARLIER = "run-20261009T023225Z-debug-first.jsonl"
EARLIER_FINAL = "run-20261009T030436Z-final-first.jsonl"
# 两个模型比较时的最终集成绩，每个模型一份。
SECOND_MODEL_FINALS = (
    "run-20261013T093036Z-final-first.jsonl",
    "run-20261013T100136Z-final-first.jsonl",
)
# 第四轮提示词实验的最终集成绩，用的是它的规则挑中的候选版。
PROMPT_FOUR_FINAL = "run-20261019T111751Z-final-fourth.jsonl"


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def rows() -> list[MethodRow]:
    return [
        method_row(read_results(RESULTS_DIR / name), f"evals/results/{name}")
        for name in (ONE_LIST, SPLIT_FIRST)
    ]


def test_the_two_runs_read_each_way_once_with_the_same_prompt_model_and_commit() -> None:
    """两份成绩一份用一份清单读、一份用先拆分读。相同的有考题集及其指纹、提示词版本和内容。
    还有回话表格、提交号、模型及指纹、服务器版本、参数；代码目录都干净。
    """
    heads = [read_results(RESULTS_DIR / name).run for name in (ONE_LIST, SPLIT_FIRST)]

    assert [method_of(head) for head in heads] == [Method.ONE_LIST, Method.SPLIT_FIRST]
    shared = (
        "set",
        "set_sha256",
        "prompt",
        "prompt_content_sha256",
        "reply_table_sha256",
        "commit",
        "worktree_clean",
        "model",
        "model_fingerprint",
        "server_version",
        "parameters",
    )
    for key in shared:
        assert heads[0][key] == heads[1][key], key
    assert heads[0]["worktree_clean"] is True
    assert (heads[0]["set"], heads[0]["prompt"]) == ("debug", "first")


def test_the_comparison_and_the_pick() -> None:
    """两种读法的比较表和规则挑中的读法，都原样写在记录里。"""
    compared = rows()

    assert method_markdown(compared) in record()
    assert method_choice_markdown(choose_method(compared)) in record()


def test_how_each_passage_was_split_and_the_pieces_missed() -> None:
    """每句话怎么拆的那张表，和拆分退回时缺的第一块的表，都原样写在记录里。"""
    one = read_results(RESULTS_DIR / ONE_LIST)
    split = read_results(RESULTS_DIR / SPLIT_FIRST)

    assert split_markdown(one, split) in record()
    assert missed_pieces_markdown(split) in record()


def test_the_one_list_run_against_the_first_experiments_run() -> None:
    """一份清单那份成绩和第一轮同一提示词那份的逐句对比，原样写在记录里。"""
    compared = compare_runs(
        read_results(RESULTS_DIR / EARLIER), read_results(RESULTS_DIR / ONE_LIST)
    )

    assert compare_markdown(compared) in record()


def test_the_final_set_was_run_only_if_the_rule_picked_split_first() -> None:
    """规则挑一份清单时，最终集的成绩只有第一轮那一份（不计两个模型比较和第四轮的）。

    记录里写着这一轮没跑最终集。规则挑先拆分时，另有一份最终集成绩，读法是先拆分。
    """
    picked = choose_method(rows()).method
    finals = sorted(
        path.name
        for path in RESULTS_DIR.glob("*.jsonl")
        if read_results(path).run.get("set") == "final"
        and path.name not in SECOND_MODEL_FINALS
        and path.name != PROMPT_FOUR_FINAL
    )

    if picked is Method.ONE_LIST:
        assert finals == [EARLIER_FINAL]
        final = row_of(read_results(RESULTS_DIR / EARLIER_FINAL), f"evals/results/{EARLIER_FINAL}")
        assert rows_markdown([final]) in record()
        assert "### The final set\n\nNot run in this experiment." in record()
    else:
        later = [name for name in finals if name != EARLIER_FINAL]
        assert len(later) == 1
        assert method_of(read_results(RESULTS_DIR / later[0]).run) is Method.SPLIT_FIRST


def test_the_record_says_the_second_model_was_not_obtained() -> None:
    """记录里写明没有取得第二个模型：这台机器上只有一个模型。"""
    assert "### A second model\n\nNot obtained: this machine has one model" in record()
