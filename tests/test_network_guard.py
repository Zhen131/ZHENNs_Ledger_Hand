"""这个文件测 `conftest.py` 里的联网防线：没有 `live_model` 或 `live_cloud` 标记的测试连不出去。
这里的测试自己不带标记，所以跑的时候防线是开着的。每条用不同的办法去连，都必须在真连之前被拦下。
用的地址是本机一个没人监听的端口，防线就算坏了，也不会有东西发到别处。
需要把「防线拦下」和「对方拒绝连接」分清的测试，改为在本机自己开一个监听口。
Windows 上拼套接字对要连一次 127.0.0.1。
防线只在那个调用运行期间、只对调用它的线程放行，这里有测试盯着。
"""

from __future__ import annotations

import socket
import sys
import threading
import urllib.request
from collections.abc import Iterator

import httpx
import pytest

from ledger_hand.llm.local import connect_local_model
from ledger_hand.llm.ollama import OllamaModel
from ledger_hand.llm.ollama_identity import ask_identity
from ledger_hand.ports import Message, Role
from ledger_hand.settings import ModelSettings
from tests import conftest as guard
from tests.conftest import LIVE_MARK, NetworkInTestError

NOWHERE = "http://127.0.0.1:9"
HELLO = [Message(Role.USER, "hello")]


def test_httpx_cannot_connect() -> None:
    """用 httpx 去连本机那个没人监听的端口，抛 `NetworkInTestError`，错误文字里带 `live_model`。"""
    with pytest.raises(NetworkInTestError, match=LIVE_MARK):
        httpx.get(NOWHERE)


def test_the_plug_with_its_real_transport_cannot_connect() -> None:
    """模型插头用真传输去连，抛 `NetworkInTestError`，不会被当成「服务没开」之类的模型失败。"""
    model = OllamaModel(ModelSettings(base_url=NOWHERE, retries=0))

    with pytest.raises(NetworkInTestError):
        model.chat(HELLO)


def test_the_assembled_local_model_cannot_connect() -> None:
    """接好的本地模型（`connect_local_model`）去连时，抛 `NetworkInTestError`。"""
    model = connect_local_model(ModelSettings(base_url=NOWHERE), sleep=lambda _: None)

    with pytest.raises(NetworkInTestError):
        model.chat(HELLO)


def test_asking_the_server_who_it_is_cannot_connect() -> None:
    """向模型服务问「你是谁」（`ask_identity`）时，抛 `NetworkInTestError`。"""
    with pytest.raises(NetworkInTestError):
        ask_identity(ModelSettings(base_url=NOWHERE))


def test_a_plain_socket_cannot_connect() -> None:
    """直接用套接字连没人监听的端口，都抛 `NetworkInTestError`。

    连法有两种：`create_connection` 和 `connect_ex`。
    """
    with pytest.raises(NetworkInTestError):
        socket.create_connection(("127.0.0.1", 9), timeout=0.5)
    with socket.socket() as raw, pytest.raises(NetworkInTestError):
        raw.connect_ex(("127.0.0.1", 9))


@pytest.fixture
def listening_port() -> Iterator[int]:
    """这个夹具在本机开一个真的在监听的端口，交回端口号。

    连它被拒绝就只可能是防线拦的：没有防线，连接会成功。
    """
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        yield listener.getsockname()[1]


def test_a_port_that_really_listens_on_this_machine_cannot_be_reached(listening_port: int) -> None:
    """连本机一个真在监听的端口，三种连法都抛 `NetworkInTestError`。

    三种是 `create_connection`、`connect`、`connect_ex`。
    """
    with pytest.raises(NetworkInTestError):
        socket.create_connection(("127.0.0.1", listening_port), timeout=0.5)
    with socket.socket() as raw, pytest.raises(NetworkInTestError):
        raw.connect(("127.0.0.1", listening_port))
    with socket.socket() as raw, pytest.raises(NetworkInTestError):
        raw.connect_ex(("127.0.0.1", listening_port))


def test_a_socket_pair_can_be_made_under_the_guard() -> None:
    """防线开着时，`socket.socketpair()` 仍能造出一对套接字，一端发 `ping`，另一端收到 `ping`。"""
    first, second = socket.socketpair()
    with first, second:
        first.sendall(b"ping")
        assert second.recv(4) == b"ping"


def test_after_a_socket_pair_the_guard_still_refuses(listening_port: int) -> None:
    """造过并关掉一对套接字之后，连本机在监听的端口，仍被拦下。

    `connect` 和 `connect_ex` 都抛 `NetworkInTestError`。
    """
    first, second = socket.socketpair()
    first.close()
    second.close()

    with socket.socket() as raw, pytest.raises(NetworkInTestError):
        raw.connect(("127.0.0.1", listening_port))
    with socket.socket() as raw, pytest.raises(NetworkInTestError):
        raw.connect_ex(("127.0.0.1", listening_port))


def test_another_thread_gets_no_pass_while_a_socket_pair_is_being_made(
    listening_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows 上：一条线程在造套接字对时，另一条线程去连本机在监听的端口，仍被拒绝。
    别的系统没有这个放行，所以直接在本线程连一次，同样被拒绝。
    两种情况都只记到一次结果，而且是 `NetworkInTestError`。
    """
    outcome: list[BaseException | None] = []

    def connect_from_elsewhere() -> None:
        with socket.socket() as raw:
            try:
                raw.connect(("127.0.0.1", listening_port))
            except BaseException as error:  # 防线的错误是 BaseException
                outcome.append(error)
            else:
                outcome.append(None)

    def pair_that_lets_another_thread_connect(
        *_arguments: object, **_keywords: object
    ) -> tuple[socket.socket, socket.socket]:
        other = threading.Thread(target=connect_from_elsewhere)
        other.start()
        other.join()
        return socket.socket(), socket.socket()

    if sys.platform == "win32":
        # 只有 Windows 有这个放行。
        # 那里把真的造套接字对换成一个函数，它在放行开着时去跑另一条线程。
        monkeypatch.setattr(guard, "_real_socketpair", pair_that_lets_another_thread_connect)
        first, second = socket.socketpair()
        first.close()
        second.close()
    else:
        connect_from_elsewhere()

    assert len(outcome) == 1
    assert isinstance(outcome[0], NetworkInTestError)


def test_the_standard_library_cannot_connect() -> None:
    """用标准库的 `urllib.request.urlopen` 去连，抛 `NetworkInTestError`。"""
    with pytest.raises(NetworkInTestError):
        urllib.request.urlopen(NOWHERE, timeout=0.5)


def test_the_fake_transport_still_works_under_the_guard() -> None:
    """防线开着时，httpx 的假传输（`MockTransport`）照常工作：回 200，内容是 `fine`。"""
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"fine"))

    with httpx.Client(transport=transport) as client:
        assert client.get(NOWHERE).content == b"fine"


def test_the_guard_error_is_not_an_ordinary_exception() -> None:
    """`NetworkInTestError` 不是 `Exception` 的子类，普通的错误处理接不住它。"""
    assert not issubclass(NetworkInTestError, Exception)
