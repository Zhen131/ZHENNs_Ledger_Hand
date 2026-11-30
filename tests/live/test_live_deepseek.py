"""这个文件是云端那一档的测试，测 DeepSeek 插头对着真的 DeepSeek 服务能不能用，要用本机设了的密钥。
三条测试各自标了 `live_cloud`，平时被自动跳过，手动跑 `scripts/check.sh cloud` 才跑，会花一点钱。
没设 `DEEPSEEK_API_KEY` 时每条都跳过并说明。发出去的只有虚构的句子，要账本的那条用演示账本。
文件里什么也不印，所以密钥和 DeepSeek 的回答都不会出现在输出里。三条分别测：
- 要它回一张 JSON 对象的表，程序读得懂；
- 对整个助手说一句话，DeepSeek 要调工具，最后用话答完；
- 模型名 DeepSeek 没有时，要说成「模型不存在」。
"""

from __future__ import annotations

import dataclasses
import os

import pytest

from ledger_hand.extraction.extractor import Extracted, extract
from ledger_hand.flows.conversation import AssistantChat, Route, say
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro_rates
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.cloud import reply_format_now
from ledger_hand.llm.connect import connect_model
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from ledger_hand.settings import (
    ModelSettings,
    Plug,
    ReplyFormat,
    Variable,
    effective_settings,
    load_model_settings,
)

ONE_BUY = "Bought 0.004 BTC at 63250 USDT on OKX on 20 November 2026 at 14:20, fee 0.25 USDT."
HOLDINGS = "Which coins and shares am I holding at the moment?"


def deepseek() -> ModelSettings:
    """这个函数给出用 DeepSeek 插头读出的设置；没设 `DEEPSEEK_API_KEY` 就跳过这条测试。"""
    if not os.environ.get(Variable.DEEPSEEK_KEY.value, "").strip():
        pytest.skip(f"{Variable.DEEPSEEK_KEY.value} is not set, so DeepSeek cannot be asked")
    read = load_model_settings({**os.environ, Variable.PLUG.value: Plug.DEEPSEEK.value})
    return effective_settings(read)


@pytest.mark.live_cloud
def test_a_table_comes_back_as_a_json_object_the_program_reads() -> None:
    """让 DeepSeek 整理「0.004 个 BTC，成交价 63250 USDT，手续费 0.25 USDT」这句买卖。
    期望整理成恰好一张草稿，币是 BTC；另外 DeepSeek 插头要的回答格式是 JSON 对象
    （`JSON_OBJECT`）。"""
    settings = deepseek()

    result = extract(ONE_BUY, connect_model(settings), now=INVENTED_NOW, zone=INVENTED_ZONE)

    assert isinstance(result, Extracted)
    (draft,) = result.drafts
    assert draft.coin == "BTC"
    assert reply_format_now(Plug.DEEPSEEK) is ReplyFormat.JSON_OBJECT


@pytest.mark.live_cloud
def test_the_assistant_calls_a_tool_and_answers_in_words() -> None:
    """对助手说「Which coins and shares am I holding at the moment?」，最多走 6 步。
    期望走的是模型这条路，这一轮没失败，调过查持仓工具（`get_positions`），回话不是空的。"""
    settings = deepseek()

    said = say(
        AssistantChat(),
        HOLDINGS,
        model=connect_model(settings),
        ledger=demo_ledger_with_euro_rates(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    assert said.route is Route.MODEL
    assert said.turn is not None and said.turn.failure is None
    called = [taken.call.name for step in said.turn.steps for taken in step.calls]
    assert "get_positions" in called
    assert said.reply.strip()


@pytest.mark.live_cloud
def test_a_model_deepseek_does_not_have_is_said_as_missing() -> None:
    """把模型名改成 DeepSeek 没有的 `invented-model-x`，发一句 "hi"。
    期望抛 `ModelError`，种类是 `MODEL_NOT_FOUND`，没有带回服务器的原话（`snippet` 是 `None`）。"""
    settings = dataclasses.replace(deepseek(), model="invented-model-x")

    with pytest.raises(ModelError) as caught:
        connect_model(settings).chat([Message(Role.USER, "hi")])

    assert caught.value.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert caught.value.snippet is None
