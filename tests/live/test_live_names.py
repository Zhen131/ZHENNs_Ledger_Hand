"""这个文件是真模型那一档的测试，测程序自带的常见公司名表，能不能把「微软」认成 MSFT。
这张表在助手里默认关着，这里打开了（`name_table=True`），也不递用户以前回答过的名字。
它存在是为了确认：认出的资产送账本时，那一格标成程序推的，原因写明出自这张表。
它标了 `live_model`，平时被自动跳过，手动跑真模型那一档才会调本机模型。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.marks import Field, MarkKind
from ledger_hand.flows.conversation import AssistantChat, say
from ledger_hand.flows.recording import tuning_from
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_assistant_steps, load_model_settings

pytestmark = pytest.mark.live_model


def test_a_name_of_the_table_is_sent_as_its_code_marked_as_taken_from_the_table() -> None:
    """在 IBKR 说「2 股微软的股票，100 美元一股，手续费 1 美元」（2026 年 11 月 20 日 14:30）。
    期望送到账本的买卖只有一笔，资产是 MSFT；资产那一格标成 `INFERRED`，
    原因里写着来自常见公司名表。"""
    settings = load_model_settings()
    words = "2026年11月20号14:30在IBKR买了2股微软的股票，100美元一股，手续费1美元"

    said = say(
        AssistantChat(),
        words,
        model=connect_local_model(settings),
        ledger=demo_ledger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=load_assistant_steps(),
        tuning=tuning_from(settings),
        name_table=True,
    )
    print(f"\n{words}\n{said.reply}")

    assert said.recorded is not None and said.sent is not None
    assert [trade.asset for trade in said.recorded.trades] == ["MSFT"]
    (marked,) = said.recorded.marked
    (mark,) = [one for one in marked.marks.marks if one.field is Field.ASSET_ID]
    assert mark.kind is MarkKind.INFERRED
    assert mark.reason is not None and "table of common company names" in mark.reason
