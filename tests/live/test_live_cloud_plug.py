"""这个文件是真模型那一档的测试，测云端插头（`Plug.CLOUD`）发出的请求，能不能被真服务器接住。
它借本机 Ollama 的 OpenAI 式聊天接口（设置里的地址后面加 `/v1`）来试，不出本机，也不用真密钥。
它存在是防云端插头的请求（路径、字段、`response_format` 里的回答表）和真服务器对不上。
设置里的地址不在本机（127.0.0.1、localhost、::1）时，什么也不发就跳过，绝不把编的密钥带去云服务。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会真的调本机模型。
"""

from __future__ import annotations

import dataclasses
import json
from urllib.parse import urlsplit

import pytest

from ledger_hand.llm.cloud_request import CHAT_PATH
from ledger_hand.llm.connect import LOOPBACK_HOSTS, connect_model
from ledger_hand.ports import ModelError
from ledger_hand.settings import Plug, Secret, load_model_settings
from tests.live.schema_check import problems_with
from tests.live.small_table import QUESTION, SMALL_TABLE

pytestmark = pytest.mark.live_model

# 这把密钥一眼看得出是编的：本机服务器不查密钥，这里也从不用真的。
INVENTED_KEY = "sk-invented-live-cloud-plug-not-a-real-key"
# Ollama 在自己的地址后面加这一段，提供 OpenAI 式的接口。
OPENAI_STYLE_PATH = "/v1"


def test_the_cloud_plug_gets_a_valid_reply_from_the_local_openai_style_endpoint() -> None:
    """地址在本机时，云端插头不重试、只问一次虚构水果摊的问题（3 个苹果、2 个梨）。
    期望回答是合法 JSON，且符合小表；地址不在本机就跳过。出 `ModelError` 或不是 JSON，测试失败。"""
    local = load_model_settings()
    if urlsplit(local.base_url).hostname not in LOOPBACK_HOSTS:
        pytest.skip(
            f"the address the settings name, {local.base_url}, is not on this machine; this "
            "check sends only to a server on this machine, never to a cloud service"
        )
    settings = dataclasses.replace(
        local,
        plug=Plug.CLOUD,
        base_url=local.base_url + OPENAI_STYLE_PATH,
        api_key=Secret(INVENTED_KEY),
        retries=0,
    )
    model = connect_model(settings)

    print(f"\naddress:     {settings.base_url}{CHAT_PATH}")
    try:
        reply = model.chat(QUESTION, reply_schema=SMALL_TABLE)
    except ModelError as error:
        message = f"the cloud plug could not get a reply from the local endpoint: {error}"
    else:
        message = ""
    if message:
        pytest.fail(message, pytrace=False)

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
