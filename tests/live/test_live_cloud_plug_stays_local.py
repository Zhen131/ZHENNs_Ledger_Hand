"""这个文件测：设置的地址不在本机时，云端插头那条真模型测试要跳过，什么也不发。
那条测试带着一把编的密钥，只该发给本机 Ollama 的 OpenAI 式接口，不能发到云服务。
这个文件没有 `live_model` 标记，平时的快档就会跑，而且网络防线开着：真发了就会报错。
它存在是防云端插头那条测试哪天改坏，把编的密钥带去云服务。
"""

from __future__ import annotations

import os

import pytest

from ledger_hand.settings import ENV_PREFIX, Variable
from tests.live.test_live_cloud_plug import (
    test_the_cloud_plug_gets_a_valid_reply_from_the_local_openai_style_endpoint as live_check,
)


@pytest.mark.parametrize(
    "address", ["https://api.example.com/v1", "http://192.0.2.7:8080", "http://127.0.0.2:11434"]
)
def test_the_live_check_skips_without_sending_when_the_address_is_elsewhere(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    """地址设成 https://api.example.com/v1、http://192.0.2.7:8080 或 http://127.0.0.2:11434 时，
    那条测试要分别跳过，原因里有 `is not on this machine`。
    127.0.0.2 虽是回环地址，但不在本机名单里。"""
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    monkeypatch.setenv(Variable.URL.value, address)

    with pytest.raises(pytest.skip.Exception, match="is not on this machine"):
        live_check()
