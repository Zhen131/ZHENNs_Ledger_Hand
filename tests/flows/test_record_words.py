"""这个文件测助手记完用户的话之后，程序回的那几句固定的话。
每一种收场、每一种买卖没送出的原因，都有对应的一句。
记账的每个阶段，要么对应一种收场，要么接着去送提议（复核、完成这两个阶段）。
它存在是为了防新加了一种收场或原因，却忘了配上回话。
这些话要能填进具体的值，回话里不留没填的占位。值都是编的。
"""

from __future__ import annotations

import string
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.flows.progress import Progress, Setting, Stage
from ledger_hand.flows.record_words import ENDING_WORDS, LEFT_OUT_WORDS, reply_for
from ledger_hand.flows.recorded import (
    SETTLED_STAGES,
    STAGE_ENDINGS,
    LeftOut,
    LeftOutTrade,
    Recorded,
    RecordEnding,
)

NOW = datetime(2026, 11, 24, 23, 55, tzinfo=ZoneInfo("Europe/Budapest"))
PROGRESS = Progress(Stage.NO_TRADE, "你好", Setting(NOW, "Europe/Budapest", BUILT_IN_ASSETS))


def test_every_ending_has_a_sentence() -> None:
    """每一种收场都有一句话，而且这句话不是空白。"""
    assert set(ENDING_WORDS) == set(RecordEnding)
    assert all(words.strip() for words in ENDING_WORDS.values())


def test_every_reason_a_trade_was_not_sent_has_a_sentence() -> None:
    """买卖没送出的每一种原因都有一句话，每句里都留着填买卖编号的位置。"""
    assert set(LEFT_OUT_WORDS) == set(LeftOut)
    assert all("{number}" in words for words in LEFT_OUT_WORDS.values())


def test_every_stage_of_the_flow_ends_or_goes_on_to_the_proposal() -> None:
    """记账的每个阶段，要么对应一种收场，要么属于接着送提议的两个阶段，两边不重叠。"""
    assert set(STAGE_ENDINGS) | SETTLED_STAGES == set(Stage)
    assert not set(STAGE_ENDINGS) & SETTLED_STAGES


@pytest.mark.parametrize("ending", list(RecordEnding))
def test_each_ending_can_be_said(ending: RecordEnding) -> None:
    """每一种收场都能说出回话，回话里没有没填的花括号占位。
    除了「在追问」，其余收场的回话不是空白。
    """
    said = reply_for(Recorded(ending=ending, progress=PROGRESS, missing_money="USDT"))

    if ending is not RecordEnding.ASKING:
        assert said.strip()
    assert "{" not in said


@pytest.mark.parametrize("why", list(LeftOut))
def test_each_reason_names_the_trade(why: LeftOut) -> None:
    """买卖没送出的每一种原因，回话的第 2 行都写着「Trade 2」。"""
    left = LeftOutTrade(number=2, why=why, code="SOL", reason="the fee is missing")
    said = reply_for(
        Recorded(ending=RecordEnding.NOTHING_TO_SEND, progress=PROGRESS, left_out=(left,))
    )

    assert "Trade 2" in said.splitlines()[1]


def test_the_words_are_plain_english_and_carry_no_figure() -> None:
    """收场和没送出原因这两张表里的话，只含英文字母、英文标点和空格，没有数字。"""
    allowed = set(string.ascii_letters + string.punctuation + " ")
    for words in (*ENDING_WORDS.values(), *LEFT_OUT_WORDS.values()):
        assert set(words) <= allowed, words
        assert not any(character.isdigit() for character in words), words
