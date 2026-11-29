"""这个文件管设置的值在页面上怎么写：写成能原样打进环境变量的样子。

数字只用普通数字和最多一个小数点，不用指数。
这样页面上显示的能原样打回去，因为设置拒绝 ``1e-09`` 这种写法。
浮点数里的整数，比如 ``120.0``，写成 ``120``。
插头写它的名字：``local``、``cloud`` 或 ``deepseek``。
密钥永远不写出来，只说有没有；在设置页上贴的那把说 ``typed on this page``。

``plug_in_use`` 用一行话说：哪个插头在跟模型说话、连到哪、有没有密钥。
用本机插头时，这一行和从前一样。
用云端插头时，还会写模型名和读密钥的环境变量名。
``LABELS`` 是每项设置在页面上的人话名字，``said`` 把值写成人读的样子。
为什么页面不再用环境变量名当标签：产品负责人看不懂它（2026-11-29 定，W28 50A 第二节）。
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
    Thinking,
    TypedKey,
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


# 在设置页上贴的密钥，页面上这样说它的来路。
TYPED_ON_PAGE = "typed on this page"


def key_state(key: Secret | None) -> str:
    """这个函数只说有没有密钥、是不是在页面上贴的，永远不说密钥本身。

    举例：没有 → 答 "not set"；环境里设的 → 答 "set"；页面上贴的 → 答 "typed on this page"。
    """
    if key is None:
        return "not set"
    return TYPED_ON_PAGE if isinstance(key, TypedKey) else "set"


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
    in_use = key_in_use(settings)
    if isinstance(in_use, TypedKey):
        return f"Model plug now: {plug}. Model: {settings.model}. Key: {TYPED_ON_PAGE}."
    key = f"{key_variable(settings).value} {key_state(in_use)}"
    return f"Model plug now: {plug}. Model: {settings.model}. Key: {key}."


# 每项设置在页面上的名字，用人话，不用环境变量名（2026-11-29 定，W28 50A 第二节）。
LABELS = {
    Variable.PLUG: "Model service",
    Variable.URL: "Server address",
    Variable.NAME: "Model",
    Variable.KEY: "Key for another cloud service",
    Variable.TEMPERATURE: "Temperature",
    Variable.TOP_P: "Top-p",
    Variable.MAX_REPLY_TOKENS: "Longest reply",
    Variable.CONTEXT_TOKENS: "Reading window",
    Variable.TIMEOUT_SECONDS: "Time to wait for a reply",
    Variable.RETRIES: "Retries",
    Variable.RETRY_WAIT_SECONDS: "Wait before a retry",
    Variable.QUESTION_TEMPERATURE: "Temperature for follow-up questions",
    Variable.VISION_NAME: "Screenshot model",
    Variable.THINK: "Thinking",
    Variable.SCREENSHOT_MAX_MB: "Largest screenshot",
    Variable.DEEPSEEK_KEY: "DeepSeek key",
}
# 每个插头在页面上的名字。
SERVICE_NAMES = {
    Plug.LOCAL: "Ollama on this machine",
    Plug.DEEPSEEK: "DeepSeek",
    Plug.CLOUD: "another cloud service",
}
# 「要不要先想」三个选项在页面上的名字。
THINKING_NAMES = {
    Thinking.MODEL: "the model's own default",
    Thinking.ON: "think first",
    Thinking.OFF: "don't think",
}
# 带单位的设置，值后面跟的单位。
_UNITS = {
    Variable.MAX_REPLY_TOKENS: "tokens",
    Variable.CONTEXT_TOKENS: "tokens",
    Variable.TIMEOUT_SECONDS: "seconds",
    Variable.RETRY_WAIT_SECONDS: "seconds",
    Variable.SCREENSHOT_MAX_MB: "MB",
}


def said(settings: ModelSettings, variable: Variable) -> str:
    """这个函数把 ``variable`` 的值写成人读的样子，带单位；密钥只说设了没有。

    举例：插头 deepseek → 答 "DeepSeek"；超时 45.0 → 答 "45 seconds"。
    """
    value = getattr(settings, ABOUT[variable].field)
    if isinstance(value, Plug):
        return SERVICE_NAMES[value]
    if isinstance(value, Thinking):
        return THINKING_NAMES[value]
    text = shown(settings, variable)
    unit = _UNITS.get(variable)
    return text if unit is None else f"{text} {unit}"
