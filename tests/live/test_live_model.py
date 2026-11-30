"""这个文件是真模型那一档的测试，对设置里点名的模型真的调一次。只在手动跑时才跑。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会跑，需要模型服务器开着、模型在。
它先问服务器它是谁（版本和这个模型的指纹）。
再递一个虚构问题和一张小表，看回答是不是照着表写的 JSON。
它印出发出去的和拿到的，还有花了多久，所以跑一遍的输出本身就是记录。
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from ledger_hand.llm.local import connect_local_model
from ledger_hand.llm.ollama_identity import ask_identity
from ledger_hand.ports import ModelError
from ledger_hand.settings import load_model_settings
from tests.live.schema_check import problems_with
from tests.live.small_table import QUESTION, SMALL_TABLE

pytestmark = pytest.mark.live_model


def or_fail[T](call: Callable[[], T]) -> T:
    """这个函数给出 `call` 的结果；调用出 `ModelError` 就让测试失败，信息里带着那条错误。"""
    try:
        return call()
    except ModelError as error:
        message = f"the live check could not talk to the model: {error}"
    # 放在 except 外面再失败，报告里就只有一条信息，不会连出两层错误。
    pytest.fail(message, pytrace=False)


def test_the_server_says_who_it_is() -> None:
    """向设置里的模型服务器问它是谁。期望服务器的版本和这个模型的指纹都不是空的。
    连不上服务器时，测试失败。"""
    settings = load_model_settings()

    identity = or_fail(lambda: ask_identity(settings))

    print(f"\nserver:      {settings.base_url}")
    print(f"version:     {identity.server_version}")
    print(f"model:       {identity.model}")
    print(f"fingerprint: {identity.fingerprint}")
    assert identity.server_version
    assert identity.fingerprint


def test_the_model_replies_in_valid_json_that_follows_the_small_table() -> None:
    """递上虚构水果摊的问题（3 个苹果、2 个梨）和小表。期望回答是合法 JSON，且符合小表。
    连不上模型，或回答不是 JSON，测试失败。"""
    settings = load_model_settings()
    model = connect_local_model(settings)

    reply = or_fail(lambda: model.chat(QUESTION, reply_schema=SMALL_TABLE))

    print("\nsmall table:")
    print(json.dumps(SMALL_TABLE, indent=2))
    print(f"reply:       {reply.text}")
    print(f"model:       {reply.record.model}")
    print(f"took:        {reply.record.elapsed_seconds:.2f} s")
    print(f"tokens:      {reply.record.prompt_tokens} read, {reply.record.reply_tokens} written")
    print(f"finish:      {reply.record.finish.value}")
    try:
        data = json.loads(reply.text)
    except ValueError:
        pytest.fail(f"the reply is not valid JSON: {reply.text!r}", pytrace=False)
    problems = problems_with(data, SMALL_TABLE)
    assert problems == [], f"the reply does not follow the small table: {problems}"
