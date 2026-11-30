"""这个文件测「提示词版本在各考题集上并排比较」。它也测挑出候选版的规则，用手造的几份成绩。

调试集上，`first` 把 d01 整笔读对，d24（闲聊）和 d29（不该记的）都没给草稿。
候选版把 d01 的看法写错、又没人发现，还给 d29 写了一份草稿。
语音集上，`first` 把 u02 的「20U」抄进数量栏，候选版读对；u08（不该记的）两版都没给草稿。
期望的数字按这些句子的标准答案手数。它存在是为了防止比较算错、规则挑错。不调用真模型。
"""

from __future__ import annotations

import inspect
import io
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from evals import compare_sets
from evals import run as runner
from evals.compare_sets import (
    FINAL_LINE,
    RULE,
    check_comparable,
    choice_markdown,
    choose,
    final_check,
    final_markdown,
    sets_markdown,
)
from evals.gold import DEBUG_SET, Split, load_set
from evals.methods import Method
from evals.records import Results, append_line
from evals.voice import VOICE_SET
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from tests.evals.test_run import D01, NOTHING
from tests.extraction.scripted_runs import row, table
from tests.fakes.scripted_model import ScriptedModel, Step

SENTENCES = {s.id: s for s in load_set(DEBUG_SET, Split.DEBUG) + load_set(VOICE_SET, Split.VOICE)}
END = {"record": "end", "finished_at": "2026-10-18T00:00:00+00:00"}
D01_HALF_OPINION = table(
    row(
        side="buy",
        coin="BTC",
        quantity="0.05 个 BTC",
        price="63,480",
        fee="1.6 USDT",
        time="昨晚 8 点 15 分",
        platform="币安",
        opinion="我觉得不亏",
    )
)
D29_ORDER = table(row(side="buy", coin="BTC", quantity="0.05 BTC", price="58,000"))
U02_AS_QUANTITY = table(
    row(
        side="buy",
        coin="ADA",
        quantity="20U",
        price="0.2968",
        fee="0.0673ADA",
        platform="OKX",
        opinion="还是想把平均成本拉下来",
    )
)
U02_RIGHT = table(
    row(
        side="buy",
        coin="ADA",
        price="0.2968",
        total="20U",
        fee="0.0673ADA",
        platform="OKX",
        opinion="还是想把平均成本拉下来",
    )
)


def line(name: str, step: Step, seconds: float) -> dict[str, object]:
    """造出句子 ``name`` 的成绩记录行：用假模型读一次，这一次得到 ``step``。"""
    sentence = SENTENCES[name]
    recorder = runner.RecordingModel(ScriptedModel([step]))
    result, trace = runner.read_passage(sentence, recorder, FIRST_PROMPT, Method.ONE_LIST)
    return runner.sentence_line(sentence, result, recorder.replies, seconds, trace)


def head(version: str, chosen: str = "debug", **changes: object) -> dict[str, object]:
    run: dict[str, object] = {
        "record": "run",
        "set": chosen,
        "set_sha256": chosen[0] * 64,
        "prompt": version,
        "prompt_content_sha256": version[0] * 64,
        "reply_table_sha256": "r" * 64,
        "method": "one_list",
        "commit": version[-1] * 40,
        "model": "model-a",
        "model_fingerprint": "f" * 64,
        "server_version": "0.0.1",
        "parameters": {"temperature": 0.0, "max_reply_tokens": 1024},
    }
    run.update(changes)
    return run


def results(
    run: Mapping[str, object],
    lines: Sequence[Mapping[str, object]],
    end: Mapping[str, object] | None = END,
) -> Results:
    return Results(run, tuple(lines), end, 0)


def debug_first(**changes: object) -> Results:
    lines = [line("d01", D01, 2.5), line("d24", NOTHING, 0.5), line("d29", NOTHING, 1.0)]
    return results(head("first", **changes), lines)


def debug_second(**changes: object) -> Results:
    lines = [line("d01", D01_HALF_OPINION, 3.0), line("d24", NOTHING, 0.5)]
    lines.append(line("d29", D29_ORDER, 1.5))
    return results(head("second", **changes), lines)


def voice_first(**changes: object) -> Results:
    lines = [line("u02", U02_AS_QUANTITY, 4.0), line("u08", NOTHING, 1.0)]
    return results(head("first", "voice", **changes), lines)


def voice_second(**changes: object) -> Results:
    lines = [line("u02", U02_RIGHT, 5.0), line("u08", NOTHING, 2.0)]
    return results(head("second", "voice", **changes), lines)


FILES = ("a.jsonl", "b.jsonl")


def debug_pair() -> list[tuple[Results, str]]:
    return [(debug_first(), FILES[0]), (debug_second(), FILES[1])]


# --- 一个考题集上并排比较 ------------------------------------------------------------


def test_the_runs_are_said_to_differ_in_the_version_only() -> None:
    """比较的第一句话说明：两份成绩的考题集、模型、读法、参数都相同，只有提示词版本不同。"""
    text = sets_markdown(debug_pair())

    assert text.startswith(
        "The runs share the set, the model, the way of reading a passage and every parameter; "
        "only the prompt version differs: `first`, `second`.\n"
    )


def test_the_scores_one_row_per_version_first_first() -> None:
    """成绩表每个版本一行。即使传进去时 `second` 在前，表里也是 `first` 排第一。

    `first` 整笔做对 1/1，`second` 是 0/1。
    """
    text = sets_markdown(list(reversed(debug_pair())))

    first = (
        "| `first` | 2 / 2 (100.0%) | 1 / 1 (100.0%) | 1 / 1 (100.0%) | 0 / 0 (-) | 0 | 0 "
        "| 0 / 2 (0.0%) | 1 / 1 (100.0%) |"
    )
    second = (
        "| `second` | 2 / 2 (100.0%) | 0 / 1 (0.0%) | 0 / 1 (0.0%) | 0 / 0 (-) | 0 | 0 "
        "| 0 / 2 (0.0%) | 1 / 1 (100.0%) |"
    )
    assert first in text and second in text
    assert text.index(first) < text.index(second)


def test_the_cost_with_seconds_per_sentence_and_the_longest_sentence() -> None:
    """开销表里 `first` 共 4.0 秒，每句 1.33 秒，最长一句 2.5 秒（d01）。

    `second` 有 1 个没人发现的错值，共 5.0 秒，每句 1.67 秒，最长 3.0 秒（d01）。
    """
    text = sets_markdown(debug_pair())

    # 每句秒数：4.0 / 3 和 5.0 / 3。只写了一半的看法是错值，又没有问题提示。
    assert "| `first` | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 3 | 4.0 | 1.33 | 2.5 | 2.5 (d01) |" in text
    assert "| `second` | 1 | 0 | 1 | 1 | 0 | 0 | 3 | 3 | 5.0 | 1.67 | 3.0 | 3.0 (d01) |" in text
    assert "| `a.jsonl` |" in text and "| `b.jsonl` |" in text


def test_each_field_right_of_the_pairs_for_each_version() -> None:
    """分栏表里每个版本各栏对了几个。买卖方向栏两版都是 1/1，看法栏 `first` 1/1、`second` 0/1。"""
    text = sets_markdown(debug_pair())

    assert "| Field | `first`, right / pairs | `second`, right / pairs |" in text
    assert "| side | 1 / 1 (100.0%) | 1 / 1 (100.0%) |" in text
    assert "| opinion | 1 / 1 (100.0%) | 0 / 1 (0.0%) |" in text


def test_only_the_sentences_that_differ_are_listed_with_the_checks_and_a_mark() -> None:
    """调试集只列两版有差别的句子和所有不该记的句子，3 句里列 d01、d29，d24 不列。

    d01 里 `second` 的看法栏错了，行尾标出 `second`；d29 列出 `second` 给的那份草稿。
    """
    text = sets_markdown(debug_pair())

    assert "the fields not right, and every sentence not to record (2 of 3):" in text
    assert (
        "| d01 | scored | extracted | extracted | 1 | 1 | 1 | 0 | - | 1.opinion:WRONG_SILENT "
        "| - | - | `second` |"
    ) in text
    assert (
        "| d29 | not_to_record | extracted | extracted | 0 | 1 | - | - | - | - | - | stopped | - |"
        in (text)
    )
    assert "| d24 |" not in text


def test_a_sentence_not_to_record_is_listed_even_when_the_versions_agree() -> None:
    """两版结果完全一样时，不该记的句子 d29 仍然列出，表里只有这一句。"""
    same = results(head("second"), debug_first().sentences)

    text = sets_markdown([(debug_first(), FILES[0]), (same, FILES[1])])

    assert "every sentence not to record (1 of 3):" in text
    assert (
        "| d29 | not_to_record | extracted | extracted | 0 | 0 | - | - | - | - | - | - | - |"
        in text
    )


def test_every_sentence_is_listed_for_the_voice_set_and_none_marked_when_none_fell() -> None:
    """语音集每一句都列出。u02 里 `first` 把「20U」抄进数量栏，判「编造」，`second` 读对。

    候选版没有少对，所以没有句子被标出。
    """
    text = sets_markdown([(voice_first(), FILES[0]), (voice_second(), FILES[1])])

    assert "Every sentence (2 of 2):" in text
    assert (
        "| u02 | scored | extracted | extracted | 1 | 1 | 0 | 1 "
        "| 1.quantity:MADE_UP, 1.total:LEFT_EMPTY_BY_MODEL, 1.price_currency:LEFT_EMPTY_BY_MODEL "
        "| - | - | - | - |"
    ) in text
    assert (
        "| u08 | not_to_record | extracted | extracted | 0 | 0 | - | - | - | - | - | - | - |"
        in (text)
    )


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"set": "voice"}, "differ in set"),
        ({"set_sha256": "t" * 64}, "differ in set_sha256"),
        ({"model": "model-b"}, "differ in model"),
        ({"model_fingerprint": "g" * 64}, "differ in model_fingerprint"),
        ({"server_version": "0.0.2"}, "differ in server_version"),
        ({"method": "split_first"}, "differ in method"),
        ({"parameters": {"temperature": 0.7, "max_reply_tokens": 1024}}, "differ in parameters"),
        ({"reply_table_sha256": "u" * 64}, "differ in reply_table_sha256"),
        ({"only": ["d01"]}, "ran only some sentences"),
        ({"prompt": "first"}, "two runs are of the same version"),
    ],
)
def test_runs_that_differ_in_more_than_the_version_are_refused_saying_in_what(
    changes: dict[str, object], said: str
) -> None:
    """第二份成绩只要有一处和第一份不同就被拒绝，报 `ValueError` 并说出差在哪。

    例如考题集、模型、读法、参数，或只跑了部分句子；最后一组是两份提示词版本相同。
    """
    with pytest.raises(ValueError, match=said):
        check_comparable([debug_first(), debug_second(**changes)])


def test_the_version_its_content_and_the_commit_may_differ() -> None:
    """提示词版本、提示词内容和提交号可以不同，这样的两份成绩可以比较。"""
    check_comparable([debug_first(), debug_second()])
    assert debug_first().run["commit"] != debug_second().run["commit"]


def test_a_run_that_did_not_finish_or_no_run_of_first_is_refused() -> None:
    """有一份没跑完时被拒绝，说它 `did not finish`。

    两份都不是 `first` 时也被拒绝，说没有 `first` 的成绩。
    """
    cut = results(head("second"), debug_second().sentences, None)

    with pytest.raises(ValueError, match="did not finish"):
        check_comparable([debug_first(), cut])
    with pytest.raises(ValueError, match="no run is of `first`"):
        check_comparable([debug_second(), debug_second(prompt="third")])


def test_runs_that_hold_different_sentences_are_refused() -> None:
    """两份成绩的句子不一样（一份只有两句、另一份有三句）时被拒绝，说句子不同。"""
    fewer = results(head("second"), debug_second().sentences[:2])

    with pytest.raises(ValueError, match="different sentences"):
        check_comparable([debug_first(), fewer])


def test_a_run_line_with_no_method_is_read_as_one_list() -> None:
    """旧成绩的第一行没写读法，当作一份清单读法；和一份清单的成绩比较不报错。"""
    older = debug_first()
    run = {key: value for key, value in older.run.items() if key != "method"}

    check_comparable([results(run, older.sentences), debug_second()])


# --- 挑选规则 ------------------------------------------------------------------------


def flat(text: str) -> str:
    return " ".join(text.replace("``", "`").split())


def test_the_rule_and_the_final_line_are_the_ones_the_module_says() -> None:
    """规则的文字 `RULE` 和最终线的文字 `FINAL_LINE`，都和 `compare_sets` 文件开头的说明一致。"""
    said = flat(inspect.getdoc(compare_sets) or "")

    assert flat(RULE) in said
    assert flat(FINAL_LINE) in said


def test_a_candidate_better_on_voice_but_worse_on_debug_is_not_picked() -> None:
    """候选版在语音集上更好、调试集上更差时不被挑中：五条里第 2、3 条不成立。

    第 2 条整笔做对 `first` 是 1、候选版是 0；第 3 条没人发现的错值是 0 和 1。
    """
    judged = choose([debug_first(), debug_second(), voice_first(), voice_second()])

    assert judged.candidate == "second"
    assert judged.conditions == (
        ("1. more whole trades right", "voice", 0, 1, True),
        ("2. no fewer whole trades right", "debug", 1, 0, False),
        ("3. no more wrong values with no issue", "debug", 0, 1, False),
        ("4. no more trades missed and extra", "debug", 0, 0, True),
        ("5. no more wrong values with no issue", "voice", 0, 0, True),
    )
    assert not judged.picked
    assert judged.beside == ()


def test_a_candidate_for_which_all_five_hold_is_picked() -> None:
    """调试集上和 `first` 一样、语音集上更好时，五条都成立，候选版被挑中。"""
    same = results(head("second"), debug_first().sentences)

    judged = choose([debug_first(), same, voice_first(), voice_second()])

    assert judged.picked
    assert [holds for *_, holds in judged.conditions] == [True] * 5


def test_one_more_whole_trade_on_voice_is_needed_not_an_equal_count() -> None:
    """语音集上整笔做对的只是和 `first` 一样多（都是 0）时，第 1 条不成立，不被挑中。"""
    same_voice = results(head("second", "voice"), voice_first().sentences)
    same_debug = results(head("second"), debug_first().sentences)

    judged = choose([debug_first(), same_debug, voice_first(), same_voice])

    assert judged.conditions[0][2:] == (0, 0, False)
    assert not judged.picked


def test_the_choice_prints_the_rule_the_conditions_and_the_verdict() -> None:
    """挑选结果的文字：先写规则，再列五条条件的表，最后写结论「没被挑中，第 2、3 条不成立」。"""
    text = choice_markdown(choose([debug_first(), debug_second(), voice_first(), voice_second()]))

    assert text.startswith("The rule, fixed before the first run it judges:\n\n" + RULE)
    assert "| Condition | Set | `first` | `second` | Holds |" in text
    assert "| 2. no fewer whole trades right | debug | 1 | 0 | no |" in text
    assert text.endswith("Not picked: `second`; conditions 2 and 3 do not hold.\n")


def test_the_writings_set_is_shown_beside_and_judged_by_none() -> None:
    """数字写法集只并排列出，不参与五条条件：它上面候选版更差，候选版照样被挑中。

    列出的三项（`first` 对候选版）：整笔做对 1 和 0，没人发现的错值 0 和 1，漏记多记 0 和 0。
    """
    writings_first = results(head("first", "writings"), [line("d01", D01, 1.0)])
    writings_second = results(head("second", "writings"), [line("d01", D01_HALF_OPINION, 1.0)])
    same = results(head("second"), debug_first().sentences)
    runs = [debug_first(), same, voice_first(), voice_second(), writings_first, writings_second]

    judged = choose(runs)
    text = choice_markdown(judged)

    assert judged.picked
    assert judged.beside == (
        ("Whole trades right", 1, 0),
        ("Wrong values with no issue", 0, 1),
        ("Trades missed and extra", 0, 0),
    )
    assert "The same counts on the writings set, judged by none of the conditions:" in text
    assert text.endswith("Picked: `second`; all five conditions hold.\n")


@pytest.mark.parametrize(
    ("runs", "said"),
    [
        (lambda: [debug_first(), debug_second()], "voice set"),
        (lambda: [voice_first(), voice_second()], "debug set"),
        (
            lambda: [debug_first(), debug_second(), voice_first(), voice_second(prompt="third")],
            "one candidate",
        ),
        (
            lambda: [debug_first(), debug_second(), voice_first(), voice_second(model="model-b")],
            "differ in model",
        ),
        (
            lambda: [
                debug_first(),
                debug_second(),
                voice_first(),
                voice_second(prompt_content_sha256="x" * 64),
            ],
            "differ in prompt_content_sha256",
        ),
        (lambda: [debug_first(), debug_first(), voice_first()], "two runs of `first`"),
    ],
)
def test_runs_the_rule_does_not_take_are_refused(runs: object, said: str) -> None:
    """规则不收的成绩组合，报 `ValueError` 并说出原因。六种情况各不同。

    只有调试集；只有语音集；候选版不止一个；两个集的模型不同；候选版提示词内容不同；有两份 `first`。
    """
    assert callable(runs)
    with pytest.raises(ValueError, match=said):
        choose(runs())


# --- 最终考题集 ----------------------------------------------------------------------


def final_pair(**changes: object) -> tuple[Results, Results]:
    earlier = results(head("first", "final", final_exam_switch=True), debug_first().sentences)
    later = results(
        head("second", "final", final_exam_switch=True, **changes), debug_second().sentences
    )
    return earlier, later


def test_the_final_line_holds_its_three_conditions_with_the_two_counts() -> None:
    """最终考试线有三条。整笔做对 `first` 1、候选版 0，不成立。漏记多记都是 0，成立。
    没人发现的错值 `first` 0、候选版 1，不成立。两份成绩相同时三条都成立。
    """
    earlier, later = final_pair()

    assert final_check(earlier, later) == (
        ("1. no fewer whole trades right", 1, 0, False),
        ("2. no more trades missed and extra", 0, 0, True),
        ("3. no more wrong values with no issue", 0, 1, False),
    )
    same = results(later.run, earlier.sentences)
    assert all(holds for *_, holds in final_check(earlier, same))


def test_the_final_line_counts_an_extra_draft_against_the_candidate() -> None:
    """候选版在 d01 多写了一份草稿时，第 2 条「漏记和多记」记为 1，不成立。"""
    earlier, _ = final_pair()
    d01 = json.loads(D01)["trades"][0]
    one_more = table(d01, row(side="buy", coin="BTC", quantity="0.05 个 BTC"))
    lines = [line("d01", one_more, 1.0), *earlier.sentences[1:]]
    later = results(head("second", "final", final_exam_switch=True), lines)

    checked = final_check(earlier, later)

    assert checked[1] == ("2. no more trades missed and extra", 0, 1, False)


def test_the_final_markdown_shows_the_tables_then_the_line() -> None:
    """最终考试的文字先列比较的表，再写最终线和结论：没通过，第 1、3 条不成立。"""
    earlier, later = final_pair()

    text = final_markdown((earlier, "evals/results/a.jsonl"), (later, "evals/results/b.jsonl"))

    assert text.startswith("The runs share the set")
    assert FINAL_LINE.rstrip("\n") in text
    assert "`second` against `first` in `evals/results/a.jsonl`:" in text
    assert "| 3. no more wrong values with no issue | 0 | 1 | no |" in text
    assert text.endswith("Not passed: `second`; conditions 1 and 3 do not hold.\n")


@pytest.mark.parametrize(
    ("pair", "said"),
    [
        (lambda: (final_pair()[1], final_pair()[0]), "earlier run is of `first`"),
        (lambda: (debug_first(), debug_second()), "not of the final set"),
        (lambda: final_pair(parameters={"temperature": 0.7}), "differ in parameters"),
    ],
)
def test_final_runs_that_cannot_be_held_to_the_line_are_refused(pair: object, said: str) -> None:
    """不能按最终线判的成绩被拒绝，三种情况各不同。

    前后两份次序反了；两份不是最终考题集；两份参数不同。
    """
    assert callable(pair)
    earlier, later = pair()
    with pytest.raises(ValueError, match=said):
        final_check(earlier, later)


# --- 命令行 --------------------------------------------------------------------------


def write(path: Path, run: Results) -> Path:
    append_line(path, run.run)
    for each in run.sentences:
        append_line(path, each)
    if run.end is not None:
        append_line(path, run.end)
    return path


def test_the_command_prints_the_comparison_the_choice_and_the_final_line(tmp_path: Path) -> None:
    """命令行三种用法各返回 0，打印的文字和对应函数的结果一致。

    用法是只比较、加 `--choose` 挑选、加 `--final` 判最终线。
    """
    one = write(tmp_path / "a.jsonl", debug_first())
    other = write(tmp_path / "b.jsonl", debug_second())
    voice = [
        write(tmp_path / "c.jsonl", voice_first()),
        write(tmp_path / "d.jsonl", voice_second()),
    ]
    earlier, later = final_pair()
    finals = [write(tmp_path / "e.jsonl", earlier), write(tmp_path / "f.jsonl", later)]

    out = io.StringIO()
    assert compare_sets.main([str(one), str(other)], out=out) == 0
    assert out.getvalue() == sets_markdown(debug_pair()) + "\n"

    out = io.StringIO()
    assert compare_sets.main(["--choose", str(one), str(other), *map(str, voice)], out=out) == 0
    judged = choose([debug_first(), debug_second(), voice_first(), voice_second()])
    assert out.getvalue() == choice_markdown(judged) + "\n"

    out = io.StringIO()
    assert compare_sets.main(["--final", *map(str, finals)], out=out) == 0
    assert out.getvalue() == final_markdown((earlier, "e.jsonl"), (later, "f.jsonl")) + "\n"


def test_the_command_says_when_it_cannot_read_or_compare(tmp_path: Path) -> None:
    """成绩文件读不了、两份是同一版本、`--final` 只给了一份，各返回 2 并打印原因。"""
    out = io.StringIO()
    assert compare_sets.main([str(tmp_path / "a"), str(tmp_path / "b")], out=out) == 2
    assert "cannot read" in out.getvalue()

    one = write(tmp_path / "a.jsonl", debug_first())
    out = io.StringIO()
    assert compare_sets.main([str(one), str(one)], out=out) == 2
    assert "cannot compare: two runs are of the same version" in out.getvalue()
    out = io.StringIO()
    assert compare_sets.main(["--final", str(one)], out=out) == 2
    assert "cannot compare: the final line takes two runs" in out.getvalue()
