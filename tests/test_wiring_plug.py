"""这个文件测按设置选的插头来接线，和设置配不上云服务时的拒绝。
环境可以选云端插头，设置页也可以切到云端。地址和密钥配不上云服务时，不造插头：
环境里的设置配不上，是「设置被拒」；页面的改动让它配不上，是「改动被拒」。
配得上时，零件里是套了重试的云端插头，接线时不发任何东西。这里的值都是编的。
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import Message, Role
from ledger_hand.settings import Plug, Variable
from ledger_hand.wiring import AssemblyError, AssemblyProblem, assemble
from tests.conftest import NetworkInTestError

KEY = "sk-invented-wiring-plug-0123456789"
ADDRESS = "https://api.example.com/v1"


@pytest.mark.parametrize(
    ("environ", "variable"),
    [
        ({Variable.PLUG.value: "cloud"}, Variable.URL),
        (
            {Variable.PLUG.value: "cloud", Variable.URL.value: "http://192.0.2.7:8080/v1"},
            Variable.URL,
        ),
        ({Variable.PLUG.value: "cloud", Variable.URL.value: ADDRESS}, Variable.KEY),
    ],
    ids=["the local address", "http off this machine", "no key"],
)
def test_an_environment_whose_settings_do_not_fit_the_cloud_is_a_refused_setting(
    machine: Path, monkeypatch: pytest.MonkeyPatch, environ: dict[str, str], variable: Variable
) -> None:
    """环境里选了云端插头但配不上，接线抛 `AssemblyError`，原因是设置被拒，文字点名出问题的变量。
    三种：地址还是本机默认地址（点名地址变量）；不在本机的 http 地址（点名地址变量）；
    https 地址但没有密钥（点名密钥变量）。
    """
    for name, value in environ.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(AssemblyError) as raised:
        assemble()

    assert raised.value.problem is AssemblyProblem.SETTING_REFUSED
    assert variable.value in str(raised.value)


@pytest.mark.parametrize(
    ("changes", "variable"),
    [
        ({Variable.PLUG: "cloud"}, Variable.URL),
        ({Variable.PLUG: "cloud", Variable.URL: "http://192.0.2.7:8080/v1"}, Variable.URL),
        ({Variable.PLUG: "cloud", Variable.URL: ADDRESS}, Variable.KEY),
    ],
    ids=["the local address", "http off this machine", "no key"],
)
def test_a_switch_to_the_cloud_on_the_page_that_does_not_fit_is_a_refused_change(
    machine: Path, changes: dict[Variable, str], variable: Variable
) -> None:
    """设置页切到云端但配不上，接线抛 `AssemblyError`，原因是改动被拒。
    说明以出问题的变量名开头，三种情况和上一条的三种相同。
    """
    with pytest.raises(AssemblyError) as raised:
        assemble(changes)

    assert raised.value.problem is AssemblyProblem.CHANGE_REFUSED
    assert raised.value.detail.startswith(f"{variable.value}: ")


def test_a_switch_to_the_cloud_with_the_environments_key_fits(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里有密钥，页面切到云端并给了 https 地址时，配得上。
    零件里的插头是云端，模型套着重试，设置的 `repr` 里没有密钥。
    """
    monkeypatch.setenv(Variable.KEY.value, KEY)

    parts = assemble({Variable.PLUG: "cloud", Variable.URL: ADDRESS})

    assert parts.settings.plug is Plug.CLOUD
    assert isinstance(parts.model, RetryingModel)
    assert KEY not in repr(parts.settings)


def test_a_cloud_chosen_in_the_environment_is_built_and_cannot_reach_the_network_in_a_test(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境里选云端、给了 https 地址和密钥，接线成功，插头是云端。
    让模型聊一句，被测试里的联网防线拦下，抛 `NetworkInTestError`。
    """
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    monkeypatch.setenv(Variable.KEY.value, KEY)
    monkeypatch.setenv(Variable.RETRIES.value, "0")

    parts = assemble()

    assert parts.settings.plug is Plug.CLOUD
    # `conftest.py` 里的防线在任何连接之前，就把真传输拦下了。
    with pytest.raises(NetworkInTestError):
        parts.model.chat([Message(Role.USER, "hello")])


def test_the_real_transport_is_stopped_before_anything_is_sent(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """云端插头聊一句时，请求到了真传输层就被防线拦下，抛 `NetworkInTestError`。
    到过传输层的请求只有一个，地址是云端地址加 `/chat/completions`，没有真的发出去。
    """
    sent: list[httpx.Request] = []
    real = httpx.HTTPTransport.handle_request

    def record(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return real(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", record)
    monkeypatch.setenv(Variable.PLUG.value, "cloud")
    monkeypatch.setenv(Variable.URL.value, ADDRESS)
    monkeypatch.setenv(Variable.KEY.value, KEY)
    monkeypatch.setenv(Variable.RETRIES.value, "0")

    with pytest.raises(NetworkInTestError):
        assemble().model.chat([Message(Role.USER, "hello")])

    assert [str(request.url) for request in sent] == [f"{ADDRESS}/chat/completions"]
