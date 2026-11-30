"""这个文件是真模型那一档的测试，测记账前第一道判断：哪些话要拦下，不进抽取。
只读调试集（`DEBUG_SET`），终局集在这里一次也不发给模型。
- 有四句只说账本不记的事：杠杆、币换币、没成交的挂单、计划。各用自己的「现在」和时区，走记账的开头。
  期望每句被拦下：没抽出买卖，没有追问，至少一条理由。模型说的类别和句子本来的类别不同，不算失败。
- 其余的调试句只判断，印出各自往哪走；不查走向，这些是看的数字，不是通过线。
哪个模型或服务器版本让这四句不再被拦下，那是要上报的发现，不是该放宽的测试。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会调本机模型。
"""

from __future__ import annotations

import time

import pytest

from evals.gold import DEBUG_SET, Group, Sentence, Split, load_set
from ledger_hand.extraction.screening import Screened, screen
from ledger_hand.flows.progress import Stage, Step
from ledger_hand.flows.recording import start
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_model_settings

pytestmark = pytest.mark.live_model

DEBUG = load_set(DEBUG_SET, Split.DEBUG)
NOT_TO_RECORD = [s for s in DEBUG if s.group is Group.NOT_TO_RECORD]
THE_REST = [s for s in DEBUG if s.group is not Group.NOT_TO_RECORD]


def test_the_four_sentences_not_to_record_are_the_ones_expected() -> None:
    """调试集里属于「不记账」的正好是 d27 到 d30 这四句，其余的有 26 句。
    这一条不调模型，但整个文件都标了 `live_model`，所以平时也被跳过。"""
    assert [s.id for s in NOT_TO_RECORD] == ["d27", "d28", "d29", "d30"]
    assert len(THE_REST) == 26


@pytest.mark.parametrize("sentence", NOT_TO_RECORD, ids=lambda s: s.id)
def test_a_sentence_of_only_what_is_not_recorded_is_stopped(sentence: Sentence) -> None:
    """d27 到 d30 各自走一遍记账的开头。期望停在「拦下」；没有追问，没有买卖；
    模型只被调用过判断这一步；至少给出一条拦下的理由。模型连不上则失败。"""
    model = connect_local_model(load_model_settings())

    began = time.monotonic()
    progress = start(sentence.text, model, now=sentence.now, zone=sentence.zone)
    took = time.monotonic() - began

    kinds = [report.kind.value for report in progress.stopped]
    evidence = [report.evidence for report in progress.stopped]
    expected = sentence.kind.value if sentence.kind is not None else None
    print(
        f"\n{sentence.id} | {progress.stage.name} | model: {kinds} | written as: {expected}"
        f" | evidence: {evidence} | {took:.1f} s"
    )
    if progress.stage is Stage.FAILED:
        pytest.fail(f"the live check could not talk to the model: {progress.failure}")
    assert progress.stage is Stage.STOPPED
    assert progress.question is None
    assert progress.trades == ()
    assert {call.step for call in progress.calls} == {Step.SCREENING}
    assert progress.stopped


@pytest.mark.parametrize("sentence", THE_REST, ids=lambda s: s.id)
def test_the_other_sentences_are_judged_and_where_they_go_is_printed(sentence: Sentence) -> None:
    """其余 26 句各自只判断一次，印出编号、标准答案里的买卖笔数、判断结果和各条报告。
    不查往哪走；只有这一句没能判断出结果时才失败。"""
    model = connect_local_model(load_model_settings())

    began = time.monotonic()
    judged = screen(sentence.text, model)
    took = time.monotonic() - began

    if not isinstance(judged, Screened):
        pytest.fail(f"the passage could not be judged: {judged}")
    reports = [(report.kind.value, report.evidence) for report in judged.reports]
    print(
        f"\n{sentence.id} | trades in gold: {len(sentence.trades)} | {judged.decision.name}"
        f" | {reports} | {took:.1f} s"
    )
