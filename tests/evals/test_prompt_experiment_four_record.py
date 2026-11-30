"""这个文件测成绩记录 `evals/RESULTS.md` 里「提示词实验四」那一节，写的数字和成绩文件算出来的一样。

那一节写了三套考题集（debug、voice、writings）上各版本提示词的对比。
还写了选用规则的结果、提示词占去多少模型一次能读的长度，和期末考集的对比。
这里从点名的成绩文件重算一遍，要和记录逐字对上。
只读点名的那几个成绩文件，不扫整个文件夹，免得以后新跑的成绩文件把这里搅乱。
`first` 和 `third` 的成绩文件是提示词实验三的，这里沿用，没有重跑。
它存在是为了防止记录里的数字和成绩文件对不上。这里不调用模型，也不去问模型服务。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pytest

from evals.compare_sets import RULE, choice_markdown, choose, final_markdown, sets_markdown
from evals.records import Results, read_results
from evals.run import RESULTS_DIR
from ledger_hand.settings import ABOUT, Variable
from tests.evals.test_prompt_experiment_three_record import HEADING as THREE_HEADING
from tests.evals.test_prompt_experiment_three_record import RUNS as THREE_RUNS
from tests.evals.test_run_versions import FIRST_CONTENT_SHA256

RECORD = RESULTS_DIR.parent / "RESULTS.md"
HEADING = (
    "## 2026-10-19: prompt experiment four, new examples with English passages and Chinese "
    "numbers, `qwen2.5:7b`"
)
MODEL = "qwen2.5:7b"
FINGERPRINT = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
CANDIDATES = ("fourth",)
# `third` 只摆在旁边对照，不参与选用规则的任何一条。
SHOWN_ONLY = ("third",)
# 每套考题集的成绩文件，按对比表的顺序排：先 first，再只对照的版本，再各候选。
# first 和 third 的成绩文件是提示词实验三的。
RUNS: Mapping[str, Mapping[str, str]] = {
    "debug": {
        "first": THREE_RUNS["debug"]["first"],
        "third": THREE_RUNS["debug"]["third"],
        "fourth": "run-20261019T110619Z-debug-fourth.jsonl",
    },
    "voice": {
        "first": THREE_RUNS["voice"]["first"],
        "third": THREE_RUNS["voice"]["third"],
        "fourth": "run-20261019T110945Z-voice-fourth.jsonl",
    },
    "writings": {
        "first": THREE_RUNS["writings"]["first"],
        "third": THREE_RUNS["writings"]["third"],
        "fourth": "run-20261019T111040Z-writings-fourth.jsonl",
    },
}
# 这里每个成绩文件的参数和回复表，都要和这一份一样：debug 集上 first 的那次。
BASE = "run-20261013T092724Z-debug-first.jsonl"
# 最长的一段话有多少 token，数字取自设置里讲「一次能读的长度」的那段说明。
LONGEST_PASSAGE_TOKENS = 11_600
REUSED = (
    'In this section, "the run of `first` made in the same experiment" is each of the three '
    "runs of `first` made for prompt experiment three, reused here and not made again"
)
FACTS = (
    "The new examples were written after the errors of `first` on the voice set and after "
    "the errors of `second` and `third` on the debug and the writings set, so the scores of "
    "`fourth` on all three sets are not scores on passages it has not seen; the only passages "
    "it has not seen are those of the final set and of the owner's later use.",
    "`first` already gets every trade of the final set whole, so the final set can show only "
    "whether a candidate falls behind `first`, not whether it does better.",
)
# 这次实验在期末考集上跑的成绩文件。
# 规则选中、提示词又放得下的候选跑一份，没有这样的候选就一份也没有。
FINALS: tuple[str, ...] = ("run-20261019T111751Z-final-fourth.jsonl",)
NOT_RUN = "### The final set\n\nNot run: "
# 期末考集那次成绩要拿来对比的、更早的 first 的成绩文件。
EARLIER_FINAL = "run-20261013T093036Z-final-first.jsonl"


def record() -> str:
    return RECORD.read_text(encoding="utf-8")


def results(name: str) -> Results:
    return read_results(RESULTS_DIR / name)


def every_run() -> list[tuple[str, str, str]]:
    """列出这里点名的每个成绩文件：文件名、跑的考题集、提示词版本。"""
    return [
        (name, chosen, prompt) for chosen, runs in RUNS.items() for prompt, name in runs.items()
    ]


def section() -> str:
    """取出这次实验在记录里的那一节：从它的标题起，到下一个二级标题前。"""
    text = record()
    start = text.index(HEADING)
    end = text.find("\n## ", start + len(HEADING))
    return text[start:] if end == -1 else text[start:end]


@pytest.mark.parametrize(("name", "chosen", "prompt"), every_run(), ids=lambda x: str(x))
def test_each_run_is_what_it_was_meant_to_be(name: str, chosen: str, prompt: str) -> None:
    """九个成绩文件的开头都和预期一致：模型是 `qwen2.5:7b` 且指纹对，考题集和提示词版本对。

    期末考开关关着，工作区干净，参数和回复表同 `BASE`；`first` 的提示词内容指纹等于钉死的值。
    """
    run = results(name)
    head = run.run
    base = results(BASE).run

    assert run.end is not None
    assert "only" not in head
    assert (head["model"], head["model_fingerprint"]) == (MODEL, FINGERPRINT)
    assert (head["set"], head["prompt"], head["final_exam_switch"]) == (chosen, prompt, False)
    assert head["method"] == "one_list"
    assert head["worktree_clean"] is True
    assert head["base_url"] == "http://127.0.0.1:11434"
    assert head["parameters"] == base["parameters"]
    assert head["reply_table_sha256"] == base["reply_table_sha256"]
    assert head["set_sha256"] == results(THREE_RUNS[chosen]["first"]).run["set_sha256"]
    if prompt == "first":
        assert head["prompt_content_sha256"] == FIRST_CONTENT_SHA256


def test_the_runs_of_first_and_third_are_those_of_prompt_experiment_three() -> None:
    """三套考题集上，`first` 和 `third` 的成绩文件都是提示词实验三的那几个。"""
    for chosen, runs in RUNS.items():
        assert runs["first"] == THREE_RUNS[chosen]["first"]
        assert runs["third"] == THREE_RUNS[chosen]["third"]


def test_every_run_has_the_same_server_and_each_version_one_content() -> None:
    """九个成绩文件的模型服务版本只有一种；同一个提示词版本在三套考题集上内容指纹相同。"""
    heads = [results(name).run for name, _, _ in every_run()]

    assert len({head["server_version"] for head in heads}) == 1
    for prompt in ("first", *SHOWN_ONLY, *CANDIDATES):
        contents = {results(runs[prompt]).run["prompt_content_sha256"] for runs in RUNS.values()}
        assert len(contents) == 1, prompt


@pytest.mark.parametrize("chosen", list(RUNS))
def test_the_record_shows_the_versions_on_each_set(chosen: str) -> None:
    """记录那一节里有每套考题集上三个版本的对比表，和从成绩文件重算的一样。"""
    runs = [(results(name), f"evals/results/{name}") for name in RUNS[chosen].values()]

    assert sets_markdown(runs) in section()


@pytest.mark.parametrize("candidate", CANDIDATES)
def test_the_record_shows_the_rule_applied_to_each_candidate(candidate: str) -> None:
    """记录那一节里有选用规则对候选 `fourth` 的结果，和用它与 `first` 的成绩重算的一样。"""
    runs = [results(each[name]) for each in RUNS.values() for name in ("first", candidate)]

    assert choice_markdown(choose(runs)) in section()


def test_the_record_shows_the_rule_once_more_as_it_was_fixed() -> None:
    """选用规则的原文在记录那一节里出现的次数，等于 1 加候选的个数，这里是 2 次。"""
    assert section().count(RULE.rstrip("\n")) == 1 + len(CANDIDATES)


def test_the_record_says_why_the_runs_of_first_are_reused() -> None:
    """记录那一节里写明：`first` 的成绩文件是实验三的，沿用而没有重跑。"""
    assert REUSED in " ".join(section().split())


def test_the_record_states_the_two_facts_that_bear_on_every_number() -> None:
    """记录那一节里，影响每个数字的两条说明各至少出现 2 次。

    一条说新例子是看过错题才写的；一条说期末考集只能看候选有没有落后 `first`。
    """
    flat = " ".join(section().split())

    for fact in FACTS:
        assert flat.count(fact) >= 2, fact


@dataclass(frozen=True)
class Room:
    """一个版本的提示词，在模型一次能读的长度里留下多少空间。数据取自它在 voice 集上的成绩文件。"""

    sentence: str
    characters: int
    read: int
    added: int
    context: int

    @property
    def fits(self) -> bool:
        return self.added <= self.context


def room(prompt: str) -> Room:
    """算出提示词留下的空间，依据是 voice 集最短那段话的第一次调用。

    那次调用读进的 token 数是提示词自身大小的上界，再加上最长的一段话和最长的回复。
    """
    run = results(RUNS["voice"][prompt])
    shortest = min(run.sentences, key=lambda line: len(str(line["text"])))
    calls = shortest["calls"]
    assert isinstance(calls, list) and calls
    read = int(calls[0]["prompt_tokens"])
    parameters = run.run["parameters"]
    assert isinstance(parameters, dict)
    return Room(
        sentence=str(shortest["id"]),
        characters=len(str(shortest["text"])),
        read=read,
        added=read + LONGEST_PASSAGE_TOKENS + int(parameters["max_reply_tokens"]),
        context=int(parameters["context_tokens"]),
    )


def room_markdown() -> str:
    """写出「剩多少空间」那张表：`first` 一行，每个候选各一行。"""
    lines = [
        "| Version | Shortest passage of the voice set | Characters | Tokens read, first call "
        "| With the longest passage and the longest reply | Context | Room left | Fits |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for prompt in ("first", *CANDIDATES):
        each = room(prompt)
        lines.append(
            f"| `{prompt}` | {each.sentence} | {each.characters} | {each.read:,} "
            f"| {each.added:,} | {each.context:,} | {each.context - each.added:,} "
            f"| {'yes' if each.fits else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def test_the_longest_passage_is_the_one_the_settings_describe() -> None:
    """设置里讲「一次能读的长度」的那段说明，写的最长一段话是 11,600 个 token。"""
    assert f"{LONGEST_PASSAGE_TOKENS:,}" in ABOUT[Variable.CONTEXT_TOKENS].reason


def test_the_record_shows_the_room_in_the_context_the_results_files_give() -> None:
    """记录那一节里有「剩多少空间」那张表，和从成绩文件算出来的一样。"""
    assert room_markdown() in section()


def test_the_section_stands_once_after_prompt_experiment_three() -> None:
    """这一节的标题在记录里只出现一次，而且排在提示词实验三那一节后面。"""
    text = record()

    assert text.count(HEADING) == 1
    assert text.index(THREE_HEADING) < text.index(HEADING)


def picked(candidate: str) -> bool:
    """选用规则是不是选了这个候选、没选 `first`。"""
    runs = [results(each[name]) for each in RUNS.values() for name in ("first", candidate)]
    return choose(runs).picked


def test_the_final_set_was_run_only_for_a_candidate_picked_whose_prompt_fits() -> None:
    """期末考集只给「规则选中、提示词又放得下」的候选跑过，没有这样的候选就写没跑。

    规则选中但放不下的候选，记录里要写明；跑过的那份成绩文件，开头要和预期一致。
    """
    allowed = [c for c in CANDIDATES if picked(c) and room(c).fits]

    assert len(FINALS) == len(allowed) <= 1
    for candidate in CANDIDATES:
        if picked(candidate) and not room(candidate).fits:
            said = f"`{candidate}` is picked by the rule, but its prompt does not fit"
            assert said in " ".join(section().split()), candidate
    if not FINALS:
        assert section().count(NOT_RUN) == 1
        return
    (final,) = FINALS
    head = results(final).run
    base = results(BASE).run
    assert results(final).end is not None
    assert "only" not in head
    assert (head["model"], head["model_fingerprint"]) == (MODEL, FINGERPRINT)
    assert (head["set"], head["prompt"], head["final_exam_switch"]) == ("final", allowed[0], True)
    assert head["method"] == "one_list"
    assert head["worktree_clean"] is True
    assert head["base_url"] == "http://127.0.0.1:11434"
    assert head["parameters"] == base["parameters"]
    assert head["reply_table_sha256"] == base["reply_table_sha256"]
    assert head["set_sha256"] == results(EARLIER_FINAL).run["set_sha256"]
    assert head["server_version"] == results(RUNS["debug"]["first"]).run["server_version"]
    assert {results(runs[allowed[0]]).run["prompt_content_sha256"] for runs in RUNS.values()} == {
        head["prompt_content_sha256"]
    }


def test_the_record_shows_the_final_set_against_the_earlier_run_of_first() -> None:
    """记录那一节里有期末考集的对比：这次的期末考成绩，对照更早 `first` 的那一次。"""
    for final in FINALS:
        shown = final_markdown(
            (results(EARLIER_FINAL), f"evals/results/{EARLIER_FINAL}"),
            (results(final), f"evals/results/{final}"),
        )
        assert "### The final set\n\n" in section()
        assert shown in section()
