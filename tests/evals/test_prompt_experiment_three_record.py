"""这个文件测成绩记录 `evals/RESULTS.md` 里「提示词实验三」那一节，写的数字和成绩文件算出来的一样。

那一节写了三套考题集（debug、voice、writings）上 `first` 和各候选版本的对比。
还写了选用规则对每个候选的结果，和 `first` 跟它更早成绩的逐句对照。
这里从点名的成绩文件重算一遍，要和记录逐字对上；只读点名的文件，不扫整个文件夹。
它存在是为了防止记录里的数字和成绩文件对不上。这里不调用模型，也不去问模型服务。
"""

from __future__ import annotations

import pytest

from evals.compare_sets import RULE, choice_markdown, choose, sets_markdown
from evals.records import Results, read_results
from evals.run import RESULTS_DIR
from evals.same_replies import compare_markdown, compare_runs
from tests.evals.test_run_versions import FIRST_CONTENT_SHA256

RECORD = RESULTS_DIR.parent / "RESULTS.md"
HEADING = (
    "## 2026-10-18: prompt experiment three, more examples for the owner's way of writing, "
    "`qwen2.5:7b`"
)
EARLIER_HEADING = "## 2026-10-13: second model, `qwen2.5:7b` and `qwen3-vl:8b`"
MODEL = "qwen2.5:7b"
FINGERPRINT = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
CANDIDATES = ("second", "third")
# 每套考题集的成绩文件，每个版本一份：先 first，再各候选。
RUNS = {
    "debug": {
        "first": "run-20261018T173752Z-debug-first.jsonl",
        "second": "run-20261018T174235Z-debug-second.jsonl",
        "third": "run-20261019T074847Z-debug-third.jsonl",
    },
    "voice": {
        "first": "run-20261018T174017Z-voice-first.jsonl",
        "second": "run-20261018T174449Z-voice-second.jsonl",
        "third": "run-20261019T075107Z-voice-third.jsonl",
    },
    "writings": {
        "first": "run-20261018T174114Z-writings-first.jsonl",
        "second": "run-20261018T174542Z-writings-second.jsonl",
        "third": "run-20261019T075208Z-writings-third.jsonl",
    },
}
# 这次实验在期末考集上跑的成绩文件。
# 规则选中的候选跑一份，规则一个也没选中就一份也没有。
FINALS: tuple[str, ...] = ()
NOT_RUN = "### The final set\n\nNot run: the rule picked no candidate."
# first 在每套考题集上更早的成绩文件。
# debug 集和 voice 集取自两个模型对比那次，writings 集取自第一次提示词实验。
EARLIER = {
    "debug": "run-20261013T092724Z-debug-first.jsonl",
    "voice": "run-20261013T092941Z-voice-first.jsonl",
    "writings": "run-20261009T024502Z-writings-first.jsonl",
}


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def results(name: str) -> Results:
    return read_results(RESULTS_DIR / name)


def every_run() -> list[tuple[str, str, str]]:
    """列出这次实验的每个成绩文件：文件名、跑的考题集、提示词版本。"""
    return [
        (name, chosen, prompt) for chosen, runs in RUNS.items() for prompt, name in runs.items()
    ]


@pytest.mark.parametrize(("name", "chosen", "prompt"), every_run(), ids=lambda x: str(x))
def test_each_run_is_what_it_was_meant_to_be(name: str, chosen: str, prompt: str) -> None:
    """九个成绩文件的开头都和预期一致：模型是 `qwen2.5:7b` 且指纹对，考题集和提示词版本对。

    期末考开关关着，工作区干净，参数和回复表同 debug 集更早那次，`first` 的提示词指纹钉死。
    """
    run = results(name)
    head = run.run
    base = results(EARLIER["debug"]).run

    assert run.end is not None
    assert "only" not in head
    assert (head["model"], head["model_fingerprint"]) == (MODEL, FINGERPRINT)
    assert (head["set"], head["prompt"], head["final_exam_switch"]) == (chosen, prompt, False)
    assert head["method"] == "one_list"
    assert head["worktree_clean"] is True
    assert head["base_url"] == "http://127.0.0.1:11434"
    assert head["parameters"] == base["parameters"]
    assert head["reply_table_sha256"] == base["reply_table_sha256"]
    assert head["set_sha256"] == results(EARLIER[chosen]).run["set_sha256"]
    if prompt == "first":
        assert head["prompt_content_sha256"] == FIRST_CONTENT_SHA256


def test_every_run_has_the_same_server_and_each_version_one_content() -> None:
    """九个成绩文件的模型服务版本都是 0.34.3；同一个提示词版本在三套考题集上内容指纹相同。"""
    heads = [results(name).run for name, _, _ in every_run()]

    assert {head["server_version"] for head in heads} == {"0.34.3"}
    for prompt in ("first", *CANDIDATES):
        contents = {results(runs[prompt]).run["prompt_content_sha256"] for runs in RUNS.values()}
        assert len(contents) == 1, prompt


@pytest.mark.parametrize("chosen", list(RUNS))
def test_the_record_shows_the_versions_on_each_set(chosen: str) -> None:
    """成绩记录里有每套考题集上三个版本的对比表，和从成绩文件重算的一样。"""
    runs = [(results(name), f"evals/results/{name}") for name in RUNS[chosen].values()]

    assert sets_markdown(runs) in record()


@pytest.mark.parametrize("candidate", CANDIDATES)
def test_the_record_shows_the_rule_applied_to_each_candidate(candidate: str) -> None:
    """成绩记录里有选用规则对候选（`second` 和 `third` 各一次）的结果，和重算的一样。"""
    runs = [results(each[name]) for each in RUNS.values() for name in ("first", candidate)]

    assert choice_markdown(choose(runs)) in record()


def section() -> str:
    """取出这次实验在记录里的那一节：从它的标题起，到下一个二级标题前。"""
    text = record()
    start = text.index(HEADING)
    end = text.find("\n## ", start + len(HEADING))
    return text[start:] if end == -1 else text[start:end]


def test_the_record_shows_the_rule_once_more_as_it_was_fixed() -> None:
    """选用规则的原文在这一节里出现的次数，等于 1 加候选的个数，这里是 3 次。"""
    assert section().count(RULE.rstrip("\n")) == 1 + len(CANDIDATES)


@pytest.mark.parametrize("chosen", list(EARLIER))
def test_the_record_shows_first_against_its_earlier_run(chosen: str) -> None:
    """成绩记录里有每套考题集上 `first` 这次和更早那次的逐句对照，和重算的一样。"""
    compared = compare_runs(results(EARLIER[chosen]), results(RUNS[chosen]["first"]))

    assert compare_markdown(compared) in record()


def test_the_section_stands_once_after_the_comparison_of_two_models() -> None:
    """这一节的标题在记录里只出现一次，而且排在两个模型对比那一节后面。"""
    text = record()

    assert text.count(HEADING) == 1
    assert text.index(EARLIER_HEADING) < text.index(HEADING)


def test_the_final_set_was_run_only_for_a_candidate_the_rule_picked() -> None:
    """期末考集的成绩文件个数等于规则选中的候选数，且不超过 1 个。

    规则一个也没选中时，这一节里说期末考集没跑的那段（`NOT_RUN`）恰好出现 1 次。
    """
    picked = [
        candidate
        for candidate in CANDIDATES
        if choose([results(each[n]) for each in RUNS.values() for n in ("first", candidate)]).picked
    ]

    assert len(FINALS) == len(picked) <= 1
    if not picked:
        assert section().count(NOT_RUN) == 1
