"""这个文件测按状态码说的话，和服务器要求等多久的那句话。

设置用默认的本机插头。模型服务器拒绝调用时，状态码说明原因。
401 和 403 是不收密钥，400 是不收这个请求。
这三个状态各有专属句子，别的状态仍说通用句子。
400 那句引用服务器回答的开头，回答里的密钥（测了三种写法）不会出现。
调用太频繁的服务器若说了要等多久，话里就说，按整秒向上取，最少 1 秒。
用到的值都是编的。
"""

from __future__ import annotations

import json
import urllib.parse

import pytest

from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings, Secret, Variable
from ledger_hand.ui.failure_words import (
    MODEL_FAILURES,
    MODEL_FAILURES_BY_STATUS,
    RATE_LIMITED_FOR,
    model_trouble,
)

KEY = 'sk-invented-"words\\status-0123456789'
SETTINGS = ModelSettings(
    base_url="https://api.example.com/v1", model="invented-cloud-model", api_key=Secret(KEY)
)
S = ModelErrorKind.SERVER_ERROR


def said_for(status: int | None, snippet: str | None = None) -> str:
    """这个函数造一条状态为 `status`、带服务器回答片段 `snippet` 的服务器报错，交回页面上说的话。"""
    return model_trouble(ModelError(S, "invented", status=status, snippet=snippet), SETTINGS)


def test_the_statuses_with_a_sentence_of_their_own_are_these() -> None:
    """服务器报错里，专属句子的状态正好是 400、401、403 三个。"""
    assert set(MODEL_FAILURES_BY_STATUS) == {(S, 400), (S, 401), (S, 403)}


@pytest.mark.parametrize("status", [401, 403])
def test_a_key_refused_says_so_and_where_the_key_is_set(status: int) -> None:
    """状态 401 和 403 都说服务器不收这把密钥，写出状态码和模型名，并说去环境里查密钥那一项。

    话以「start the program again.」结尾。
    """
    sentence = said_for(status)

    assert sentence.startswith(
        "The model server at https://api.example.com/v1 did not take the key"
    )
    assert f"(status {status})" in sentence
    assert f"Check {Variable.KEY.value} in the environment" in sentence
    assert "invented-cloud-model" in sentence
    assert sentence.endswith("start the program again.")


def test_a_request_refused_says_so_with_the_start_of_the_servers_answer() -> None:
    """状态 400 说请求被原样拒绝，引用服务器回答的开头，并说去 Settings 页查模型名。"""
    answer = '{"error": {"message": "Invalid schema for response_format \'reply\'"}}'

    sentence = said_for(400, answer)

    assert "turned the request down as it was sent (status 400)." in sentence
    assert f'Its answer began: "{answer}".' in sentence
    assert "Check the model's name on the Settings page." in sentence
    assert sentence.endswith("turns every call down this way.")


def test_a_request_refused_with_nothing_in_the_answer_leaves_the_quote_out() -> None:
    """状态 400 但服务器没给回答片段时，话里不引用「Its answer began」那一段。"""
    sentence = said_for(400, None)

    assert "Its answer began" not in sentence
    assert "(status 400). Check" in sentence


def test_the_three_sentences_differ_from_the_one_for_the_kind() -> None:
    """状态 500 说的是通用句子；400、401、403 三个状态说的都和它不同。"""
    general = said_for(500)

    assert general == MODEL_FAILURES[S].format(
        address="", model="", seconds="", status=" (status 500)"
    )
    for status in (400, 401, 403):
        assert said_for(status) != general


@pytest.mark.parametrize("status", [404, 405, 418, 422, 500, 503, None])
def test_every_other_status_keeps_the_sentence_of_its_kind(status: int | None) -> None:
    """404、405、418、422、500、503 和没有状态，都仍说通用话。

    通用话以「The model server reported an error of its own」开头。
    """
    assert said_for(status).startswith("The model server reported an error of its own")


@pytest.mark.parametrize(
    "written",
    [KEY, json.dumps(KEY)[1:-1], urllib.parse.quote(KEY, safe="")],
    ids=["as sent", "json", "percent-encoded"],
)
@pytest.mark.parametrize("status", [400, 401, 403])
def test_no_sentence_by_status_holds_the_key_even_from_a_snippet_that_did(
    status: int, written: str
) -> None:
    """状态 400、401、403，回答片段里带着密钥的三种写法，话里都不出现密钥。

    三种写法是原样、JSON 转义后的、百分号编码后的。
    """
    # 插头其实不会让密钥进片段，这里故意放进去。
    sentence = said_for(status, f"Incorrect API key provided: {written}")

    assert KEY not in sentence
    assert written not in sentence


# --- 调用太频繁的服务器要求等的时间 ----------------------------------------


@pytest.mark.parametrize(
    ("wait", "seconds"), [(2.0, "2"), (1.2, "2"), (30.0, "30"), (0.0, "1"), (61.0, "61")]
)
def test_rate_limited_with_a_wait_says_the_wait_in_whole_seconds(wait: float, seconds: str) -> None:
    """服务器要求等 2.0、1.2、30.0、0.0、61.0 秒，话里分别说等 2、2、30、1、61 秒。

    按整秒向上取，0 秒也说 1 秒。
    """
    error = ModelError(
        ModelErrorKind.RATE_LIMITED, "too often", status=429, retry_after_seconds=wait
    )

    sentence = model_trouble(error, SETTINGS)

    assert sentence == RATE_LIMITED_FOR.format(wait=seconds)
    assert f"asked to wait {seconds} seconds" in sentence
    assert "called too often" in sentence
    assert sentence.endswith("Wait that long, then try again.")


def test_rate_limited_without_a_wait_is_said_as_before() -> None:
    """调用太频繁、服务器没说等多久时，说的是以前那句通用话。"""
    error = ModelError(ModelErrorKind.RATE_LIMITED, "too often", status=429)

    assert model_trouble(error, SETTINGS) == MODEL_FAILURES[ModelErrorKind.RATE_LIMITED]
