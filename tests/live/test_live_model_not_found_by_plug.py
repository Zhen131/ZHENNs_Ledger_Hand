"""这个文件是真模型那一档的测试，测点名服务器上没有的模型时，两种插头各怎么说。
先从模型清单确认没有那个名字。再用本机插头（设置里的地址）和云端插头各问一次，都不重试。
云端插头用同一地址加 `/v1`，密钥是编的。每边都印出错误的种类、状态码、服务器原话的开头，
和界面会说的那句话。只读模型清单（`GET /api/tags`），前后要一样，不下载、不删除。
地址不在本机时跳过，绝不把编的密钥发去云服务。
它标了 `live_model`，平时被自动跳过；`scripts/check.sh live` 才会调本机模型。
"""

from __future__ import annotations

import dataclasses
from urllib.parse import urlsplit

import httpx
import pytest

from ledger_hand.llm.connect import LOOPBACK_HOSTS, connect_model
from ledger_hand.llm.ollama_identity import MODELS_PATH
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Plug, Secret, load_model_settings
from ledger_hand.ui.failure_words import model_trouble
from tests.live.small_table import QUESTION

pytestmark = pytest.mark.live_model

# 一个模型服务器上不该有的名字；测试先确认服务器真没有它。
ABSENT = "no-such-model-for-the-check:0.1b"
# 这把密钥一眼看得出是编的：本机服务器不查密钥，这里也从不用真的。
INVENTED_KEY = "sk-invented-live-missing-model-not-a-real-key"
# Ollama 在自己的地址后面加这一段，提供 OpenAI 式的接口。
OPENAI_STYLE_PATH = "/v1"


def model_names(settings: ModelSettings) -> list[str]:
    """这个函数读服务器的模型清单（`GET /api/tags`，只读），给出排好序的模型名。"""
    answer = httpx.get(settings.base_url + MODELS_PATH, timeout=settings.timeout_seconds)
    answer.raise_for_status()
    return sorted(str(entry.get("name")) for entry in answer.json().get("models", []))


def asked_for_the_absent_model(settings: ModelSettings) -> ModelError:
    """这个函数按 `settings` 问一次没有的模型，印出错误的详情并返回它。
    服务器要是答了，就让测试失败。"""
    try:
        reply = connect_model(settings).chat(QUESTION)
    except ModelError as error:
        print(f"  kind:     {error.kind.value}")
        print(f"  status:   {error.status}")
        print(f"  answered: {error.snippet!r}")
        print(f"  said:     {model_trouble(error, settings)}")
        return error
    pytest.fail(f"the server answered for a model it does not have: {reply.text!r}")


def test_a_missing_model_is_said_for_the_plug_that_asked_for_it() -> None:
    """本机插头和云端插头各问一次没有的模型。期望两边都报 `MODEL_NOT_FOUND`，模型清单前后不变。
    本机那句话里有 `ollama pull` 加模型名；云端那句话里没有「ollama」（不分大小写）。
    地址不在本机就跳过。"""
    local = load_model_settings()
    if urlsplit(local.base_url).hostname not in LOOPBACK_HOSTS:
        pytest.skip(
            f"the address the settings name, {local.base_url}, is not on this machine; this "
            "check sends only to a server on this machine, never to a cloud service"
        )
    local = dataclasses.replace(local, plug=Plug.LOCAL, model=ABSENT, retries=0)
    before = model_names(local)
    assert ABSENT not in before
    cloud = dataclasses.replace(
        local,
        plug=Plug.CLOUD,
        base_url=local.base_url + OPENAI_STYLE_PATH,
        api_key=Secret(INVENTED_KEY),
    )

    print(f"\nmodels before: {before}")
    print(f"local plug at {local.base_url}:")
    through_local = asked_for_the_absent_model(local)
    print(f"cloud plug at {cloud.base_url}:")
    through_cloud = asked_for_the_absent_model(cloud)

    assert model_names(local) == before
    assert through_local.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert f"ollama pull {ABSENT}" in model_trouble(through_local, local)
    if through_cloud.kind is not ModelErrorKind.MODEL_NOT_FOUND:
        pytest.fail(
            "the cloud plug did not report a missing model: "
            f"{through_cloud.kind.value}, status {through_cloud.status}, "
            f"answered {through_cloud.snippet!r}",
            pytrace=False,
        )
    assert "ollama" not in model_trouble(through_cloud, cloud).lower()
