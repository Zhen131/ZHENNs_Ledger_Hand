"""这个文件按设置挑出模型插头，并包上重试。

connect_model 按设置里的 Plug 造插头：本机 Ollama 插头，或云端插头。
两种都包一层重试，重试几次、第一次等多久都照设置。
程序别处只要一个能 chat 的东西，就是这里返回的。
造插头不发任何请求，第一次发话才碰到服务器。

造云端插头之前，check_plug 先检查设置合不合，不合就抛 SettingsError 并说是哪个变量。
这些检查放在挑插头的地方，不放在读设置的地方，这样每个变量还是各读各的。
只设密钥或只设地址，都不会切到云端，只有 plug 设置才会。

connect_vision_model 造念截图的本机插头，只走本机。
本机插头的另一个入口是 local.py 的 connect_local_model。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import urlsplit

import httpx

from ledger_hand.llm.cloud import CloudModel
from ledger_hand.llm.local import connect_local_model
from ledger_hand.llm.retry import RetryingModel
from ledger_hand.ports import ModelPort
from ledger_hand.settings import (
    DEFAULT_BASE_URL,
    SERVICES,
    ModelSettings,
    Plug,
    Service,
    SettingsError,
    Thinking,
    Variable,
    key_in_use,
)

# 这台机器自己的几个名字：云端插头只有对这几个地址，才可以不用 https、不用密钥。
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def check_plug(settings: ModelSettings) -> None:
    """这个函数拒绝和所选插头不配的设置，并说出该设哪个变量。

    举例：plug 是 cloud，地址还是本机 Ollama 的 http://localhost:11434，抛 SettingsError。
    举例：地址是 http://example.com/v1，不在本机又不是 https，抛 SettingsError。
    举例：地址是 https://api.example.com/v1，没有密钥，抛 SettingsError。

    云端插头的规矩有三条：
    地址必须设了，不能还是本机 Ollama 自己的地址。
    不在本机的地址（LOOPBACK_HOSTS 以外）必须是 https，因为密钥和每句话都会发过去。
    不在本机的地址还必须有密钥。在本机、提供同样接口的服务，可以不用 https 和密钥。

    什么时候出错：settings 不是 ModelSettings，抛 TypeError。设置和插头不配，抛 SettingsError。
    """
    if not isinstance(settings, ModelSettings):
        raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
    if settings.plug is Plug.LOCAL:
        return
    service = SERVICES.get(settings.plug)
    if service is not None:
        _check_service(settings, service)
        return
    address = Variable.URL.value
    if settings.base_url == DEFAULT_BASE_URL:
        raise SettingsError(
            f"{address}: the cloud plug needs the address of the service, such as "
            f"https://api.example.com/v1; {DEFAULT_BASE_URL} is the local Ollama's own"
        )
    parts = urlsplit(settings.base_url)
    if parts.hostname in LOOPBACK_HOSTS:
        return
    if parts.scheme != "https":
        raise SettingsError(
            f"{address}: an address off this machine must start with https:// for the cloud "
            "plug, because the key and every passage typed are sent there"
        )
    if settings.api_key is None:
        raise SettingsError(
            f"{Variable.KEY.value}: the cloud plug needs a key for an address off this "
            f"machine; set {Variable.KEY.value} in the environment"
        )


def _check_service(settings: ModelSettings, service: Service) -> None:
    """这个函数拒绝和固定服务不配的设置：地址不对、要求思考、或没有密钥。

    固定服务指 settings.SERVICES 里的服务，现在是 DeepSeek。
    地址必须是服务自己的，密钥（DEEPSEEK_API_KEY）必须有。
    不许要求思考，因为这个程序在那里关了思考。
    检查的是生效后的设置（effective_settings），已经填好了服务的地址和模型。
    所以地址留默认值就通过，别的地址都拒绝，报错点名地址变量，并指到云端插头。
    """
    plug = f"{Variable.PLUG.value} is {settings.plug.value}"
    if settings.base_url != service.address:
        raise SettingsError(
            f"{Variable.URL.value}: {plug}, and {service.name}'s address is fixed, "
            f"{service.address}. Leave {Variable.URL.value} unset, or set {Variable.PLUG.value} "
            f"to {Plug.CLOUD.value} to use another address"
        )
    if settings.think is Thinking.ON:
        raise SettingsError(
            f"{Variable.THINK.value}: {plug}, and this program turns thinking off with "
            f"{service.name}; set {Variable.THINK.value} to {Thinking.MODEL.value} or "
            f"{Thinking.OFF.value}"
        )
    if key_in_use(settings) is None:
        raise SettingsError(
            f"{service.key.value}: {plug}, which needs {service.name}'s key; set "
            f"{service.key.value} in the environment"
        )


def connect_model(
    settings: ModelSettings,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ModelPort:
    """这个函数按设置造出插头，并按设置的次数重试。

    transport 和 sleep 给测试用：不联网，也不真等。

    什么时候出错：设置和所选插头不配，抛 SettingsError。
    """
    check_plug(settings)
    if settings.plug is Plug.LOCAL:
        return connect_local_model(settings, transport=transport, sleep=sleep)
    return RetryingModel(
        CloudModel(settings, transport=transport),
        retries=settings.retries,
        first_wait_seconds=settings.retry_wait_seconds,
        sleep=sleep,
    )


def connect_vision_model(
    settings: ModelSettings,
    *,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ModelPort:
    """这个函数造出念截图用的本机插头，并按设置的次数重试。

    transport 和 sleep 给测试用。

    什么时候出错：设置选了云端插头，抛 SettingsError，并点名 plug 设置。
    settings 不是 ModelSettings，抛 TypeError。
    """
    if not isinstance(settings, ModelSettings):
        raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
    if settings.plug is not Plug.LOCAL:
        plug = Variable.PLUG.value
        raise SettingsError(
            f"{plug} is {settings.plug.value}, but a screenshot is read through the "
            f"{Plug.LOCAL.value} plug only: the cloud plug sends no pictures. Unset {plug}, "
            f"or set it to {Plug.LOCAL.value}, to read one."
        )
    vision = replace(settings, model=settings.vision_model)
    return connect_local_model(vision, transport=transport, sleep=sleep)
