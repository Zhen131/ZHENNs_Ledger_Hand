"""这个文件是 DeepSeek 插头测试用的帮手：配好的设置，和 DeepSeek 格式的回答。

这里的东西全是编的，密钥是假密钥。请求不会离开本进程，
因为插头拿到的永远是假传输层。回答的格式照 DeepSeek 聊天接口
在 2026-11-27 的回答来写。
本文件定义：`KEY`、`GENERAL_KEY`、`deepseek_settings`、`tool_completion`、`sent_body`。
"""

from __future__ import annotations

import dataclasses
import json

import httpx

from ledger_hand.settings import ModelSettings, Plug, Secret, effective_settings
from tests.llm.fake_cloud import completion

KEY = "sk-invented-deepseek-0123456789abcdef"
GENERAL_KEY = "sk-invented-general-0123456789abcdef"


def deepseek_settings(**changed: object) -> ModelSettings:
    """造出 DeepSeek 插头实际生效的设置，带假密钥，不重试、不等待，`changed` 里的项会覆盖。"""
    read = ModelSettings(
        plug=Plug.DEEPSEEK, deepseek_key=Secret(KEY), retries=0, retry_wait_seconds=0.0
    )
    return effective_settings(dataclasses.replace(read, **changed))  # type: ignore[arg-type]


def tool_completion(*calls: tuple[str, str], content: object = "") -> dict[str, object]:
    """造出一份要求调用工具的回答：每个工具有名字，参数写成 JSON 文字。"""
    body = completion(content, finish="tool_calls", model="deepseek-v4-pro")
    message = body["choices"][0]["message"]  # type: ignore[index]
    message["tool_calls"] = [
        {
            "index": number,
            "id": f"call_from_the_service_{number}",
            "type": "function",
            "function": {"name": name, "arguments": arguments},
        }
        for number, (name, arguments) in enumerate(calls)
    ]
    return body


def sent_body(request: httpx.Request) -> dict[str, object]:
    """把请求里发出去的内容读回来，当成一个字典。"""
    loaded = json.loads(request.content.decode("utf-8"))
    assert isinstance(loaded, dict)
    return loaded
