"""这个文件是本机插头：对着 Ollama 自己的聊天接口说话的模型接口。

OllamaModel 把每次调用发到设置里那台 Ollama 服务器的 POST /api/chat。
它等整个回复到齐（不流式），连同这次调用的记录一起返回，失败就抛六种 ModelError 之一。
它只试一次，重试是 retry.py 的事，local.connect_local_model 把两者接在一起。
带图片、带工具的调用也发到同一个接口，发什么写在 ollama_request.py。
读回答分别在 ollama_reply.py 和 ollama_tool_reply.py。

用 Ollama 自己的接口，不用它的 OpenAI 式接口，因为只有自己的接口收 num_ctx，
也就是模型一次读多长。
这个文件不写磁盘，也不记人说过什么。每次调用自己连、自己断。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import httpx

from ledger_hand.llm.exchange import Answer, Endpoint, exchange
from ledger_hand.llm.ollama_reply import read_chat_answer
from ledger_hand.llm.ollama_request import CHAT_PATH, chat_body, picture_body, tool_body
from ledger_hand.llm.ollama_tool_reply import read_tool_answer
from ledger_hand.llm.request_body import encode
from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelParameters,
    ModelReply,
    Picture,
    ToolReply,
    ToolSpec,
)
from ledger_hand.settings import ModelSettings


def parameters_from(settings: ModelSettings) -> ModelParameters:
    """这个函数把设置里的默认参数取出来，打包成 ModelParameters。

    取的是 temperature、top_p、max_reply_tokens、context_tokens、timeout_seconds 这五样。
    """
    return ModelParameters(
        temperature=settings.temperature,
        top_p=settings.top_p,
        max_reply_tokens=settings.max_reply_tokens,
        context_tokens=settings.context_tokens,
        timeout_seconds=settings.timeout_seconds,
    )


class OllamaModel:
    """这个类是对着 Ollama 服务器说话的模型接口，每次调用只试一次。

    默认参数来自设置，一次调用可以另传。
    要不要让模型先想（think）也来自设置。
    造插头时读一次，之后每次调用都一样地发，带不带图片都一样。
    用掉的时间在这边量，从发出去量到整个回答到齐。
    所以模型还没进内存时，加载的时间也算在内。
    带图片的调用，图片放在最后一条消息里。不会看图的模型，会被服务器拒绝，算服务器出错。

    transport、clock、wall_clock 给测试用：假的传输层、不必走字的钟，
    和读 Retry-After 日期时用的现在时间。

    什么时候出错：settings 不是 ModelSettings，抛 TypeError。
    """

    def __init__(
        self,
        settings: ModelSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if not isinstance(settings, ModelSettings):
            raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
        self._model = settings.model
        self._thinking = settings.think
        self._defaults = parameters_from(settings)
        self._endpoint = Endpoint(
            base_url=settings.base_url,
            api_key=settings.api_key,
            transport=transport,
            clock=clock,
            wall_clock=wall_clock,
        )

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        chosen = self._defaults if parameters is None else parameters
        content = encode(
            chat_body(self._model, messages, reply_schema, chosen, thinking=self._thinking)
        )
        return self._send(content, chosen)

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        chosen = self._defaults if parameters is None else parameters
        content = encode(
            picture_body(self._model, messages, pictures, chosen, thinking=self._thinking)
        )
        return self._send(content, chosen)

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        chosen = self._defaults if parameters is None else parameters
        content = encode(tool_body(self._model, items, tools, chosen, thinking=self._thinking))
        answer, elapsed = self._exchange(content, chosen)
        return read_tool_answer(
            answer, self._endpoint, requested_model=self._model, elapsed_seconds=elapsed
        )

    def _send(self, content: bytes, chosen: ModelParameters) -> ModelReply:
        """这个方法发出一个请求正文，并读它的回答。"""
        answer, elapsed = self._exchange(content, chosen)
        return read_chat_answer(
            answer,
            self._endpoint,
            requested_model=self._model,
            elapsed_seconds=elapsed,
        )

    def _exchange(self, content: bytes, chosen: ModelParameters) -> tuple[Answer, float]:
        """这个方法发出一个请求正文，返回回答，和从发出到回答到齐用了几秒。"""
        clock = self._endpoint.clock
        started = clock()
        answer = exchange(
            self._endpoint,
            "POST",
            CHAT_PATH,
            content=content,
            timeout_seconds=chosen.timeout_seconds,
        )
        return answer, clock() - started
