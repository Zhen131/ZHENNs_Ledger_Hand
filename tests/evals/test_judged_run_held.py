"""这个文件测「带着判断那一步一起量」给每份草稿多记的东西。它们是提醒、是否整笔做对、是否被扣住。

扣住数量用了别的单位的买卖，不改变任何判分。草稿仍按抽取出来的算，成绩行只写明哪几份被扣住。
它存在是为了防止扣住这一步悄悄改了成绩。用假模型，回复都是编的。
"""

from __future__ import annotations

from evals.gold import DEBUG_SET, Split, load_set
from evals.judged_run import held_of, produced_of, reminders_of, whole_right_of
from evals.scoring import SentenceScore, score_sentence
from ledger_hand.flows.progress import Progress
from ledger_hand.flows.recording import start
from tests.extraction.scripted_runs import row, table
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import screened

SENTENCE = next(one for one in load_set(DEBUG_SET, Split.DEBUG) if one.trades)
U25 = row(side="buy", coin="ETH", quantity="25U", price="2,388", time="今天下午3点", platform="OKX")


def _started(*, hold: bool) -> tuple[Progress, SentenceScore]:
    model = RoutedModel(screen=[screened(("spot_trade", "x"))], extraction=[table(U25)])
    progress = start(
        "今天下午3点OKX顺手25U买了点ETH，2,388一个",
        model,
        now=SENTENCE.now,
        zone=SENTENCE.zone,
        hold_other_unit=hold,
    )
    return progress, score_sentence(SENTENCE, produced_of(progress))


def test_a_held_trade_is_named_and_scored_as_extracted() -> None:
    """一句里数量写成「25U」（别的单位）时，开了扣住就点名第 1 份草稿被扣住，没开就没有。

    两种情况下判分的结果完全一样。
    """
    held, held_score = _started(hold=True)
    kept, kept_score = _started(hold=False)

    assert held_of(held) == [0]
    assert held_of(kept) == []
    assert held_score == kept_score


def test_each_draft_names_its_kinds_of_reminder() -> None:
    """每份草稿点出自己的提醒种类。这句的草稿只有「单位不是这个币」，整句话没有提醒。

    每份草稿也都有一个「是否整笔做对」的值。
    """
    progress, score = _started(hold=True)

    by_draft, passage = reminders_of(progress)

    assert by_draft == [["UNIT_NOT_THE_COIN"]]
    assert passage == []
    assert len(whole_right_of(score, 1)) == 1
