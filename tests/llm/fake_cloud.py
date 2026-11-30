"""这个文件是云端插头测试用的帮手：配好的设置、正常的回答、服务端会发的报错。

这里的东西全是编的：地址 `example.com` 不属于任何服务，密钥是一把假密钥。
请求不会离开本进程，因为插头拿到的永远是 `fake_server` 里的假传输层。
回答的格式照着 OpenAI 风格的聊天接口来。

本文件定义的名字：`KEY`、`ADDRESS`、`MODEL`、`CLOUD_SETTINGS`、
`completion`、`error_body`。
"""

from __future__ import annotations

from ledger_hand.settings import ModelSettings, Secret

KEY = "sk-invented-cloud-0123456789abcdef"
ADDRESS = "https://api.example.com/v1"
MODEL = "invented-cloud-model"
# 带一把假密钥的云端设置：不重试、不等待，所以每条测试只会看到一次请求。
CLOUD_SETTINGS = ModelSettings(
    base_url=ADDRESS, model=MODEL, api_key=Secret(KEY), retries=0, retry_wait_seconds=0.0
)


def completion(
    content: object = '{"fruit": "apple"}', *, finish: object = "stop", **fields: object
) -> dict[str, object]:
    """造出一份正常回答的内容，最外层的字段可以用 `fields` 改掉。"""
    body: dict[str, object] = {
        "id": "chatcmpl-invented-1",
        "object": "chat.completion",
        "created": 1791000000,
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish,
            }
        ],
        "usage": {"prompt_tokens": 812, "completion_tokens": 9, "total_tokens": 821},
    }
    body.update(fields)
    return body


def error_body(
    message: str, *, kind: str | None = None, code: str | None = None
) -> dict[str, object]:
    """造出一份报错的内容，格式和这类服务发来的一样。"""
    return {"error": {"message": message, "type": kind, "param": None, "code": code}}
