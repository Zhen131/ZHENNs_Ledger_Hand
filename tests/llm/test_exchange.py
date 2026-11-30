"""这个文件测和模型服务器做一次 HTTP 来回：连接失败、状态码、回答正文各怎么分类。

它存在是为了防三种出错：
把连不上、超时、服务器出错混成一类，让上层用错办法；
不停发或压缩过的回答把内存撑满；
密钥跑到请求头以外的地方，或请求绕道环境里的网络中转。
测试里的服务器和时钟都是假的，密钥是编的。
"""

from __future__ import annotations

import gzip

import httpx
import pytest

from ledger_hand.llm.exchange import (
    MAX_ANSWER_BYTES,
    Answer,
    Endpoint,
    exchange,
    failure_for_status,
    malformed,
)
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import Secret
from tests.llm.fake_server import Endless, FakeClock, FakeServer, Pieces

BASE = "http://127.0.0.1:11434"


def endpoint(server: FakeServer, clock: FakeClock | None = None) -> Endpoint:
    """造出指向假服务器、不带密钥的请求目的地，不传时钟就用不走字的假时钟。"""
    return Endpoint(
        base_url=BASE, api_key=None, transport=server.transport, clock=clock or FakeClock()
    )


def send(server: FakeServer, clock: FakeClock | None = None, timeout: float = 30) -> Answer:
    """向假服务器发一个 POST 请求，返回读到的回答；期限默认 30 秒。"""
    return exchange(
        endpoint(server, clock), "POST", "/api/chat", content=b"{}", timeout_seconds=timeout
    )


def fails_as(server: FakeServer, clock: FakeClock | None = None, timeout: float = 30) -> ModelError:
    """发一个请求，要求它抛出 `ModelError`，把这个错误交回来。"""
    with pytest.raises(ModelError) as caught:
        send(server, clock, timeout)
    return caught.value


# --- 连接失败 -----------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("[Errno 61] Connection refused"),
        httpx.ConnectError("[Errno 8] nodename nor servname provided, or not known"),
        httpx.ConnectError(""),
        httpx.UnsupportedProtocol("Request URL has an unsupported protocol 'ftp://'."),
        httpx.InvalidURL("Invalid port"),
    ],
)
def test_a_connection_that_cannot_be_made_is_unreachable(error: Exception) -> None:
    """连不上或地址用不了时，报 `UNREACHABLE`。例如连接被拒绝、域名解析不了、
    协议是 ftp、端口写错。错误信息带服务器地址，末尾是原错误的话，没有话就写错误类型名。"""
    found = fails_as(FakeServer([error]))

    assert found.kind is ModelErrorKind.UNREACHABLE
    assert BASE in found.message
    assert found.message.rstrip().endswith(str(error) or type(error).__name__)


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectTimeout("timed out"),
        httpx.ReadTimeout("timed out"),
        httpx.WriteTimeout("timed out"),
        httpx.PoolTimeout("timed out"),
    ],
)
def test_any_wait_past_its_limit_is_timed_out(error: Exception) -> None:
    """连接、发送、读回答、等连接池这四种等待超时，都报 `TIMED_OUT`。
    期限设 7.5 秒时，信息里写着「within 7.5 seconds」。"""
    found = fails_as(FakeServer([error]), timeout=7.5)

    assert found.kind is ModelErrorKind.TIMED_OUT
    assert "within 7.5 seconds" in found.message


@pytest.mark.parametrize(
    "error",
    [
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        httpx.ReadError("[Errno 54] Connection reset by peer"),
        httpx.WriteError("[Errno 32] Broken pipe"),
        httpx.LocalProtocolError("Illegal header value"),
        httpx.ProxyError("proxy refused"),
        httpx.CloseError("close failed"),
        httpx.TooManyRedirects("Exceeded maximum allowed redirects."),
        httpx.DecodingError("broken before any body"),
    ],
)
def test_any_other_failure_of_the_exchange_is_a_server_error_with_its_raw_cause(
    error: Exception,
) -> None:
    """连接被对方重置、写到一半断开、被拒绝的网络中转、重定向太多等 8 种别的失败，
    都报 `SERVER_ERROR`。信息里带原错误的类型名，和「没有别的类别合适」这句话。"""
    found = fails_as(FakeServer([error]))

    assert found.kind is ModelErrorKind.SERVER_ERROR
    assert type(error).__name__ in found.message
    assert "no other kind fits" in found.message


def test_a_failure_that_is_not_from_httpx_is_not_hidden() -> None:
    """程序自己的错（这里是 `KeyError`）不是模型的毛病，要原样抛出来，
    不能被包成 `ModelError`。"""
    with pytest.raises(KeyError):
        send(FakeServer([KeyError("a bug")]))


# --- 回答正文 -----------------------------------------------------------------


def test_the_status_and_whole_body_come_back() -> None:
    """服务器回状态码 201、正文 `abc`，读到的状态码和整段正文都原样带回来。"""
    answer = send(FakeServer([httpx.Response(201, content=b"abc")]))

    assert answer == Answer(201, b"abc")


def test_a_body_in_pieces_is_put_together() -> None:
    """正文分成 `ab`、空块、`cd` 三块来时，拼成 `abcd`。"""
    answer = send(FakeServer([httpx.Response(200, stream=Pieces([b"ab", b"", b"cd"]))]))

    assert answer.body == b"abcd"


def test_a_body_that_never_ends_is_stopped_at_the_cap() -> None:
    """服务器一块块不停地发，每块 65536 字节。读到超过上限（4 MiB）就停，
    正文清空，另写明原因，原因里带上限的字节数。一共只收了 65 块。"""
    endless = Endless(b"x" * 65536)

    answer = send(FakeServer([httpx.Response(200, stream=endless)]))

    assert answer.body == b""
    assert answer.body_problem is not None
    assert str(MAX_ANSWER_BYTES) in answer.body_problem
    assert endless.sent == MAX_ANSWER_BYTES // 65536 + 1


def test_a_body_exactly_at_the_cap_is_taken() -> None:
    """正文刚好等于上限（4 MiB）时照常收下，不算太长。"""
    body = b"y" * MAX_ANSWER_BYTES

    assert send(FakeServer([httpx.Response(200, content=body)])).body == body


def test_a_compressed_body_is_kept_as_it_came_and_never_expanded() -> None:
    """服务器硬发 gzip 压缩的正文时，只留压缩后的原始字节，不解压。
    解开有 16 MiB 的数据，压缩后远小于上限，也没有「正文有问题」的记录。"""
    bomb = gzip.compress(b"0" * (MAX_ANSWER_BYTES * 4))
    compressed = httpx.Response(200, stream=Pieces([bomb]), headers={"Content-Encoding": "gzip"})

    answer = send(FakeServer([compressed]))

    assert answer.body == bomb
    assert len(answer.body) < MAX_ANSWER_BYTES
    assert answer.body_problem is None


def test_the_request_asks_for_no_compression() -> None:
    """发出的请求里，`accept-encoding` 头写的是 `identity`，也就是不要压缩。"""
    server = FakeServer([httpx.Response(200, content=b"{}")])

    send(server)

    assert server.requests[0].headers["accept-encoding"] == "identity"


def test_a_body_still_arriving_after_the_deadline_is_abandoned() -> None:
    """时钟每读一次走 1 秒、期限 3 秒时，回答有 100 小块，到期限一过就放弃，
    报 `TIMED_OUT`。"""
    clock = FakeClock(step=1.0)

    found = fails_as(FakeServer([httpx.Response(200, stream=Pieces([b"."] * 100))]), clock, 3)

    assert found.kind is ModelErrorKind.TIMED_OUT


def test_a_whole_answer_that_comes_in_after_the_deadline_is_abandoned() -> None:
    """时钟每读一次走 10 秒、期限 5 秒时，回答只有一小块，
    读完发现已过期限，报 `TIMED_OUT`。"""
    clock = FakeClock(step=10.0)

    found = fails_as(FakeServer([httpx.Response(200, content=b"{}")]), clock, 5)

    assert found.kind is ModelErrorKind.TIMED_OUT


def test_a_body_that_breaks_off_is_a_server_error() -> None:
    """正文来了一半（`{"mess`）后对方断开，报 `SERVER_ERROR`，
    信息里带 `RemoteProtocolError`。"""
    stream = Pieces([b'{"mess'], then=httpx.RemoteProtocolError("peer closed connection"))

    found = fails_as(FakeServer([httpx.Response(200, stream=stream)]))

    assert found.kind is ModelErrorKind.SERVER_ERROR
    assert "RemoteProtocolError" in found.message


# --- 发出去的请求 -----------------------------------------------------------


def test_the_request_asks_for_json_and_carries_no_key_without_one() -> None:
    """没有密钥时，请求的 `accept` 和 `content-type` 头都是 `application/json`，
    不带 `authorization` 头。"""
    server = FakeServer([httpx.Response(200, content=b"{}")])

    send(server)

    headers = server.requests[0].headers
    assert headers["accept"] == "application/json"
    assert headers["content-type"] == "application/json"
    assert "authorization" not in headers


def test_a_key_travels_only_in_the_authorization_header() -> None:
    """带一把假密钥发 GET 请求时，密钥只出现在 `authorization` 头里，
    写成「Bearer 密钥」，网址里没有。"""
    server = FakeServer([httpx.Response(200, content=b"{}")])
    keyed = Endpoint(base_url=BASE, api_key=Secret("invented-789"), transport=server.transport)

    exchange(keyed, "GET", "/api/version", content=None, timeout_seconds=5)

    request = server.requests[0]
    assert request.headers["authorization"] == "Bearer invented-789"
    assert "invented-789" not in str(request.url)


def test_redirects_are_not_followed() -> None:
    """服务器回 307 并指向别的网址时，不跟过去，状态码 307 照实交回，
    只发出过 1 个请求。"""
    server = FakeServer([httpx.Response(307, headers={"Location": "http://elsewhere.example/"})])

    assert send(server).status == 307
    assert len(server.requests) == 1


def test_proxy_settings_in_the_environment_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """环境里设了 `HTTP_PROXY` 和 `ALL_PROXY` 时，请求不绕道网络中转，
    仍然发给 127.0.0.1，拿到 200。"""
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.invalid:3128")
    server = FakeServer([httpx.Response(200, content=b"{}")])

    assert send(server).status == 200
    assert server.requests[0].url.host == "127.0.0.1"


# --- 状态码 ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (429, ModelErrorKind.RATE_LIMITED),
        (500, ModelErrorKind.SERVER_ERROR),
        (502, ModelErrorKind.SERVER_ERROR),
        (503, ModelErrorKind.SERVER_ERROR),
        (599, ModelErrorKind.SERVER_ERROR),
    ],
)
def test_statuses_that_are_recognised(status: int, kind: ModelErrorKind) -> None:
    """429 报 `RATE_LIMITED`，500、502、503、599 报 `SERVER_ERROR`。
    错误带上原状态码，信息里没有「does not expect」。"""
    error = failure_for_status(Answer(status, b'{"error": "x"}'), endpoint(FakeServer([])))

    assert error.kind is kind
    assert error.status == status
    assert "does not expect" not in error.message


@pytest.mark.parametrize(
    "status", [100, 201, 204, 301, 400, 401, 403, 404, 405, 418, 422, 499, 600]
)
def test_any_other_status_is_a_server_error_with_the_raw_status(status: int) -> None:
    """例如 100、201、301、404、600 这 13 个状态码，都报 `SERVER_ERROR`。
    错误带上原状态码和正文，信息里写着「does not expect」。"""
    error = failure_for_status(Answer(status, b"odd"), endpoint(FakeServer([])))

    assert error.kind is ModelErrorKind.SERVER_ERROR
    assert error.status == status
    assert error.snippet == "odd"
    assert "does not expect" in error.message


def test_a_malformed_answer_carries_its_status_and_start() -> None:
    """回答状态码 200、正文是 `<html>`，原因写「is not JSON」时，
    报 `MALFORMED_REPLY`，带状态码和正文开头。"""
    error = malformed("is not JSON", Answer(200, b"<html>"), endpoint(FakeServer([])))

    assert error.kind is ModelErrorKind.MALFORMED_REPLY
    assert error.message == "the model server's answer is not JSON"
    assert error.status == 200
    assert error.snippet == "<html>"
