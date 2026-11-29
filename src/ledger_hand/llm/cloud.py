"""这个文件是云端插头：对着 OpenAI 式聊天接口说话的模型接口。

CloudModel 把每次调用发到设置里那个服务的 POST <地址>/chat/completions，密钥放在 Bearer 头里。
它等整个回复到齐（不流式），连同这次调用的记录一起返回，失败就抛六种 ModelError 之一。
它只试一次，重试是 retry.py 的事，connect.py 把两者接在一起。
发什么写在 cloud_request.py，读什么写在 cloud_reply.py。

设置合不合云端服务，在 connect.py 挑插头时查，这个类拿到什么设置就用什么。
这个插头不发图片，图片只走本机插头。它不写磁盘，也不记人说过什么。
一个决定：不把服务回的任何字写进错误，连读不懂的回复也不写。
2026-11-27 实测 DeepSeek 会把被拒密钥的末四位写回来，详见 _quiet。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence

import httpx

from ledger_hand.llm.cloud_reply import read_completion, read_tool_completion
from ledger_hand.llm.cloud_request import CHAT_PATH, chat_body, tool_body
from ledger_hand.llm.exchange import Answer, Endpoint, exchange
from ledger_hand.llm.ollama import parameters_from
from ledger_hand.llm.reply_json import json_object_or_none
from ledger_hand.llm.request_body import encode
from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelReply,
    Picture,
    ToolReply,
    ToolSpec,
)
from ledger_hand.settings import (
    SERVICES,
    ModelSettings,
    Plug,
    ReplyFormat,
    Variable,
    key_in_use,
)

# 带图片的调用为什么被拒，并点名选插头的那个设置。
NO_PICTURES = (
    "the cloud plug sends no pictures; pictures are read through the local plug only. "
    f"Set {Variable.PLUG.value} to {Plug.LOCAL.value} to read a picture."
)

# 云端插头下，连接失败只说这几句，不用连接自己的话。
_CONNECTION_WORDS = {
    ModelErrorKind.UNREACHABLE: "cannot reach the model server at {address}",
    ModelErrorKind.SERVER_ERROR: (
        "the exchange with the model server at {address} failed in a way no other kind fits"
    ),
}

# 本进程里，服务因提示词没有 json 这个词而拒绝 response_format 的插头。
# 它们以后的调用都不带 response_format。
_DROPPED: set[Plug] = set()


def reply_format_now(plug: Plug) -> ReplyFormat:
    """这个函数说明现在这个进程里，对这个插头怎么要「表格式」的回复。

    没有固定设置的服务，一律用 JSON_SCHEMA。
    有固定设置的服务用它自己的写法，但被拒过一次的，改成 NOT_SENT（不发）。
    """
    service = SERVICES.get(plug)
    if service is None:
        return ReplyFormat.JSON_SCHEMA
    if plug in _DROPPED:
        return ReplyFormat.NOT_SENT
    return service.reply_format


def forget_dropped_formats() -> None:
    """这个函数让每个服务回到它自己的提问写法，给测试用。"""
    _DROPPED.clear()


class CloudModel:
    """这个类是对着 OpenAI 式聊天接口说话的模型接口，每次调用只试一次。

    传进来的是生效后的设置（settings.effective_settings），地址和模型就是调用要去的。
    发出去的密钥是 key_in_use 读到的：deepseek 插头用 DeepSeek 自己那把，别的用通用那把。
    默认参数来自设置，和本机插头一样（ollama.parameters_from），一次调用可以另传。
    用掉的时间在这边量，从发出去量到整个回答到齐。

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
        self._plug = settings.plug
        service = SERVICES.get(settings.plug)
        self._fields: Mapping[str, object] = {} if service is None else service.fields
        self._defaults = parameters_from(settings)
        self._endpoint = Endpoint(
            base_url=settings.base_url,
            api_key=key_in_use(settings),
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
        """这个方法发一次聊天，返回回复和这次调用的记录，失败抛 ModelError。

        有的服务只收 JSON 对象，提示词里没有 json 这个词就拒绝。
        拒绝的样子是：状态码 400，报错里有 json，而且这次调用带了 response_format。
        这时本进程不再用这种提问写法，这次调用去掉它再发一次。
        不往提示词里补字：每个插头发的都是同样的话。
        """
        chosen = self._defaults if parameters is None else parameters
        asked = reply_format_now(self._plug)

        def body(way: ReplyFormat) -> dict[str, object]:
            return chat_body(
                self._model, messages, reply_schema, chosen, reply_format=way, fields=self._fields
            )

        started = self._endpoint.clock()
        answer = self._send(body(asked), chosen)
        if reply_schema is not None and asked is ReplyFormat.JSON_OBJECT and _wants_json(answer):
            _DROPPED.add(self._plug)
            answer = self._send(body(ReplyFormat.NOT_SENT), chosen)
        elapsed = self._endpoint.clock() - started
        try:
            return read_completion(
                answer, self._endpoint, requested_model=self._model, elapsed_seconds=elapsed
            )
        except ModelError as error:
            raise self._quiet(error) from None

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法在发出任何东西之前就拒绝：这个插头不发图片。

        抛的是 ValueError，并点名 plug 设置。这是调用方的错，不是模型失败，
        所以不会被重试，也不属于六种失败里的任何一种。
        """
        raise ValueError(NO_PICTURES)

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        """这个方法发一次带工具的聊天，按 OpenAI 的写法给模型工具，并读回它的工具调用。

        写法在 cloud_request.tool_body，读法在 cloud_reply.read_tool_completion。
        什么时候出错：失败抛 ModelError。
        """
        chosen = self._defaults if parameters is None else parameters
        body = tool_body(self._model, items, tools, chosen, fields=self._fields)
        started = self._endpoint.clock()
        answer = self._send(body, chosen)
        elapsed = self._endpoint.clock() - started
        try:
            return read_tool_completion(
                answer, self._endpoint, requested_model=self._model, elapsed_seconds=elapsed
            )
        except ModelError as error:
            raise self._quiet(error) from None

    def _send(self, body: Mapping[str, object], chosen: ModelParameters) -> Answer:
        try:
            return exchange(
                self._endpoint,
                "POST",
                CHAT_PATH,
                content=encode(body),
                timeout_seconds=chosen.timeout_seconds,
            )
        except ModelError as error:
            raise self._quiet(error) from None

    def _quiet(self, error: ModelError) -> ModelError:
        """这个方法在云端和 deepseek 插头下，把错误里服务回的内容去掉。

        状态码 200 却读不懂的回复也一样。
        试用脚本会把它的开头打印出来、存进结果文件，而服务的话里可能写回了密钥。
        连接失败时，连接自己的话也去掉。
        它可能重复发出去的东西，而且说明发生了什么也用不着它。
        本机插头原样返回错误。
        """
        if self._plug is Plug.LOCAL:
            return error
        message = error.message
        if error.status is None and error.kind in _CONNECTION_WORDS:
            message = _CONNECTION_WORDS[error.kind].format(address=self._endpoint.base_url)
        if message == error.message and error.snippet is None:
            return error
        return ModelError(
            error.kind,
            message,
            status=error.status,
            retry_after_seconds=error.retry_after_seconds,
        )


def _wants_json(answer: Answer) -> bool:
    """这个函数判断一次调用是不是因为提示词里没有 json 这个词被拒。

    举例：状态码是 400，报错信息里有 "json"，答 True。状态码是 401，答 False。
    """
    if answer.status != 400:
        return False
    data = json_object_or_none(answer)
    error = None if data is None else data.get("error")
    said = error.get("message") if isinstance(error, dict) else None
    text = said if isinstance(said, str) else answer.body.decode("utf-8", errors="replace")
    return "json" in text.lower()
