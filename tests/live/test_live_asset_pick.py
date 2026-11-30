"""这个文件是真模型那一档的测试，测助手「从演示账本的资产清单里挑资产」这一步。
这一步在助手里默认关着（`ASSISTANT_PICKS_ASSETS`），这里临时打开，并关掉程序自带的常见公司名表。
它标了 `live_model`，平时被自动跳过，手动跑真模型那一档才会真的调本机模型。
它存在是为了看真模型怎么挑：清单里有的「微软」要挑成 MSFT；清单里没有的「特斯拉」不能硬挑。
"""

from __future__ import annotations

import pytest

from ledger_hand.flows import conversation
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recording import tuning_from
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_assistant_steps, load_model_settings

pytestmark = pytest.mark.live_model


@pytest.fixture(autouse=True)
def _picking_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个夹具在本文件每条测试开始前，打开挑资产这一步，并关掉常见公司名表。"""
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    # 常见公司名表会在问模型之前就认出这两个名字；关掉它，测试才会走到挑资产这一步。
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)


def said_once(words: str) -> Said:
    """这个函数在一个新聊天里，用真模型、演示账本和虚构账本的固定「现在」，把 `words` 说一遍。"""
    settings = load_model_settings()
    said = say(
        AssistantChat(),
        words,
        model=connect_local_model(settings),
        ledger=demo_ledger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=load_assistant_steps(),
        tuning=tuning_from(settings),
    )
    print(f"\n{words}\n{said.reply}")
    return said


def test_a_chinese_name_on_the_list_is_picked() -> None:
    """在 IBKR 说「2 股微软的股票，100 美元一股，手续费 1 美元」（2026 年 11 月 20 日 14:30）。
    期望挑出的资产代码只有 MSFT，买卖送到了账本，那一笔的资产是 MSFT。"""
    said = said_once("2026年11月20号14:30在IBKR买了2股微软的股票，100美元一股，手续费1美元")

    assert said.recorded is not None
    assert [found.code for found in said.recorded.progress.picks] == ["MSFT"]
    assert said.sent is not None
    assert [trade.asset for trade in said.recorded.trades] == ["MSFT"]


def test_a_name_the_list_lacks_is_not_picked_and_nothing_is_sent() -> None:
    """说「2 股特斯拉，340 美元一股，手续费 1 美元」（IBKR，同一天）时，清单里没有这个名字。
    期望每个挑选结果的代码都是 `None`，没有任何东西送到账本。"""
    said = said_once("2026年11月20号14:30在IBKR买了2股特斯拉，340美元一股，手续费1美元")

    assert said.recorded is not None
    assert all(found.code is None for found in said.recorded.progress.picks)
    assert said.sent is None
