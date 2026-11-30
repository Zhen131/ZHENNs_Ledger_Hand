"""这个文件是真模型那一档的测试，测整个助手（`say`）在假账本上怎么接两句最短的话。
一句是说全了的买卖，期望提议送到假账本并在那里等确认；一句是问某一天的买卖，期望拿回一张表。
只查程序做了什么（送去的是什么、查表用的日期），不查模型的措辞；每条都印出过程，跑一遍就是记录。
它标了 `live_model`，平时被自动跳过，手动跑真模型那一档才会调本机模型。
"""

from __future__ import annotations

import io

import pytest

from ledger_hand.assistant.lookups import lookup_lines
from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recording import tuning_from
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_assistant_steps, load_model_settings
from scripts.try_assistant import show_said
from tests.fakes.usdt_only import usdt_only_ledger

pytestmark = pytest.mark.live_model

TOLD = "Bought 0.02 BTC at 94900 on Binance at 9:40 this morning, fee 2 USDT."
ASKED = "10月6号那天我都做了什么交易"


def said_once(words: str, ledger: FakeLedger) -> Said:
    """这个函数在新聊天里，用真模型和给定的假账本把 `words` 说一遍，并印出过程。"""
    settings = load_model_settings()
    said = say(
        AssistantChat(),
        words,
        model=connect_local_model(settings),
        ledger=ledger,
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=load_assistant_steps(),
        tuning=tuning_from(settings),
    )
    shown = io.StringIO()
    show_said(words, said, shown)
    print("\n" + shown.getvalue())
    return said


def test_a_trade_told_in_full_reaches_the_ledger_as_one_proposal_waiting() -> None:
    """用美元不再标价的假账本，说「今早 9:40 在 Binance 以 94900 买了 0.02 个 BTC，手续费 2 USDT」。
    期望有 1 笔买卖送到账本，成为一个等待确认（`PENDING`）的提议。"""
    ledger = usdt_only_ledger()

    said = said_once(TOLD, ledger)

    assert said.sent is not None, f"nothing was sent: {said.reply}"
    assert said.sent.trades == 1
    assert ledger.proposal_status(said.sent.proposal).status is ProposalStatus.PENDING


def test_a_question_about_one_day_comes_back_as_a_table_of_that_day() -> None:
    """问「10月6号那天我都做了什么交易」，期望模型查过账本、拿回一张表。
    表头的时间是 `Time: 2026-10-06`，表里正好是假账本里那天的两笔：`t-05` 和 `t-06`。"""
    said = said_once(ASKED, FakeLedger())

    assert said.turn is not None and said.turn.lookups, f"no table: {said.reply}"
    lookup = said.turn.lookups[-1]
    assert lookup_lines(lookup)[0] == "Time: 2026-10-06"
    assert [trade.id for trade in lookup.trades] == ["t-05", "t-06"]
