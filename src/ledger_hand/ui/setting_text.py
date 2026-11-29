"""这个文件管设置的值在页面上怎么写：写成能原样打进环境变量的样子。

数字只用普通数字和最多一个小数点，不用指数。
这样页面上显示的能原样打回去，因为设置拒绝 ``1e-09`` 这种写法。
浮点数里的整数，比如 ``120.0``，写成 ``120``。
插头写它的名字：``local``、``cloud`` 或 ``deepseek``。
密钥永远不写出来，只说有没有。

``plug_in_use`` 用一行话说：哪个插头在跟模型说话、连到哪、有没有密钥。
用本机插头时，这一行和从前一样。
用云端插头时，还会写模型名和读密钥的环境变量名。
没有特别的决定。
"""

from __future__ import annotations

from decimal import Decimal

from ledger_hand.settings import (
    ABOUT,
    KEY_VARIABLES,
    SERVICES,
    ModelSettings,
    Plug,
    Secret,
    Variable,
    key_in_use,
    key_variable,
)

# 每个插头一句；少了哪个插头的句子，每个页面都会出错。
_PLUGS = {
    Plug.LOCAL: "local, Ollama's own chat endpoint at {address}",
    Plug.CLOUD: ("cloud, the OpenAI-style chat endpoint at {address}; what is typed is sent there"),
    Plug.DEEPSEEK: "deepseek, {service}'s chat endpoint at {address}; what is typed is sent there",
}


def written(value: object) -> str:
    """这个函数把 ``value`` 写成环境变量里会存的样子。

    举例：浮点数 120.0 → 答 "120"；插头 ``Plug.LOCAL`` → 答 "local"。

    什么时候出错：拿到布尔值或设置不会有的类型，抛 ``TypeError``。
    """
    if isinstance(value, bool):
        raise TypeError("a setting is never true or false")
    if isinstance(value, Plug):
        return value.value
    if isinstance(value, float):
        return format(Decimal(repr(value)).normalize(), "f")
    if isinstance(value, int | str):
        return str(value)
    raise TypeError(f"not a setting this page writes: {type(value).__name__}")


def key_state(key: Secret | None) -> str:
    """这个函数只说有没有密钥，永远不说密钥本身。"""
    return "not set" if key is None else "set"


def shown(settings: ModelSettings, variable: Variable) -> str:
    """这个函数给出 ``variable`` 这项设置在页面上显示的值；密钥只显示设了没有。"""
    if variable in KEY_VARIABLES:
        return key_state(getattr(settings, ABOUT[variable].field))
    return written(getattr(settings, ABOUT[variable].field))


def plug_in_use(settings: ModelSettings) -> str:
    """这个函数用一行话说哪个插头在用、连到哪、有没有密钥，不写密钥本身。"""
    service = SERVICES.get(settings.plug)
    plug = _PLUGS[settings.plug].format(
        address=settings.base_url, service="" if service is None else service.name
    )
    if settings.plug is Plug.LOCAL:
        return f"Model plug now: {plug}. Key: {key_state(settings.api_key)}."
    key = f"{key_variable(settings).value} {key_state(key_in_use(settings))}"
    return f"Model plug now: {plug}. Model: {settings.model}. Key: {key}."
