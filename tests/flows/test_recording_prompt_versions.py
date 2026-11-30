"""这个文件测挑选判断和读买卖时用的提示词版本。
不挑时，用的是以前一直用的版本。
模型收到同样的消息，进度里写着同样的版本名。
挑了判断的第二版时，模型收到第二版的话，进度里写着它的版本名。
助手判断用第二版、读买卖用第三版。它存在是为了防换版本时悄悄改了默认。话和回复都是编的。
"""

from __future__ import annotations

from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.extraction.prompts.screen2 import SCREEN_PROMPT_2
from ledger_hand.flows.conversation import ASSISTANT_EXTRACT_PROMPT, ASSISTANT_SCREEN_PROMPT
from ledger_hand.flows.progress import Step
from ledger_hand.flows.recording import start
from tests.fakes.routed_model import RoutedModel
from tests.flows.scripted_flow import NOW, ZONE, row, screened, table

PASSAGE = "昨天晚上8点在币安买了0.1 BTC，价格60000 USDT，手续费0"
ROW = row(
    side="buy",
    coin="BTC",
    quantity="0.1 BTC",
    price="60000 USDT",
    fee="0",
    time="昨天晚上8点",
    platform="币安",
)


def model() -> RoutedModel:
    """这个函数造一个假模型，把那句话判断成现货买卖，读出买 0.1 BTC 这一笔。"""
    return RoutedModel(screen=[screened(("spot_trade", "买了0.1 BTC"))], extraction=[table(ROW)])


def test_left_out_the_versions_are_those_used_before_and_the_messages_the_same() -> None:
    """不挑版本，和明说用以前那两版（判断第一版、读买卖第一版）比，结果一样。
    进度里写着同样的版本名，两个模型收到的消息一样，记下的买卖也一样。
    """
    left_out, named = model(), model()

    plain = start(PASSAGE, left_out, now=NOW, zone=ZONE)
    chosen = start(
        PASSAGE,
        named,
        now=NOW,
        zone=ZONE,
        screen_prompt=SCREEN_PROMPT,
        extract_prompt=FIRST_PROMPT,
    )

    assert plain.prompts == ((Step.SCREENING, "screen-1"), (Step.EXTRACTION, "first"))
    assert plain.prompts == chosen.prompts
    assert left_out.screen.calls == named.screen.calls
    assert left_out.extraction.calls == named.extraction.calls
    assert plain.records == chosen.records


def test_a_chosen_judging_version_is_the_one_sent_and_named() -> None:
    """挑了判断的第二版时，模型收到的第一条消息就是第二版的话，进度里写着「screen-2」。"""
    used = model()

    progress = start(PASSAGE, used, now=NOW, zone=ZONE, screen_prompt=SCREEN_PROMPT_2)

    assert used.screen.calls[0].messages[0].content == SCREEN_PROMPT_2.instructions
    assert progress.prompts[0] == (Step.SCREENING, "screen-2")


def test_the_assistant_judges_with_the_second_and_extracts_with_the_third_version() -> None:
    """助手判断用的是判断的第二版，读买卖用的是读买卖的第三版。"""
    assert ASSISTANT_SCREEN_PROMPT is SCREEN_PROMPT_2
    assert ASSISTANT_EXTRACT_PROMPT is FIRST_PROMPT_3
