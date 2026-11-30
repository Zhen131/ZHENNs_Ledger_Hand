"""这个文件测记到一半时换调模型参数：记的过程中，设置变了。
从下一步起，模型按新的参数去叫；这段话别的地方都不变。
它存在是为了防换参数时顺手改了别的，或者新参数没用上。话和回复都是编的。
"""

from __future__ import annotations

import dataclasses

from ledger_hand.flows.progress import DEFAULT_TUNING, Stage, Tuning
from ledger_hand.flows.recording import answer, retuned
from ledger_hand.ports import ModelParameters
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import begin, row, screened, table

SPOT = screened(("spot_trade", "Bought 0.5 ETH"))
# 话里没说手续费，也没说时间。
PASSAGE = "Bought 0.5 ETH at 3,420"
ROWS = table(row(side="buy", coin="ETH", quantity="0.5 ETH", price="3,420"))
WARMER = Tuning(
    question_parameters=ModelParameters(
        temperature=0.2, top_p=1.0, max_reply_tokens=64, context_tokens=2048, timeout_seconds=9.0
    )
)


def test_a_retuned_passage_differs_only_in_its_tuning() -> None:
    """换了参数的进度，和原来的相比，只有设置里的参数不同，别的都一样。"""
    progress = begin(PASSAGE, RoutedModel(screen=[SPOT], extraction=[ROWS]))

    changed = retuned(progress, WARMER)

    assert changed.setting.tuning == WARMER
    assert changed == dataclasses.replace(
        progress, setting=dataclasses.replace(progress.setting, tuning=WARMER)
    )


def test_the_same_tuning_gives_back_the_same_passage() -> None:
    """换成和现在一样的参数时，返回的就是原来那份进度本身。"""
    progress = begin(PASSAGE, RoutedModel(screen=[SPOT], extraction=[ROWS]))

    assert retuned(progress, progress.setting.tuning) is progress


def test_the_next_question_is_worded_as_the_new_tuning_says() -> None:
    """正在追问时换了参数，回答「1 USDT」后，下一个追问用新参数里写追问的那一组去叫模型。"""
    model = RoutedModel(screen=[SPOT], extraction=[ROWS])
    progress = begin(PASSAGE, model)
    assert progress.stage is Stage.ASKING
    assert progress.setting.tuning == DEFAULT_TUNING
    asked_before = len(model.question_parameters)

    after = answer(retuned(progress, WARMER), "1 USDT", model)

    assert after.stage is Stage.ASKING
    assert model.question_parameters[asked_before:] == [WARMER.question_parameters]
