"""这个文件测助手现在不把中文名字交给模型去挑资产。
在名字集上量过，每个提示词版本都会为账本没有的名字挑出清单里的资产。
所以这一步关着。这时中文的股票名字照常被追问，并提醒先去账本里添加。
用户答的代码会被记下。这里用的是假模型。
"""

from __future__ import annotations

import pytest

from ledger_hand.flows import conversation
from ledger_hand.flows.questions import ADD_IN_LEDGER_FIRST
from ledger_hand.flows.recorded import RecordEnding
from tests.flows.scripted_flow import copied
from tests.flows.test_conversation_asset_pick import model_for, pick, row_of, said_as, talk


@pytest.fixture(autouse=True)
def _table_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """程序自带的公司名表会在追问之前就认出「微软」。
    把它关掉，是为了让这些测试要锁住的那条路走得到。"""
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)


def test_the_step_is_off_on_the_assistant() -> None:
    """助手里「让模型挑资产」这个开关，现在应该是关的。"""
    assert conversation.ASSISTANT_PICKS_ASSETS is False


def test_a_chinese_name_is_asked_about_and_the_code_answered_is_recorded() -> None:
    """用户说「2股微软」，账本里没有这个名字，模型挑资产的那一步一次都没被叫。
    应该追问是哪个资产，带上「先在账本里添加」的提醒；用户答 MSFT 后，那一笔记下的资产是 MSFT。
    """
    words = said_as("微软")
    model = model_for(
        words, [row_of("微软")], picks=[pick("微软", "MSFT")], answers=[copied("MSFT")]
    )

    first, last = talk(model, words, "MSFT")

    assert model.picks.calls == []
    assert first.recorded is not None and first.recorded.ending is RecordEnding.ASKING
    assert first.recorded.progress.picks == ()
    assert first.reply.startswith(
        "[Trade 1 of 1: asset] The ledger lists no asset by that name; which asset was it?"
    )
    assert ADD_IN_LEDGER_FIRST in first.reply
    assert "coin" not in first.reply.casefold()
    assert last.recorded is not None and last.recorded.ending is RecordEnding.SENT
    assert last.recorded.trades[0].asset == "MSFT"
    assert "Took " not in first.reply + last.reply
