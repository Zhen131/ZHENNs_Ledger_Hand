"""这个文件测「提示词版本并排比较」，和从中挑出最好一版的固定规则。

规则用手造的几行，一步一步试；也从手写的成绩记录算出一行。不调用模型。
它存在是为了防止挑版本的顺序出错，或者把成绩记录算错。
"""

from __future__ import annotations

import dataclasses
import io
from pathlib import Path

import pytest

from evals import compare
from evals.compare import Row, choose
from evals.gold import DEBUG_SET, Split, load_set, trade_to_json
from evals.records import append_line, draft_to_json, read_results
from evals.writings import Writing
from tests.evals.builders import draft

BASE = Row(
    prompt="first",
    set="debug",
    results_file="evals/results/x.jsonl",
    sentences=26,
    well_formed=26,
    gold_trades=34,
    whole_right=29,
    one_trade=(13, 15),
    several_trades=(16, 19),
    missed=0,
    extra=0,
    made_up=(2, 140),
    no_trade=(3, 3),
    silent_wrong=2,
    total_as_price=2,
    half_copies_any=0,
    half_copies_not_right=0,
    time_in_another_language=2,
    cut_off_sentences=0,
    calls=30,
    seconds=123.7,
)


def row(prompt: str, **changes: object) -> Row:
    return dataclasses.replace(BASE, prompt=prompt, **changes)  # type: ignore[arg-type]


def test_step_one_the_most_whole_trades_right() -> None:
    """三个版本里 `persona` 整笔做对的最多（30，别的是 29），第 1 步就挑它。"""
    picked = choose([row("first"), row("persona", whole_right=30), row("stepwise")])

    assert (picked.prompt, picked.step) == ("persona", 1)


def test_step_two_the_fewest_wrong_values_with_no_issue() -> None:
    """整笔做对的一样多时，挑没人发现的错值最少的：`price_total` 是 0，别的是 2，第 2 步挑它。

    第 1 步的说明里列出了并列的三个版本。
    """
    rows = [row("first", silent_wrong=2), row("price_total", silent_wrong=0), row("zero_shot")]

    picked = choose(rows)

    assert (picked.prompt, picked.step) == ("price_total", 2)
    assert picked.steps[0] == (
        "Step 1, most whole trades right: `first`, `price_total`, `zero_shot`."
    )


def test_step_three_the_fewest_missed_and_extra() -> None:
    """前两步都并列时，挑漏记和多记加起来最少的：`persona` 是 0，第 3 步挑它。"""
    rows = [row("first", missed=1), row("persona", extra=0, missed=0), row("zero_shot", extra=2)]

    picked = choose(rows)

    assert (picked.prompt, picked.step) == ("persona", 3)


def test_step_four_keeps_first_unless_a_version_does_strictly_better() -> None:
    """五个版本三步都并列时，按固定顺序挑第一个，所以挑 `first`，在第 4 步。

    去掉 `first` 挑 `price_total`，再去掉它挑 `persona`，再去掉挑 `zero_shot`。
    """
    rows = [row(name) for name in ("stepwise", "zero_shot", "persona", "price_total", "first")]

    assert (choose(rows).prompt, choose(rows).step) == ("first", 4)
    assert choose(rows[:4]).prompt == "price_total"
    assert choose(rows[:3]).prompt == "persona"
    assert choose(rows[:2]).prompt == "zero_shot"


def test_a_later_version_comes_last_in_the_fixed_order() -> None:
    """固定顺序里没有的新版本排在后面。`later` 和 `stepwise` 并列时挑 `stepwise`。

    两个都是新版本时，按给出的顺序，挑 `later`。
    """
    assert choose([row("later"), row("stepwise")]).prompt == "stepwise"
    assert choose([row("later"), row("later_still")]).prompt == "later"


def test_the_rule_takes_one_debug_run_per_version() -> None:
    """规则只收调试集的成绩，每个版本一份。
    混进别的考题集的成绩、同一版有两份、一份都没有，各报一种 `ValueError`。
    """
    with pytest.raises(ValueError, match="debug set"):
        choose([row("first"), row("persona", set="writings")])
    with pytest.raises(ValueError, match="one run per version"):
        choose([row("first"), row("first")])
    with pytest.raises(ValueError, match="no run"):
        choose([])


def test_the_choice_is_written_with_every_step() -> None:
    """挑选结果的文字，开头写挑了哪个版本、在第几步定的，并逐步写出每一步的结果。"""
    text = compare.choice_markdown(choose([row("first"), row("persona", whole_right=30)]))

    assert text.startswith("Picked by the rule: `persona`, settled at step 1.")
    assert "- Step 1, most whole trades right: `persona`." in text


def test_the_tables_show_every_column_of_a_row() -> None:
    """`stepwise` 这一行在两张表里列出每一栏。第一张是技术、说明、各项对数和比例。
    第二张是各项个数，以及调用数 34、用时 123.7 秒和成绩文件名。
    """
    text = compare.rows_markdown([row("stepwise", cut_off_sentences=3, calls=34)])

    assert (
        "| `stepwise` | chain of thought | a step-by-step analysis written before the table "
        "| 26 / 26 (100.0%) | 29 / 34 (85.3%) | 13 / 15 (86.7%) | 16 / 19 (84.2%) | 0 | 0 "
        "| 2 / 140 (1.4%) | 3 / 3 (100.0%) |"
    ) in text
    assert "| `stepwise` | 2 | 2 | 0 | 0 | 2 | 3 | 34 | 123.7 | `evals/results/x.jsonl` |" in text


D07 = next(s for s in load_set(DEBUG_SET, Split.DEBUG) if s.id == "d07")


def results_with_calls(tmp_path: Path, finishes: list[str]) -> Path:
    path = tmp_path / "run.jsonl"
    append_line(path, {"record": "run", "set": "debug", "prompt": "stepwise"})
    made = draft(D07.text, side="buy")
    append_line(
        path,
        {
            "record": "sentence",
            "id": D07.id,
            "text": D07.text,
            "now": D07.now.isoformat(),
            "zone": D07.zone,
            "language": D07.language.value,
            "group": D07.group.value,
            "kind": None,
            "features": [],
            "gold": [trade_to_json(trade) for trade in D07.trades],
            "result": "extracted",
            "calls": [{"finish": finish} for finish in finishes],
            "drafts": [draft_to_json(made)],
            "copied": [{}],
            "issues": [],
            "seconds": 2.25,
        },
    )
    append_line(path, {"record": "end", "finished_at": "x", "seconds_this_session": 2.3})
    return path


def test_a_row_counts_calls_and_the_sentences_with_a_reply_cut_off(tmp_path: Path) -> None:
    """一句话调用了两次，其中一次因回复太长被截断。一行里调用数是 2，被截断的句子是 1。
    整笔做对 0、标准答案 1 笔、漏记 0、用时 2.2 秒（记录里是 2.25）。
    """
    path = results_with_calls(tmp_path, ["length_limit", "stopped"])

    made = compare.row_of(read_results(path), "evals/results/run.jsonl")

    assert (made.prompt, made.set, made.calls, made.cut_off_sentences) == (
        "stepwise",
        "debug",
        2,
        1,
    )
    assert (made.whole_right, made.gold_trades, made.missed, made.seconds) == (0, 1, 0, 2.2)


def test_the_script_prints_the_rows_and_the_choice(tmp_path: Path) -> None:
    """命令行给出一份成绩记录和 `--choose` 时，打印各行和挑选结果，返回 0。

    给的成绩文件不存在时返回 2。
    """
    path = results_with_calls(tmp_path, ["stopped"])
    out = io.StringIO()

    assert compare.main([str(path), "--choose"], out=out) == 0
    assert "Picked by the rule: `stepwise`, settled at step 1." in out.getvalue()
    assert compare.main([str(tmp_path / "none.jsonl")], out=io.StringIO()) == 2


def test_each_way_of_writing_has_a_line_per_run(tmp_path: Path) -> None:
    """数字写法那张表，每种写法一行、每个版本一列。这份记录里每种写法的得分都是 (0, 0)。"""
    results = read_results(results_with_calls(tmp_path, ["stopped"]))

    text = compare.writing_markdown([("first", results), ("stepwise", results)])

    assert text.splitlines()[0] == "| Way of writing | `first` | `stepwise` |"
    assert len(text.splitlines()) == 2 + len(Writing)
    assert compare.writing_scores(results) == {writing: (0, 0) for writing in Writing}
