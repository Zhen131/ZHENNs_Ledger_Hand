"""这个文件是所有测试共用的设置：没有 `live_model` 或 `live_cloud` 标记的测试一律不许联网。
联网动作被换成一个函数，测试一联网就当场失败并说明原因，不会真的去连。
换掉的是 httpx 的真传输层和它下面的每次套接字连接；测试自己用的假传输不受影响。
`live_model` 连真模型只在 live 档跑，`live_cloud` 连 DeepSeek 只在 cloud 档跑。
放行按每条测试自己的标记。
本机可能设着真的 `DEEPSEEK_API_KEY`。没有 `live_cloud` 标记的测试先把它拿掉，免得失败时印出真密钥。
这里定义的名字：`LIVE_MARK`、`CLOUD_MARK`、`NetworkInTestError`。
"""

from __future__ import annotations

import os
import socket
import sys
import threading
from pathlib import Path
from typing import Any, NoReturn

import httpx
import pytest
import tzlocal

from ledger_hand.settings import DATA_DIRECTORY_VARIABLE, ENV_PREFIX

LIVE_MARK = "live_model"
CLOUD_MARK = "live_cloud"
# 唯一一个存密钥、但名字不带设置前缀的环境变量。
_DEEPSEEK_KEY = "DEEPSEEK_API_KEY"


class NetworkInTestError(BaseException):
    """这个错误表示：没有 live 标记的测试想联网。

    它继承 `BaseException` 而不是 `Exception`。
    这样被测代码里的错误处理接不住它（模型插头会把 httpx 的错误分类）。
    它也就不会被当成普通失败吞掉。
    """


def _refuse(*_arguments: object, **_keywords: object) -> NoReturn:
    """这个函数顶替所有联网动作：一被调用就抛 `NetworkInTestError`，不真的去连。"""
    raise NetworkInTestError(
        f"this test tried to reach the network; only tests marked {LIVE_MARK!r} or "
        f"{CLOUD_MARK!r} may, and the others use a fake transport"
    )


@pytest.fixture(autouse=True)
def _no_deepseek_key_without_the_cloud_mark(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """这个夹具在没有 `live_cloud` 标记的测试里，把 `DEEPSEEK_API_KEY` 从环境里拿掉。"""
    if request.node.get_closest_marker(CLOUD_MARK) is None:
        monkeypatch.delenv(_DEEPSEEK_KEY, raising=False)


@pytest.fixture(autouse=True)
def _no_network_without_the_live_mark(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """这个夹具在没有 live 标记的测试里，把 httpx 传输层和套接字连接都换成 `_refuse`。

    带 `live_model` 或 `live_cloud` 标记的测试直接放行。
    """
    if request.node.get_closest_marker(LIVE_MARK) is not None:
        return
    if request.node.get_closest_marker(CLOUD_MARK) is not None:
        return
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _refuse)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _refuse)
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", _refuse)
    if sys.platform == "win32":
        _let_socketpair_connect_on_windows(monkeypatch)


# Windows 没有现成的一对互相连好的套接字。
# 标准库用 127.0.0.1 上的一个监听加一次 `connect`，拼出 `socket.socketpair()`。
# 每个新的事件循环都要拼这样一对。
# 所以只在 Windows 上放行这一次 `connect`：只在 `socket.socketpair()` 运行期间，
# 而且只在调用它的那条线程上。其余任何连接，不管连 127.0.0.1 还是别处，照旧拒绝。
# macOS 和 Linux 拼这一对不用连接，所以那里的防线就是上面那四行。
_inside_socketpair = threading.local()
_real_connect = socket.socket.connect
_real_socketpair = socket.socketpair


def _socketpair_marked(*arguments: Any, **keywords: Any) -> tuple[socket.socket, socket.socket]:
    """这个函数包住 `socket.socketpair()`，运行期间在本线程上打一个「正在拼套接字对」的记号。"""
    _inside_socketpair.active = True
    try:
        return _real_socketpair(*arguments, **keywords)
    finally:
        _inside_socketpair.active = False


def _connect_only_inside_socketpair(self: socket.socket, *arguments: Any) -> None:
    """这个函数只在有那个记号时才真的连接，没有记号就当联网拒绝。"""
    if getattr(_inside_socketpair, "active", False):
        _real_connect(self, *arguments)
        return
    _refuse()


def _let_socketpair_connect_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个函数在 Windows 上装上上面两个函数，让拼套接字对的那一次连接能过。"""
    monkeypatch.setattr(socket, "socketpair", _socketpair_marked)
    monkeypatch.setattr(socket.socket, "connect", _connect_only_inside_socketpair)


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """这个夹具造出一台假机器：时区是 Europe/Budapest，没有任何模型设置，数据放在临时文件夹里。

    名字以设置前缀（`ENV_PREFIX`）开头的环境变量都被拿掉。
    数据文件夹由 `DATA_DIRECTORY_VARIABLE` 指向，工作目录换成临时文件夹。
    交回的是数据文件夹的路径，这个文件夹还没建出来。
    """
    for name in list(os.environ):
        if name.startswith(ENV_PREFIX):
            monkeypatch.delenv(name)
    data = tmp_path / "data"
    monkeypatch.setenv(DATA_DIRECTORY_VARIABLE, str(data))
    monkeypatch.setattr(tzlocal, "get_localzone_name", lambda: "Europe/Budapest")
    monkeypatch.chdir(tmp_path)
    return data
