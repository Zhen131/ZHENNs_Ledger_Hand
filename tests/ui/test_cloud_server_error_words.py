"""这个文件测云端服务自己报错时，页面上说的那一句话。

用云端插头或 DeepSeek 插头时，服务器报错但没有专属句子（状态 500、502、503、422，或没有状态）。
这时按服务的口吻说，说清是哪家服务，有状态就带上状态。
还说过一会儿再试，以及没有改送本机模型。
这句话不提 Ollama 和服务器自己的日志，也不引用服务器回答的原文。
有专属句子的状态（400、401、402、403、429）仍说各自的那句，本机插头的话一字不变。
用到的值都是编的，地址和模型名里没有「ollama」，这样查这个词查的就是句子本身。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Plug, Secret
from ledger_hand.ui.failure_words import (
    CLOUD_FAILURES,
    MODEL_FAILURES,
    model_kind_trouble,
    model_trouble,
)
from tests.llm.fake_deepseek import deepseek_settings

LOCAL = ModelSettings(base_url="http://127.0.0.1:59999", model="invented-model:3b")
CLOUD = dataclasses.replace(
    LOCAL,
    plug=Plug.CLOUD,
    base_url="https://api.example.com/v1",
    api_key=Secret("sk-invented-server-words-0123456789"),
)
PLUGS = {"cloud": CLOUD, "deepseek": deepseek_settings()}
SAID_BY_THE_SERVICE = "INVENTED-SERVICE-WORDS-5K2"
LOCAL_SENTENCE = (
    "The model server reported an error of its own (status 500). Try again; if it keeps "
    "failing, look at the server's own log."
)


def server_error(status: int | None) -> ModelError:
    """这个函数造一条服务器报错：状态是 `status`，带着一段服务器自己说的话。"""
    return ModelError(
        ModelErrorKind.SERVER_ERROR,
        "the service failed",
        status=status,
        snippet=SAID_BY_THE_SERVICE,
    )


def assert_said_as_the_service(sentence: str, settings: ModelSettings) -> None:
    """这个函数断言 `sentence` 是按服务口吻说的，不提 Ollama 和日志，也不引用服务器的原话。"""
    assert sentence.endswith("Nothing was sent to the local model instead.")
    assert "ollama" not in sentence.lower()
    assert "own log" not in sentence
    assert SAID_BY_THE_SERVICE not in sentence
    if settings.plug is Plug.DEEPSEEK:
        assert "DeepSeek" in sentence
    else:
        assert settings.base_url in sentence


@pytest.mark.parametrize("status", [500, 502, 503, 422, None])
@pytest.mark.parametrize("plug", list(PLUGS))
def test_a_server_error_with_no_sentence_of_its_own_is_said_by_the_service(
    plug: str, status: int | None
) -> None:
    """云端和 DeepSeek 两种插头，遇到状态 500、502、503、422 或没有状态的服务器报错。

    都按服务的口吻说；有状态时，句子里带着「(status 状态码)」。
    """
    settings = PLUGS[plug]

    sentence = model_trouble(server_error(status), settings)

    assert_said_as_the_service(sentence, settings)
    if status is not None:
        assert f"(status {status})" in sentence


@pytest.mark.parametrize("plug", list(PLUGS))
def test_a_server_error_known_only_by_its_kind_is_said_the_same_way(plug: str) -> None:
    """只知道是服务器报错、不知道状态时，两种插头也按服务的口吻说，句子里没有「(status」。"""
    settings = PLUGS[plug]

    sentence = model_kind_trouble(ModelErrorKind.SERVER_ERROR, settings)

    assert_said_as_the_service(sentence, settings)
    assert "(status" not in sentence


OWN_WORDS = {
    400: "turned the request down as it was sent",
    401: "did not take the key",
    402: "has no money left on it",
    403: "did not take the key",
}


@pytest.mark.parametrize("status", list(OWN_WORDS))
@pytest.mark.parametrize("plug", list(PLUGS))
def test_the_statuses_with_a_sentence_of_their_own_keep_it(plug: str, status: int) -> None:
    """状态 400、401、402、403 各说各的专属句子，不退回「reported an error of its own」那句。"""
    settings = PLUGS[plug]
    assert OWN_WORDS[status] in CLOUD_FAILURES[(ModelErrorKind.SERVER_ERROR, status)]

    sentence = model_trouble(server_error(status), settings)

    assert OWN_WORDS[status] in sentence
    assert "reported an error of its own" not in sentence


@pytest.mark.parametrize("plug", list(PLUGS))
def test_a_rate_limited_call_keeps_its_own_sentence(plug: str) -> None:
    """状态 429（调用太频繁）仍说它自己的句子，里面有「called too often」。"""
    settings = PLUGS[plug]
    error = ModelError(ModelErrorKind.RATE_LIMITED, "too often", status=429)

    sentence = model_trouble(error, settings)

    assert "called too often" in sentence


def test_the_local_plug_says_it_word_for_word_as_before() -> None:
    """本机插头遇到服务器报错，说的话和以前一字不差：状态 500 时是 `LOCAL_SENTENCE`。"""
    assert model_trouble(server_error(500), LOCAL) == LOCAL_SENTENCE
    assert model_kind_trouble(ModelErrorKind.SERVER_ERROR, LOCAL) == MODEL_FAILURES[
        ModelErrorKind.SERVER_ERROR
    ].format(status="")
