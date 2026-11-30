"""这个文件是基线测试用的帮手：把默认设置发给本机模型的请求原样记下来。

一个模型设置都不填时，程序找的是本机的 Ollama。
这里把程序会发的三类调用各发一遍，每个请求记下方式、地址、请求头和内容。
三类是带回答表的抽取、前面有调用没拿到结果的助手、给识图模型看图。
时刻和时区写死。假服务一律回 400，400 不重试，所以每次调用只发一个请求。
`golden/local-requests.json` 是接上 DeepSeek 前在旧代码上记的，基线测试拿它来比。
定义：`GOLDEN`、`NOW`、`ZONE`、`capture`。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx

from ledger_hand.assistant.prompting import system_message
from ledger_hand.assistant.tools import tool_specs
from ledger_hand.extraction.extractor import extract
from ledger_hand.flows.assisting import DEFAULT_PROMPT
from ledger_hand.llm.connect import connect_model, connect_vision_model
from ledger_hand.ports import (
    Message,
    ModelError,
    Picture,
    PictureKind,
    Role,
    ToolCall,
    ToolCallTurn,
    ToolResult,
)
from ledger_hand.settings import load_model_settings
from ledger_hand.ui.setting_text import plug_in_use
from tests.llm.fake_server import mock_transport

GOLDEN = Path(__file__).parent / "golden" / "local-requests.json"
NOW = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)
ZONE = "Europe/Budapest"
_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


def _history() -> list[Message | ToolCallTurn | ToolResult]:
    """造出前面几步：一次调用连同它的结果，再有两次调用没拿到结果。"""
    return [
        Message(Role.USER, "我现在持有哪些币？"),
        ToolCallTurn(text="", calls=(ToolCall(name="get_positions", arguments={}),)),
        ToolResult(name="get_positions", content='{"positions": [{"asset": "BTC"}]}'),
        Message(Role.ASSISTANT, "你持有 BTC。"),
        Message(Role.USER, "看看我上个月的 BTC 买入"),
        ToolCallTurn(
            text="我查一下。",
            calls=(
                ToolCall(
                    name="list_trades",
                    arguments={"period": "上个月", "asset": "BTC", "side": "buy"},
                ),
                ToolCall(name="list_assets", arguments={}),
            ),
        ),
        Message(Role.USER, "算了，再说一遍持仓"),
    ]


def capture() -> dict[str, object]:
    """记下三次调用发出的每个请求，再加上设置页里说明当前插头的那一行。"""
    seen: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(
            {
                "method": request.method,
                "url": str(request.url),
                "headers": dict(request.headers.items()),
                "body": request.content.decode("utf-8"),
            }
        )
        return httpx.Response(400, content=b'{"error": "invented refusal"}')

    settings = load_model_settings({})
    transport = mock_transport(answer)
    model = connect_model(settings, transport=transport, sleep=lambda _: None)
    extract("昨天买了 0.5 个 BTC，单价 60000 美元", model, now=NOW, zone=ZONE)
    items = [system_message(DEFAULT_PROMPT, NOW, ZONE), *_history()]
    # 被 400 拒绝是预料中的事，这里只要请求本身。
    try:
        model.chat_with_tools(items, tool_specs())
    except ModelError as error:
        assert error.status == 400
    vision = connect_vision_model(settings, transport=transport, sleep=lambda _: None)
    try:
        vision.chat_with_pictures(
            [Message(Role.USER, "read this order")], [Picture(_PNG, PictureKind.PNG)]
        )
    except ModelError as error:
        assert error.status == 400
    return {"plug_line": plug_in_use(settings), "requests": seen}
