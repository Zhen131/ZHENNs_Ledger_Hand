"""这个文件测藏密钥要花多久：回答越长花的时间成比例涨，不管回答里装的是什么。
服务器若回一长串反斜杠或转义，藏密钥就不能慢。
否则回答大小的上限和每次调用的期限就成了摆设。
它存在是为了防藏密钥的办法写慢了，一个长回答就能拖住程序几分钟。
先用 16 KiB 的短回答快速查，再用 1 MiB 的回答查。密钥都是编的。
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable

import httpx
import pytest

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.error_text import HIDDEN, hide, snippet
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.ports import Message, ModelError, ModelPort, Role
from ledger_hand.settings import ModelSettings, Secret
from tests.llm.fake_cloud import CLOUD_SETTINGS
from tests.llm.fake_server import mock_transport

# 这把假密钥含各种写法要转义的字符，包括反斜杠。
KEY = "sk-invented-\"time\\key%41&<b>/'end"
SHORT = 16 * 1024
LONG = 1024 * 1024
# 短回答的界限 0.5 秒，是让时间随长度平方增长的做法过不了。
# 长回答 1 MiB 的界限是 1 秒。
SHORT_BOUND_SECONDS = 0.5
LONG_BOUND_SECONDS = 1.0
HELLO = [Message(Role.USER, "hello")]

SHAPES = {
    "backslashes": "\\",
    "backslash and a letter": "\\a",
    "percent escapes": "%41",
    "numbered entities": "&#65;",
    "unicode escapes": "\\u0041",
    "every escape and backslashes": "\\\\u0041%41&amp;\\",
}


def body(shape: str, size: int) -> str:
    """造出由一种写法的单位重复到 `size` 个字符左右的长文字。"""
    unit = SHAPES[shape]
    return unit * (size // len(unit))


def timed(work: Callable[[], object]) -> float:
    """跑一遍 `work`，返回它花了多少秒。"""
    started = time.perf_counter()
    work()
    return time.perf_counter() - started


@pytest.mark.parametrize("shape", list(SHAPES))
def test_hiding_the_key_in_a_long_text_of_escapes_takes_time_in_step_with_its_length(
    shape: str,
) -> None:
    """对 6 种长文字（反斜杠、百分号转义、数字实体、Unicode 转义等）各查一次。
    16 KiB 的藏密钥要在 0.5 秒内完成，1 MiB 的回答取回话开头要在 1 秒内完成。"""
    secret = Secret(KEY)

    assert timed(lambda: hide(body(shape, SHORT), secret)) < SHORT_BOUND_SECONDS
    assert timed(lambda: snippet(body(shape, LONG).encode(), secret)) < LONG_BOUND_SECONDS


def test_the_key_written_back_at_the_end_of_a_long_text_of_escapes_is_hidden_in_time() -> None:
    """1 MiB 的反斜杠加字母之后，末尾写回一把转义过的密钥。
    这把密钥照样要被藏起来，结果以占位符结尾，花的时间在 1 秒内。"""
    secret = Secret(KEY)
    written = KEY.replace("\\", "\\\\").replace('"', '\\"')
    text = body("backslash and a letter", LONG) + " " + written

    started = time.perf_counter()
    hidden = hide(text, secret)
    took = time.perf_counter() - started

    assert hidden.endswith(" " + HIDDEN)
    assert took < LONG_BOUND_SECONDS


def local(transport: httpx.BaseTransport) -> ModelPort:
    """造出带假密钥、不重试的本机插头，请求走传进来的假传输层。"""
    settings = ModelSettings(api_key=Secret(KEY), retries=0, retry_wait_seconds=0.0)
    return OllamaModel(settings, transport=transport)


def cloud(transport: httpx.BaseTransport) -> ModelPort:
    """造出带假密钥的云端插头，请求走传进来的假传输层。"""
    return CloudModel(dataclasses.replace(CLOUD_SETTINGS, api_key=Secret(KEY)), transport=transport)


PLUGS = {"local": local, "cloud": cloud}


def failing_in(plug: str, status: int, content: str) -> float:
    """让 `plug` 这种插头收到状态码 `status`、正文 `content` 的回答，
    要求它抛 `ModelError`，返回从调用到抛错花的秒数。"""
    transport = mock_transport(lambda _: httpx.Response(status, content=content.encode()))
    model = PLUGS[plug](transport)
    started = time.perf_counter()
    with pytest.raises(ModelError):
        model.chat(HELLO)
    return time.perf_counter() - started


@pytest.mark.parametrize("status", [400, 200])
@pytest.mark.parametrize("plug", list(PLUGS))
def test_an_answer_of_backslashes_is_handed_back_as_fast_as_a_plain_one(
    plug: str, status: int
) -> None:
    """本机和云端两种插头，收到状态码 400 或 200 的回答时，都要抛错。
    16 KiB 反斜杠在 0.5 秒内抛出；1 MiB 的普通字符和 1 MiB 的反斜杠，各在 1 秒内抛出。"""
    assert failing_in(plug, status, body("backslashes", SHORT)) < SHORT_BOUND_SECONDS

    plain = failing_in(plug, status, "x" * LONG)
    backslashes = failing_in(plug, status, body("backslashes", LONG))

    assert plain < LONG_BOUND_SECONDS
    assert backslashes < LONG_BOUND_SECONDS
