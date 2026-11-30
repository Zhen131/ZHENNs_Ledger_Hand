"""这个文件是真模型那一档的冒烟测试：四段虚构的话各走一遍抽取，看走不走得通。
它只查回来的东西形状对不对（草稿和问题清单），不判模型读得对不对，那是实验的事。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会调本机模型。
需要服务器开着、模型在。
它印出拿到的一切和每段花的时间；「现在」固定为布达佩斯 2026-10-05 18:30，话里的时间都落在过去。
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.trade import TradeDraft
from ledger_hand.extraction.extractor import Extracted, ModelFailed, extract
from ledger_hand.extraction.issues import Issue
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_model_settings
from scripts.try_extraction import show_result

pytestmark = pytest.mark.live_model

ZONE = "Europe/Budapest"
NOW = datetime(2026, 10, 5, 18, 30, tzinfo=ZoneInfo(ZONE))

# 四段虚构的话，没有一段是真的买卖。
PASSAGES = [
    pytest.param(
        "前天下午在 Bybit 买了 0.8 个以太坊，价格 3,150，手续费 0.6U，打算拿一阵", id="chinese-one"
    ),
    pytest.param(
        "sold 0.15 BTC at 68,200 on Coinbase yesterday evening, fee 4.1 USDT", id="english-one"
    ),
    pytest.param(
        "今天上午先卖了 300 个 ADA，0.42 一个；then bought 1.5 SOL at 151.3，手续费都是 0.2U",
        id="several",
    ),
    pytest.param("最近行情太闷了，周末打算去爬山，不看盘了", id="chatter"),
]


@pytest.mark.parametrize("passage", PASSAGES)
def test_a_passage_goes_the_whole_way_and_comes_back_as_drafts_and_issues(passage: str) -> None:
    """四段话（中文一笔、英文一笔、一段两笔、一段闲聊）各调一次真模型抽取。
    期望模型连得上，结果是 `Extracted`；每张草稿的原文都是这段话；问题清单里都是 `Issue`；
    留下了模型调用的记录。读得对不对不查。"""
    model = connect_local_model(load_model_settings())

    started = time.monotonic()
    result = extract(passage, model, now=NOW, zone=ZONE)
    took = time.monotonic() - started

    print()
    show_result(result, passage, ZONE, sys.stdout)
    print(f"whole passage took {took:.2f} s")
    if isinstance(result, ModelFailed):
        pytest.fail(f"the live check could not talk to the model: {result.error}", pytrace=False)
    assert isinstance(result, Extracted), result
    assert all(isinstance(draft, TradeDraft) for draft in result.drafts)
    assert all(draft.raw_text == passage for draft in result.drafts)
    assert all(isinstance(issue, Issue) for issue in result.issues)
    assert result.calls
