"""这个文件测「找不到模型」这句话，按设置里选的插头来说。

用本机插头时，服务器没有的模型要靠 Ollama 装，话里说怎么装，和以前一字不差。
云端服务自己有一份模型列表，所以用云端插头时，话里写出地址和模型名。
话里让人去 Settings 页和服务的列表看，从不提 Ollama。
只知道失败种类的情况，也按同样的办法找这句话。
用到的值都是编的，地址和模型名里没有「ollama」，这样查这个词查的就是句子本身。
"""

from __future__ import annotations

import dataclasses

import pytest

from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Plug, Secret
from ledger_hand.ui import failure_words
from ledger_hand.ui.failure_words import (
    MODEL_FAILURES,
    MODEL_FAILURES_BY_PLUG,
    model_kind_trouble,
    model_trouble,
)

LOCAL = ModelSettings(base_url="http://127.0.0.1:59999", model="invented-model:3b")
CLOUD = dataclasses.replace(
    LOCAL,
    plug=Plug.CLOUD,
    base_url="http://127.0.0.1:59999/v1",
    api_key=Secret("sk-invented-plug-words-0123456789"),
)
# 手写出来的本机插头那句话，是它一直以来的样子。
LOCAL_SENTENCE = (
    "The server at http://127.0.0.1:59999 has no model named invented-model:3b. Check the "
    "name on the Settings page, or install the model with Ollama (ollama pull invented-model:3b)."
)
NOT_FOUND = ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no such model", status=404)


def test_the_values_hold_no_word_ollama() -> None:
    """本文件用的两份设置，地址和模型名里都没有「ollama」这个词，不分大小写。"""
    for settings in (LOCAL, CLOUD):
        assert "ollama" not in settings.base_url.lower()
        assert "ollama" not in settings.model.lower()


@pytest.mark.parametrize("status", [None, 404])
def test_the_local_plug_says_it_word_for_word_as_before(status: int | None) -> None:
    """本机插头遇到找不到模型，不管状态是没有还是 404，说的都是那句老话，一字不差。"""
    error = ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no such model", status=status)

    assert model_trouble(error, LOCAL) == LOCAL_SENTENCE


@pytest.mark.parametrize("status", [None, 404])
def test_the_cloud_plug_names_the_address_and_the_model_but_not_ollama(
    status: int | None,
) -> None:
    """云端插头遇到找不到模型，不管状态是没有还是 404，话里写出地址和模型名，不提 Ollama。

    话里还指向 Settings 页和「list of models」，以句号结尾，没有没填的花括号。
    """
    error = ModelError(ModelErrorKind.MODEL_NOT_FOUND, "no such model", status=status)

    sentence = model_trouble(error, CLOUD)

    assert "http://127.0.0.1:59999/v1" in sentence
    assert "invented-model:3b" in sentence
    assert "ollama" not in sentence.lower()
    assert "Settings page" in sentence
    assert "list of models" in sentence
    assert sentence.endswith(".")
    assert "{" not in sentence and "}" not in sentence


def test_the_cloud_template_itself_never_mentions_ollama() -> None:
    """云端那句话的模板本身，不含「ollama」这个词。"""
    template = MODEL_FAILURES_BY_PLUG[(ModelErrorKind.MODEL_NOT_FOUND, Plug.CLOUD)]

    assert "ollama" not in template.lower()


def test_the_cloud_sentence_is_unlike_the_local_one_and_every_other_kind() -> None:
    """云端的这句话，和本机的不同，也和云端其他每种失败的话不同。其他各种失败的话彼此也不同。"""
    cloud = model_trouble(NOT_FOUND, CLOUD)
    others = [
        model_trouble(ModelError(kind, "invented"), CLOUD)
        for kind in ModelErrorKind
        if kind is not ModelErrorKind.MODEL_NOT_FOUND
    ]

    assert cloud != model_trouble(NOT_FOUND, LOCAL)
    assert cloud not in others
    assert len(set(others)) == len(others)


def test_the_plugs_table_leaves_the_kinds_table_as_it_was() -> None:
    """按种类的话表里，找不到模型那句仍有装模型的命令。

    按插头的话表里，只有云端和 DeepSeek 这两种找不到模型。
    """
    assert "ollama pull {model}" in MODEL_FAILURES[ModelErrorKind.MODEL_NOT_FOUND]
    assert set(MODEL_FAILURES_BY_PLUG) == {
        (ModelErrorKind.MODEL_NOT_FOUND, Plug.CLOUD),
        (ModelErrorKind.MODEL_NOT_FOUND, Plug.DEEPSEEK),
    }


@pytest.mark.parametrize("status", [401, 403, 400])
def test_the_statuses_sentences_are_the_services_own_with_a_cloud_plug(status: int) -> None:
    """云端插头遇到状态 401、403、400，说的和本机插头不同，是服务自己的话。

    话里不提 Ollama，结尾是「Nothing was sent to the local model instead.」。
    """
    error = ModelError(ModelErrorKind.SERVER_ERROR, "refused", status=status)

    cloud = model_trouble(error, CLOUD)

    assert cloud != model_trouble(error, dataclasses.replace(CLOUD, plug=Plug.LOCAL))
    assert "ollama" not in cloud.lower()
    assert cloud.endswith("Nothing was sent to the local model instead.")


def test_a_status_with_its_own_sentence_comes_before_the_plug(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到模型的 404 状态若配了专属句子，云端插头先说这句，不说按插头的那句。

    只知道种类、不知道状态时，仍说云端那句，不提 Ollama。
    """
    by_status = {**failure_words.MODEL_FAILURES_BY_STATUS}
    by_status[(ModelErrorKind.MODEL_NOT_FOUND, 404)] = "Said for the status {status}."
    monkeypatch.setattr(failure_words, "MODEL_FAILURES_BY_STATUS", by_status)

    assert model_trouble(NOT_FOUND, CLOUD) == "Said for the status  (status 404)."
    assert "ollama" not in model_kind_trouble(ModelErrorKind.MODEL_NOT_FOUND, CLOUD).lower()


def test_a_rate_limited_wait_is_said_for_either_plug() -> None:
    """调用太频繁、服务器要求等 3 秒时，本机和云端两种插头的话里都说「wait 3 seconds」。"""
    error = ModelError(ModelErrorKind.RATE_LIMITED, "slow down", status=429, retry_after_seconds=3)

    for settings in (LOCAL, CLOUD):
        assert "wait 3 seconds" in model_trouble(error, settings)


@pytest.mark.parametrize("kind", list(ModelErrorKind))
@pytest.mark.parametrize("settings", [LOCAL, CLOUD], ids=["local", "cloud"])
def test_a_kind_alone_is_looked_up_as_a_failure_of_that_kind(
    kind: ModelErrorKind, settings: ModelSettings
) -> None:
    """每一种失败、本机和云端两种插头，只给种类查到的话，和给一条这种失败查到的相同。"""
    assert model_kind_trouble(kind, settings) == model_trouble(ModelError(kind, "x"), settings)


def test_a_kind_alone_with_the_cloud_plug_uses_the_cloud_sentence() -> None:
    """只给「找不到模型」这个种类：云端插头查到云端那句，不提 Ollama；本机插头查到老话。"""
    sentence = model_kind_trouble(ModelErrorKind.MODEL_NOT_FOUND, CLOUD)

    assert sentence == model_trouble(NOT_FOUND, CLOUD)
    assert "ollama" not in sentence.lower()
    assert model_kind_trouble(ModelErrorKind.MODEL_NOT_FOUND, LOCAL) == LOCAL_SENTENCE
