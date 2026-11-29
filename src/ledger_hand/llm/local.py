"""这个文件按设置造出本机 Ollama 插头，外面包一层重试。

重试几次、第一次等多久，都照设置。
不管设置选的是哪种插头，这里一律造本机的，只给只用本机的工具用。
程序自己走 connect.connect_model。
造插头时不发任何请求，第一次发话才碰到服务器。
没有特别的决定。
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import ModelPort
from ledger_hand.settings import ModelSettings


def connect_local_model(
    settings: ModelSettings,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ModelPort:
    """这个函数按设置造本机 Ollama 插头，并按设置的次数重试。

    transport 和 sleep 给测试用：不联网，也不真等。
    """
    return RetryingModel(
        OllamaModel(settings, transport=transport),
        retries=settings.retries,
        first_wait_seconds=settings.retry_wait_seconds,
        sleep=sleep,
    )
