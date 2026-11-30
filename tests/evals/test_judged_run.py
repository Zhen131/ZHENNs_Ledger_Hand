"""这个文件测「带着判断那一步一起量」。它把记账起步的结果交给判分，当作单独抽取的结果。

模型失败按失败算，被判成没有买卖的话按没有草稿算。没人发现的错值，数法和成绩汇总一样。
它存在是为了防止新一步的结果改变判分的方式。用假模型，回复都是编的。
"""

from __future__ import annotations

from evals.gold import DEBUG_SET, Split, load_set
from evals.judged_run import SCREENS, produced_of, silent_wrong
from evals.scoring import ResultKind, score_sentence
from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.progress import Progress, Setting, Stage
from ledger_hand.flows.recording import start
from ledger_hand.ports import ModelError, ModelErrorKind
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import screened

SENTENCE = next(one for one in load_set(DEBUG_SET, Split.DEBUG) if one.trades)


def test_both_judging_versions_can_be_named() -> None:
    """可以点名的「判断这句话有没有买卖」的版本有两个：`screen-1` 和 `screen-2`。"""
    assert sorted(SCREENS) == ["screen-1", "screen-2"]


def test_a_passage_judged_to_hold_no_trade_gives_no_draft_and_nothing_wrong() -> None:
    """一句话被判成没有买卖时，记账起步停在「没有买卖」，交给判分的是没有草稿。

    这句话整笔做对 0，没人发现的错值 0。
    """
    model = RoutedModel(screen=[screened()])
    progress = start(SENTENCE.text, model, now=SENTENCE.now, zone=SENTENCE.zone)

    produced = produced_of(progress)

    assert progress.stage is Stage.NO_TRADE
    assert (produced.kind, produced.drafts) == (ResultKind.EXTRACTED, ())
    score = score_sentence(SENTENCE, produced)
    assert score.whole_right == 0
    assert silent_wrong(score) == 0


def test_a_model_failure_is_scored_as_one() -> None:
    """判断那一步的回复全是连不上模型时，交给判分的结果是「模型失败」。"""
    failure = ModelError(ModelErrorKind.UNREACHABLE, "not running")
    model = RoutedModel(screen=[failure] * 4)
    progress = start(SENTENCE.text, model, now=SENTENCE.now, zone=SENTENCE.zone)

    assert produced_of(progress).kind is ResultKind.MODEL_FAILED


def test_a_refused_passage_is_scored_as_one() -> None:
    """记账起步停在「拒绝」时，交给判分的结果是「这段话被拒绝」。"""
    setting = Setting(SENTENCE.now, SENTENCE.zone, BUILT_IN_ASSETS)

    assert produced_of(Progress(Stage.REFUSED, "", setting)).kind is ResultKind.PASSAGE_REFUSED
