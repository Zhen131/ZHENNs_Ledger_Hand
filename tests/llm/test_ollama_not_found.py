"""这个文件测怎样分清 Ollama 说的「没有这个模型」，和这个地址上别的服务回的 404。
Ollama 说没有模型时，回 404，JSON 的 `error` 里有「not found」和「model」。
别的服务可能回 404 加 `{"error": "Not Found"}`，那不是缺模型，是服务器出错，要保留原状态码。
它存在是为了防把别的 404 错当成缺模型。值都是编的。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.llm.exchange import Answer, Endpoint
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.ollama_reply import read_chat_answer
from ledger_hand.ports import Message, ModelError, ModelErrorKind, Role
from tests.llm.fake_server import SETTINGS, FakeServer, json_response

ENDPOINT = Endpoint(base_url="http://127.0.0.1:11434", api_key=None)
ASKED = "qwen2.5:7b"
HELLO = [Message(Role.USER, "hello")]


def fails_as(status: int, data: object) -> ModelError:
    """给 `read_chat_answer` 一份状态码 `status`、内容是 `data` 的回答，要求它抛 `ModelError`。"""
    answer = Answer(status, json.dumps(data).encode("utf-8"))
    with pytest.raises(ModelError) as caught:
        read_chat_answer(answer, ENDPOINT, requested_model=ASKED, elapsed_seconds=0.1)
    return caught.value


@pytest.mark.parametrize(
    "said",
    [
        # Ollama 自己的两种说法，引号不同。
        'model "qwen9:1b" not found, try pulling it first',
        "model 'qwen9:1b' not found",
        # 同样的话，大小写不同。
        "MODEL qwen9:1b NOT FOUND",
    ],
)
def test_a_404_that_names_a_model_not_found_is_model_not_found(said: str) -> None:
    """404 的 `error` 里有「not found」和「model」时，报 `MODEL_NOT_FOUND`，带状态码 404。
    共 3 种说法：两种引号的写法，和一句全大写的。"""
    error = fails_as(404, {"error": said})

    assert error.kind is ModelErrorKind.MODEL_NOT_FOUND
    assert error.status == 404


@pytest.mark.parametrize(
    "said",
    ["Not Found", "not found", "404 Not Found", "page not found", "route /api/chat not found"],
)
def test_a_404_that_does_not_name_a_model_is_a_server_error_with_its_status(said: str) -> None:
    """404 的 `error` 里没有「model」时，报 `SERVER_ERROR`，带状态码 404。
    例如「Not Found」「page not found」。回话开头里留着这句话。"""
    error = fails_as(404, {"error": said})

    assert error.kind is ModelErrorKind.SERVER_ERROR
    assert error.status == 404
    assert error.snippet is not None and said in error.snippet


def test_the_whole_plug_sorts_another_services_404_as_a_server_error() -> None:
    """整个本机插头收到 404 加 `{"error": "Not Found"}`，报 `SERVER_ERROR`，带状态码 404。"""
    server = FakeServer([json_response(404, {"error": "Not Found"})])

    with pytest.raises(ModelError) as caught:
        OllamaModel(SETTINGS, transport=server.transport).chat(HELLO)

    assert caught.value.kind is ModelErrorKind.SERVER_ERROR
    assert caught.value.status == 404
