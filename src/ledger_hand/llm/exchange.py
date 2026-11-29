"""这个文件管一件事：和模型服务器做一次 HTTP 来回，并把失败分类。

exchange 发一个请求，在期限和大小上限之内读完回答，返回 Answer（状态码加正文）。
连接本身失败时抛 ModelError，不返回。
超时的秒数由调用方用 timeout_seconds 传进来，期限在这个文件里算。

回答正文超过 MAX_ANSWER_BYTES 不在这里抛错，只在 Answer 里写明。
正文从不解压：请求写明不要压缩，对方硬压了也只留原始字节。
这样一个很小的压缩正文，不会在内存里膨胀成巨大的东西。
httpx 用 trust_env=False：不从环境里取网络中转、证书、密码的设置。
所以打本机模型的请求，不会绕道别的服务器离开这台机器。
这个文件不读回答的内容，那是 reply_json.py 的事。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from ledger_hand.llm.error_text import detail, snippet
from ledger_hand.llm.retry_after import RETRY_AFTER_HEADER, seconds_to_wait
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import Secret

# 回答最多收 4 MiB，约 4.2 MB，远大于真实回答：32768 个 token 的回复约 0.2 MB。
# 设上限是防一个不停地发的服务器把内存撑满。
MAX_ANSWER_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True, kw_only=True)
class Endpoint:
    """这个类说明请求发到哪里、用哪把密钥；测试时还可以换传输层和钟。

    clock 量花了多少时间；wall_clock 是现在的日期时间（秒数），用来读 Retry-After 里的日期。
    """

    base_url: str
    api_key: Secret | None
    transport: httpx.BaseTransport | None = None
    clock: Callable[[], float] = field(default=time.monotonic)
    wall_clock: Callable[[], float] = field(default=time.time)


@dataclass(frozen=True)
class Answer:
    """这个类是服务器回来的东西：状态码，加上正文，或者正文读不了的原因。

    retry_after 是 Retry-After 头的原文，有就带着。
    """

    status: int
    body: bytes
    body_problem: str | None = None
    retry_after: str | None = None


def exchange(
    endpoint: Endpoint,
    method: str,
    path: str,
    *,
    content: bytes | None,
    timeout_seconds: float,
) -> Answer:
    """这个函数向 endpoint.base_url 加 path 发一个请求，读完整个回答。

    举例：timeout_seconds 是 30，发出后 31 秒回答还没到齐，抛 TIMED_OUT。

    允许的时间从发出去算起。连接、发送、每一次等下一块回答，各自受这个时间限制。
    期限一过，就算回答还在一块一块地来，也在下一块放弃。

    什么时候出错，分三种：
    连不上（被拒绝、域名解析不了），或地址 httpx 用不了：UNREACHABLE。
    等的时间超过允许值，或整个回答在期限前没到齐：TIMED_OUT。
    httpx 报的别的失败，比如回答到一半断了、重定向太多：SERVER_ERROR，信息里带原始错误。
    """
    deadline = endpoint.clock() + timeout_seconds
    try:
        with _client(endpoint, timeout_seconds) as client:
            request = client.build_request(
                method, endpoint.base_url + path, content=content, headers=_headers(endpoint)
            )
            response = client.send(request, stream=True)
            try:
                return _read(response, endpoint, deadline, timeout_seconds)
            finally:
                response.close()
    except httpx.TimeoutException:
        raise _timed_out(endpoint, timeout_seconds) from None
    except httpx.ConnectError as error:
        message = f"cannot reach the model server at {endpoint.base_url}: {_said(error, endpoint)}"
        raise ModelError(ModelErrorKind.UNREACHABLE, message) from None
    except (httpx.UnsupportedProtocol, httpx.InvalidURL) as error:
        message = f"cannot use the address {endpoint.base_url}: {_said(error, endpoint)}"
        raise ModelError(ModelErrorKind.UNREACHABLE, message) from None
    except httpx.HTTPError as error:
        message = (
            f"the exchange with the model server at {endpoint.base_url} failed in a way "
            f"no other kind fits: {type(error).__name__}: {_said(error, endpoint)}"
        )
        raise ModelError(ModelErrorKind.SERVER_ERROR, message) from None


def failure_for_status(answer: Answer, endpoint: Endpoint) -> ModelError:
    """这个函数给状态码不是调用方想要的成功的回答，造出对应的错误。

    举例：状态码 429，Retry-After 是 "2"，答 RATE_LIMITED，要等 2.0 秒。
    举例：状态码 503，答 SERVER_ERROR。
    举例：状态码 404，答 SERVER_ERROR，信息写明是没想到的状态码。

    429 的 Retry-After 由 retry_after.py 读，日期按 endpoint 的 wall_clock 算。
    错误里带状态码和正文开头，正文开头已洗干净。
    """
    shown = snippet(answer.body, endpoint.api_key)
    if answer.status == 429:
        wait = seconds_to_wait(answer.retry_after, endpoint.wall_clock())
        message = "the model server refused the call because it was called too often"
        return ModelError(
            ModelErrorKind.RATE_LIMITED,
            message,
            status=429,
            snippet=shown,
            retry_after_seconds=wait,
        )
    if 500 <= answer.status <= 599:
        message = "the model server reported an internal error"
        return ModelError(ModelErrorKind.SERVER_ERROR, message, status=answer.status, snippet=shown)
    message = "the model server answered with a status this program does not expect"
    return ModelError(ModelErrorKind.SERVER_ERROR, message, status=answer.status, snippet=shown)


def malformed(why: str, answer: Answer, endpoint: Endpoint) -> ModelError:
    """这个函数给「回来了，但格式不对」的回答造出 MALFORMED_REPLY 错误。"""
    return ModelError(
        ModelErrorKind.MALFORMED_REPLY,
        f"the model server's answer {why}",
        status=answer.status,
        snippet=snippet(answer.body, endpoint.api_key),
    )


def _client(endpoint: Endpoint, timeout_seconds: float) -> httpx.Client:
    return httpx.Client(
        transport=endpoint.transport,
        timeout=httpx.Timeout(timeout_seconds),
        trust_env=False,
        follow_redirects=False,
    )


def _headers(endpoint: Endpoint) -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "identity",
        "Content-Type": "application/json",
    }
    if endpoint.api_key is not None:
        headers["Authorization"] = f"Bearer {endpoint.api_key.reveal()}"
    return headers


def _read(
    response: httpx.Response, endpoint: Endpoint, deadline: float, timeout_seconds: float
) -> Answer:
    status = response.status_code
    retry_after = response.headers.get(RETRY_AFTER_HEADER)
    pieces: list[bytes] = []
    size = 0
    for piece in response.iter_raw():
        size += len(piece)
        if size > MAX_ANSWER_BYTES:
            too_long = f"is longer than {MAX_ANSWER_BYTES} bytes"
            return Answer(status, b"", too_long, retry_after=retry_after)
        pieces.append(piece)
        if endpoint.clock() > deadline:
            raise _timed_out(endpoint, timeout_seconds)
    if endpoint.clock() > deadline:
        raise _timed_out(endpoint, timeout_seconds)
    return Answer(status, b"".join(pieces), retry_after=retry_after)


def _timed_out(endpoint: Endpoint, timeout_seconds: float) -> ModelError:
    message = (
        f"no complete answer from the model server at {endpoint.base_url} "
        f"within {timeout_seconds:g} seconds"
    )
    return ModelError(ModelErrorKind.TIMED_OUT, message)


def _said(error: Exception, endpoint: Endpoint) -> str:
    """这个函数把一个异常说的话洗干净，它什么都没说就用异常的类型名。"""
    return detail(str(error) or type(error).__name__, endpoint.api_key)
