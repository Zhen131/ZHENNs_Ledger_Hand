"""这个文件是插头测试用的假模型服务，建在 httpx 自带的假传输层上。
本机插头和云端插头的测试都用它；`chat_reply` 造的是 Ollama 格式的回答。

`FakeServer` 用第 N 步回答第 N 个请求并记下它；一步是现成的回答或要抛的错误。
`mock_transport` 把现成的回答当成没读过的数据流交回，和真的网络一样。
另有中途断掉、一点点挤出、永不结束的回答内容，和一个被读才走的时钟。
本文件定义：`SETTINGS`、`chat_reply`、`json_response`、`mock_transport`、
`FakeServer`、`Pieces`、`Endless`、`FakeClock`。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import httpx

from ledger_hand.settings import ModelSettings

# 默认设置，只是不重试、不等待，所以每条测试只会看到一次请求。
SETTINGS = ModelSettings(retries=0, retry_wait_seconds=0.0)

type Step = httpx.Response | Exception


def chat_reply(content: str = '{"fruit": "apple"}', **fields: object) -> dict[str, object]:
    """造出一份 Ollama 聊天接口的正常回答，最外层的字段可以用 `fields` 改掉。"""
    body: dict[str, object] = {
        "model": SETTINGS.model,
        "created_at": "2026-01-02T03:04:05.000000Z",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": "stop",
        "total_duration": 3888024583,
        "prompt_eval_count": 44,
        "eval_count": 14,
    }
    body.update(fields)
    return body


def json_response(status: int, data: object) -> httpx.Response:
    """造出一份带状态码、内容是 `data` 这段 JSON 的回答。"""
    return httpx.Response(status, content=json.dumps(data).encode("utf-8"))


def mock_transport(answer: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    """造出 httpx 的假传输层，每份回答都当成没读过的交回，和真的网络一样。"""

    def handle(request: httpx.Request) -> httpx.Response:
        response = answer(request)
        if not response.is_stream_consumed:
            return response
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=httpx.ByteStream(response.content),
        )

    return httpx.MockTransport(handle)


@dataclass
class FakeServer:
    """用第 N 步回答第 N 个请求，并把收到的请求都记下来。"""

    steps: list[Step]
    requests: list[httpx.Request] = field(default_factory=list)

    @property
    def transport(self) -> httpx.MockTransport:
        """造出交给插头用的假传输层。"""
        return mock_transport(self._answer)

    def sent_json(self, number: int = 0) -> object:
        """把第 `number` 个请求（从 0 数）发出的内容读回来，当成 JSON。"""
        return json.loads(self.requests[number].content)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        if len(self.requests) > len(self.steps):
            raise AssertionError(f"the fake server got request {len(self.requests)} unexpectedly")
        step = self.steps[len(self.requests) - 1]
        if isinstance(step, Exception):
            raise step
        return step


class Pieces(httpx.SyncByteStream):
    """分几块发出的回答内容，发完后还可以再抛一个错，模拟中途断掉。"""

    def __init__(self, pieces: list[bytes], then: Exception | None = None) -> None:
        self._pieces = pieces
        self._then = then

    def __iter__(self) -> Iterator[bytes]:
        yield from self._pieces
        if self._then is not None:
            raise self._then


class Endless(httpx.SyncByteStream):
    """永远不结束的回答内容：同一块反复发。会数自己发了多少块。"""

    def __init__(self, piece: bytes) -> None:
        self._piece = piece
        self.sent = 0

    def __iter__(self) -> Iterator[bytes]:
        while True:
            self.sent += 1
            yield self._piece


class FakeClock:
    """每被读一次，就往前走 `step` 秒的假时钟。"""

    def __init__(self, step: float = 0.0, start: float = 1000.0) -> None:
        self.step = step
        self.now = start
        self.reads = 0

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        self.reads += 1
        return value
