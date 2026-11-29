"""这个文件管一件事：读环境变量里的设置，它是程序里唯一读环境变量的地方。

load_model_settings 读 LEDGER_HAND_MODEL_ 开头的变量，返回 ModelSettings。
没设、或只有空格，就用默认值。格式不对或超出范围，抛 SettingsError 并点名变量。
带这个前缀却不是已知名字的变量也拒绝，因为拼错的名字否则会被悄悄忽略。
密钥放在 Secret 里，打印它只显示占位符，错误信息里也从不重复它。
两把密钥分开放：通用的 LEDGER_HAND_MODEL_KEY，和 DeepSeek 自己的 DEEPSEEK_API_KEY。
DeepSeek 的密钥也可以在设置页上贴进来，装在 TypedKey 里，查法和环境里的一样。
所以给一个服务设的密钥，永远不会发给另一个服务。
SERVICES 是地址、密钥、问法都固定的服务，目前只有 DeepSeek。
每个默认值都是一个有名字的常量，测试对名字、不对数字。
每个变量设什么、默认值为什么，只记在 ABOUT 里，设置页和 README 的表照它显示。
这个文件不连模型、不存东西，每个变量各读各的。
设置合不合所选的插头，在造插头的地方查，不在这里查。
这样只设一个变量，就不会因为另一个变量而读不出设置。
"""

from __future__ import annotations

import enum
import math
import os
import re
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
from urllib.parse import urlsplit

ENV_PREFIX = "LEDGER_HAND_MODEL_"


class Variable(enum.Enum):
    """这个类列出这个文件读的所有环境变量。"""

    PLUG = ENV_PREFIX + "PLUG"
    URL = ENV_PREFIX + "URL"
    NAME = ENV_PREFIX + "NAME"
    KEY = ENV_PREFIX + "KEY"
    TEMPERATURE = ENV_PREFIX + "TEMPERATURE"
    TOP_P = ENV_PREFIX + "TOP_P"
    MAX_REPLY_TOKENS = ENV_PREFIX + "MAX_REPLY_TOKENS"
    CONTEXT_TOKENS = ENV_PREFIX + "CONTEXT_TOKENS"
    TIMEOUT_SECONDS = ENV_PREFIX + "TIMEOUT_SECONDS"
    RETRIES = ENV_PREFIX + "RETRIES"
    RETRY_WAIT_SECONDS = ENV_PREFIX + "RETRY_WAIT_SECONDS"
    QUESTION_TEMPERATURE = ENV_PREFIX + "QUESTION_TEMPERATURE"
    VISION_NAME = ENV_PREFIX + "VISION_NAME"
    THINK = ENV_PREFIX + "THINK"
    SCREENSHOT_MAX_MB = ENV_PREFIX + "SCREENSHOT_MAX_MB"
    # 唯一不带前缀的变量，用的是 DeepSeek 自己的文档里的名字。
    DEEPSEEK_KEY = "DEEPSEEK_API_KEY"


class Plug(enum.StrEnum):
    """这个类说明哪个插头和模型说话，值就是变量要设成的字。

    LOCAL：Ollama 自己的聊天接口，默认在这台机器上。
    CLOUD：大多数云服务都有的 OpenAI 式聊天接口，地址由你设。
    DEEPSEEK：DeepSeek 自己的服务，同一种接口，地址和密钥是固定的。
    """

    LOCAL = "local"
    """Ollama 自己的聊天接口，默认在这台机器上。"""
    CLOUD = "cloud"
    """大多数云服务都有的 OpenAI 式聊天接口，地址由你设。"""
    DEEPSEEK = "deepseek"
    """DeepSeek 自己的服务：同一种接口，地址和密钥是固定的。"""


class ReplyFormat(enum.StrEnum):
    """这个类说明怎么向云服务要「表格式」的回复，值是实验工具写进结果文件的字。

    JSON_SCHEMA：发整张表，服务会要求模型照着写。
    JSON_OBJECT：只要「某个 JSON 对象」，程序自己拿回复去对表。
    NOT_SENT：什么也不发，只靠提示词要表，程序自己对回复。
    """

    JSON_SCHEMA = "json_schema"
    """整张表，服务会要求模型照着写。"""
    JSON_OBJECT = "json_object"
    """只要「某个 JSON 对象」，程序自己拿回复去对表。"""
    NOT_SENT = "not_sent"
    """什么也不发，只靠提示词要表，程序自己对回复。"""


class Thinking(enum.StrEnum):
    """这个类说明本机插头要不要让模型先想，值就是变量要设成的字。

    ON：把 think 发成 true。OFF：把 think 发成 false。
    MODEL：什么也不发，模型按它自己的默认来。
    """

    ON = "on"
    """把 think 发成 true。"""
    OFF = "off"
    """把 think 发成 false。"""
    MODEL = "model"
    """什么也不发，模型按它自己的默认来。"""


# 各个默认值。每个为什么这样定，只写在下面的 ABOUT 里。
DEFAULT_PLUG = Plug.LOCAL
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_TEMPERATURE = 0.0
DEFAULT_TOP_P = 1.0
DEFAULT_MAX_REPLY_TOKENS = 1024
DEFAULT_CONTEXT_TOKENS = 16384
DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_RETRIES = 2
DEFAULT_RETRY_WAIT_SECONDS = 1.0
DEFAULT_QUESTION_TEMPERATURE = 0.7
DEFAULT_VISION_MODEL = "qwen3-vl:8b"
DEFAULT_THINK = Thinking.MODEL
DEFAULT_SCREENSHOT_MAX_MB = 20
# DeepSeek 的地址，和没指名别的模型时去问的模型。
# 出处是它自己的文档（api-docs.deepseek.com，2026-11-27 读的）。
# 那天它的模型清单里有 deepseek-flash 和 deepseek-v4-pro。
DEEPSEEK_ADDRESS = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-v4-pro"
# 设置最多可以要求重试 10 次，这样总等待时间有限。
MAX_RETRIES = 10
# 设置最多可以把截图上限设到 200 MB。
# 这是 Streamlit 自己现在的上传上限，这样出声拒绝的是程序自己的检查。
MAX_SCREENSHOT_MB = 200

_WHOLE_NUMBER = re.compile(r"[0-9]{1,9}")
_PLAIN_NUMBER = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})?")
# 能打印、不含空格的 ASCII：地址、模型名、密钥里只许有这些。
_VISIBLE_ASCII = re.compile(r"[!-~]{1,2048}")


class Secret:
    """这个类装一个绝不能显示出来的值，打印它只显示占位符。"""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        """这个方法交出真值，只给必须把它发出去的那一个地方用。"""
        return self._value

    def __repr__(self) -> str:
        return "Secret('<hidden>')"

    def __str__(self) -> str:
        return "<hidden>"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash((Secret, self._value))


class TypedKey(Secret):
    """这个类是在设置页上贴进来的密钥，和环境里读到的一样藏着，只是记得它从哪来。

    页面靠它分出密钥的来路：被 DeepSeek 拒绝时，叫人回设置页重贴，而不是去改环境。
    为什么能在页面上贴：产品负责人 2026-11-29 定（W28 50A 第三节）。
    """

    __slots__ = ()

    def __repr__(self) -> str:
        return "TypedKey('<hidden>')"


class SettingsError(ValueError):
    """这个类是「设置的格式不对或超出范围」的错误，信息里点名变量。"""


@dataclass(frozen=True, kw_only=True)
class ModelSettings:
    """这个类装所有模型设置：哪个插头、模型在哪、哪个模型、密钥，和调用的默认值。

    retries 是可能自己好的失败最多重试几次。
    retry_wait_seconds 是第一次重试前等几秒，之后每次等的是前一次的两倍。
    question_temperature 是写追问时用的 temperature，别的调用都用 temperature。
    vision_model 是念截图的模型，think 是本机插头要不要让模型先想。
    screenshot_max_mb 是最大的截图，单位 MB，1 MB 是 1,048,576 字节。
    举例：retries 是 2、retry_wait_seconds 是 1，两次重试等的是 1 秒、2 秒。

    什么时候出错：任何一项类型不对或超出范围，抛 SettingsError，并点名变量。
    """

    plug: Plug = DEFAULT_PLUG
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: Secret | None = None
    temperature: float = DEFAULT_TEMPERATURE
    top_p: float = DEFAULT_TOP_P
    max_reply_tokens: int = DEFAULT_MAX_REPLY_TOKENS
    context_tokens: int = DEFAULT_CONTEXT_TOKENS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    retries: int = DEFAULT_RETRIES
    retry_wait_seconds: float = DEFAULT_RETRY_WAIT_SECONDS
    question_temperature: float = DEFAULT_QUESTION_TEMPERATURE
    vision_model: str = DEFAULT_VISION_MODEL
    think: Thinking = DEFAULT_THINK
    screenshot_max_mb: int = DEFAULT_SCREENSHOT_MAX_MB
    deepseek_key: Secret | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.plug, Plug):
            raise SettingsError(
                f"{Variable.PLUG.value}: the plug must be a Plug, one of {_plugs()}"
            )
        _check_base_url(self.base_url)
        _check_visible(Variable.NAME, self.model)
        if self.api_key is not None and not isinstance(self.api_key, Secret):
            raise SettingsError(f"{Variable.KEY.value}: the key must be kept in a Secret")
        if self.api_key is not None:
            _check_key(self.api_key)
        if self.deepseek_key is not None and not isinstance(self.deepseek_key, Secret):
            raise SettingsError(f"{Variable.DEEPSEEK_KEY.value}: the key must be kept in a Secret")
        if self.deepseek_key is not None:
            _check_key(self.deepseek_key, Variable.DEEPSEEK_KEY)
        _check_range(Variable.TEMPERATURE, self.temperature, lambda value: value >= 0, "0 or more")
        _check_range(Variable.TOP_P, self.top_p, lambda value: 0 < value <= 1, "above 0, at most 1")
        _check_whole(Variable.MAX_REPLY_TOKENS, self.max_reply_tokens, lowest=1)
        _check_whole(Variable.CONTEXT_TOKENS, self.context_tokens, lowest=1)
        _check_range(
            Variable.TIMEOUT_SECONDS, self.timeout_seconds, lambda value: value > 0, "above 0"
        )
        _check_whole(Variable.RETRIES, self.retries, lowest=0, highest=MAX_RETRIES)
        _check_range(
            Variable.RETRY_WAIT_SECONDS,
            self.retry_wait_seconds,
            lambda value: value >= 0,
            "0 or more",
        )
        _check_range(
            Variable.QUESTION_TEMPERATURE,
            self.question_temperature,
            lambda value: value >= 0,
            "0 or more",
        )
        _check_visible(Variable.VISION_NAME, self.vision_model)
        if not isinstance(self.think, Thinking):
            raise SettingsError(
                f"{Variable.THINK.value}: the thinking setting must be a Thinking, "
                f"one of {_thinkings()}"
            )
        _check_whole(
            Variable.SCREENSHOT_MAX_MB, self.screenshot_max_mb, lowest=1, highest=MAX_SCREENSHOT_MB
        )


@dataclass(frozen=True)
class About:
    """这个类说明一个变量：它设哪个 ModelSettings 字段，设什么，默认值为什么这样定。"""

    field: str
    sets: str
    reason: str


ABOUT: Mapping[Variable, About] = MappingProxyType(
    {
        Variable.PLUG: About(
            "plug",
            "Which plug talks to the model: local, Ollama's own chat endpoint; cloud, the "
            "OpenAI-style chat endpoint most cloud services offer, at the address you set, "
            "which needs https and a key off this machine; or deepseek, DeepSeek's own "
            f"service at {DEEPSEEK_ADDRESS}, with {DEEPSEEK_MODEL} unless another model is "
            f"named and the key in {Variable.DEEPSEEK_KEY.value}. With cloud or deepseek, "
            "what is typed, and what the assistant looks up in the ledger, is sent there.",
            "Local, so that by default the model runs on this machine and nothing that is "
            "typed leaves it. Setting an address or a key never switches to a cloud service; "
            "only this does.",
        ),
        Variable.URL: About(
            "base_url",
            "Where the model server is: an http or https address, with no user name, "
            "password, query or fragment.",
            "Ollama's own address on this machine, so by default the model runs locally "
            "and nothing that is typed leaves the machine.",
        ),
        Variable.NAME: About(
            "model",
            "Which model to ask.",
            "The model the program was built and measured with.",
        ),
        Variable.KEY: About(
            "api_key",
            "A key, sent as a bearer token, for a server that needs one; not sent to "
            f"DeepSeek, which takes {Variable.DEEPSEEK_KEY.value}. Never shown, and set in the "
            "environment only.",
            "None: the local Ollama needs no key.",
        ),
        Variable.TEMPERATURE: About(
            "temperature",
            "How adventurous the model is when it judges a passage, extracts the trades "
            "and reads an answer. 0 or more.",
            "Extraction has to give the same answer to the same text, so the model "
            "always takes its likeliest word.",
        ),
        Variable.TOP_P: About(
            "top_p",
            "Keeps only the likeliest words whose chances add up to this. Above 0, at most 1.",
            "Keeps every word in play, so the temperature alone says how adventurous the "
            "model is; at temperature 0 it changes nothing.",
        ),
        Variable.MAX_REPLY_TOKENS: About(
            "max_reply_tokens",
            "The longest reply, in tokens, the pieces of words a model counts in. "
            "A whole number, 1 or more.",
            "Room for a JSON list of about ten trades. A reply that reaches it is marked "
            "as cut off rather than passed on as if it were whole.",
        ),
        Variable.CONTEXT_TOKENS: About(
            "context_tokens",
            "How much the model reads at once, in tokens. A whole number, 1 or more.",
            "Ollama's own default (2048 or 4096, depending on the version) is too short "
            "for a prompt with examples and a schema, and Ollama drops the start of a "
            "prompt that does not fit, without an error. Measured with qwen2.5:7b, which "
            "reads up to 32768: the first prompt with its examples is about 1,750 tokens, "
            "and the longest passage the ledger keeps, 16,384 characters of Chinese, about "
            "11,600 (English text takes fewer). With a full reply that is about 14,400, "
            "which leaves some 2,000 to spare; a longer window costs memory.",
        ),
        Variable.TIMEOUT_SECONDS: About(
            "timeout_seconds",
            "How long to wait for the whole reply, in seconds. Above 0. Not sent to the model.",
            "Leaves room for loading the model into memory on the first call (a cold start "
            "takes seconds to tens of seconds) and then writing a full-length reply.",
        ),
        Variable.RETRIES: About(
            "retries",
            "How many times a call that timed out, was rate limited or met a server error "
            "is tried again; a request the server turned down as wrong, with a status from "
            f"400 to 499 other than 429, is not. 0 to {MAX_RETRIES}.",
            "Three tries in all, for the failures that may pass on their own, without "
            "keeping the person waiting for long.",
        ),
        Variable.RETRY_WAIT_SECONDS: About(
            "retry_wait_seconds",
            "The wait before the first retry, in seconds; each later wait is twice the one "
            "before. A server that says how long to wait is waited for that long instead, up "
            "to a minute. 0 or more.",
            "A second gives a busy server a moment to recover, and with each wait twice "
            "the one before, two retries add three seconds at most when the server does not "
            "say how long to wait.",
        ),
        Variable.QUESTION_TEMPERATURE: About(
            "question_temperature",
            "The temperature for wording a follow-up question. 0 or more.",
            "Wording a follow-up question is the one call where some variety reads more "
            "naturally than the same sentence every time. What is asked, and every fact "
            "the question may use, are fixed by the program before the model writes, and "
            "a sentence that strays is replaced by the program's own, so a higher "
            "temperature changes only the wording. Judging a passage, extraction and "
            f"reading an answer keep {Variable.TEMPERATURE.value}, 0 by default.",
        ),
        Variable.VISION_NAME: About(
            "vision_model",
            "Which model reads a screenshot: the one shown the picture, which writes out the "
            "order on it as text. The text it reads is then extracted by the model "
            f"{Variable.NAME.value} names, as a typed passage is. Read through the local plug "
            "only.",
            "A model on this machine that can see pictures; qwen2.5:7b, the model the "
            "program extracts with, cannot.",
        ),
        Variable.THINK: About(
            "think",
            "Whether the local plug asks the model to think before it answers: on sends "
            "Ollama's think field as true, off sends it as false, model sends nothing and "
            "leaves it to the model's own default. The cloud plug never sends it. With deepseek, "
            "thinking is always turned off, and on is refused. A model that cannot think "
            "refuses on: Ollama answers with status 400, saying the model does not support "
            "thinking.",
            "Model: nothing is sent, so each model answers as its own default says. Measured "
            "with qwen3-vl:8b on the debug set "
            '(see "2026-10-19: the thinking switch, `qwen3-vl:8b`" in evals/RESULTS.md), off '
            "got fewer trades whole than nothing sent, and every reply it gave was empty, so off "
            "is not the default; nor is on, which qwen2.5:7b, the model the program extracts "
            "with, cannot do.",
        ),
        Variable.SCREENSHOT_MAX_MB: About(
            "screenshot_max_mb",
            "The largest screenshot taken, in MB of 1,048,576 bytes; a larger file is turned "
            "away before anything is sent. A whole number, from 1 to "
            f"{MAX_SCREENSHOT_MB}, the most Streamlit takes in one upload by default.",
            "Above any phone's screenshot, so none is turned away: the largest phone screens, "
            "1320 by 2868 pixels, come to about 14.4 MB even with no compression at all, four "
            "bytes to a pixel, and a PNG of an order page, mostly flat colour, is far smaller. "
            "A file larger than that, such as a camera's photo or a file chosen by mistake, is "
            "turned away at once rather than after a long wait for the vision model.",
        ),
        Variable.DEEPSEEK_KEY: About(
            "deepseek_key",
            f"The key for DeepSeek, sent as a bearer token when {Variable.PLUG.value} is "
            "deepseek and to no other server. Never shown. Set in the environment, or pasted "
            "on the Settings page for one browser tab: closing or refreshing the tab stops "
            "using it, and it is gone when the program ends.",
            f"None: nothing is sent to DeepSeek unless {Variable.PLUG.value} is deepseek.",
        ),
    }
)


# 两把密钥：都不能当作一项设置改。
# DeepSeek 那把可以在设置页自己的密码框里贴（typed_deepseek_key），不走 apply_changes。
KEY_VARIABLES = frozenset({Variable.KEY, Variable.DEEPSEEK_KEY})


@dataclass(frozen=True)
class Service:
    """这个类是设置里指名的一个云服务，装它所有固定的东西。

    name 是页面上怎么叫它。
    address 和 model 在地址和模型名留着默认值时使用。
    key 是读它的密钥用的那一个变量。
    reply_format 是怎么向它要表格式的回复，fields 是每个请求正文里要加的字段。
    """

    name: str
    address: str
    model: str
    key: Variable
    reply_format: ReplyFormat
    fields: Mapping[str, object]


# 每个设置固定的服务占一行，多一个服务就多一行。
# DeepSeek 不收 JSON 格式表，只收 JSON 对象，不叫它别想，它就先想（它自己的文档，2026-11-27 读的）。
# 这里把思考关掉，因为会想的模型，每一步都得把它想的内容交回去。
SERVICES: Mapping[Plug, Service] = MappingProxyType(
    {
        Plug.DEEPSEEK: Service(
            name="DeepSeek",
            address=DEEPSEEK_ADDRESS,
            model=DEEPSEEK_MODEL,
            key=Variable.DEEPSEEK_KEY,
            reply_format=ReplyFormat.JSON_OBJECT,
            fields=MappingProxyType({"thinking": MappingProxyType({"type": "disabled"})}),
        ),
    }
)


def effective_settings(settings: ModelSettings) -> ModelSettings:
    """这个函数把设置变成模型实际用的样子：把指名服务的地址和模型填上。

    插头指名的服务（SERVICES）有固定的地址和模型，设置里还是默认值的就用它的。
    举例：只设 plug 是 deepseek，答地址 https://api.deepseek.com、模型 deepseek-v4-pro。
    举例：模型另设成 deepseek-flash，就用 deepseek-flash。别的插头原样返回。
    它在设置页的改动放进去之后调用一次。
    所有显示或发送地址、模型的地方，用的都是它的结果。

    什么时候出错：settings 不是 ModelSettings，抛 TypeError。
    """
    if not isinstance(settings, ModelSettings):
        raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
    service = SERVICES.get(settings.plug)
    if service is None:
        return settings
    address = service.address if settings.base_url == DEFAULT_BASE_URL else settings.base_url
    model = service.model if settings.model == DEFAULT_MODEL else settings.model
    return replace(settings, base_url=address, model=model)


def key_in_use(settings: ModelSettings) -> Secret | None:
    """这个函数给出这个插头要发的密钥：deepseek 用 DeepSeek 自己的，别的用通用的。"""
    return settings.deepseek_key if settings.plug is Plug.DEEPSEEK else settings.api_key


def key_variable(settings: ModelSettings) -> Variable:
    """这个函数给出这个插头要发的密钥，是从哪个变量读来的。"""
    service = SERVICES.get(settings.plug)
    return Variable.KEY if service is None else service.key


def every_key(settings: ModelSettings) -> tuple[Secret, ...]:
    """这个函数给出设置里的两把密钥，这样显示文字的地方可以把两把都藏起来。"""
    return tuple(key for key in (settings.api_key, settings.deepseek_key) if key is not None)


def load_model_settings(environ: Mapping[str, str] | None = None) -> ModelSettings:
    """这个函数从 environ 读出模型设置，environ 是 None 时读本进程的环境。

    什么时候出错：有带前缀却不认识的变量，或某个变量的值不合格，抛 SettingsError。
    """
    source = os.environ if environ is None else environ
    _refuse_unknown_variables(source)
    given = {variable: _given(source, variable) for variable in Variable}
    return ModelSettings(
        **{
            ABOUT[variable].field: _read(variable, text)
            for variable, text in given.items()
            if text is not None
        }
    )


def apply_changes(settings: ModelSettings, changes: Mapping[Variable, str]) -> ModelSettings:
    """这个函数把 changes 放进 settings，每个值的读法和检查，和从环境读一模一样。

    只有空格的值，取变量的默认值，和空的环境变量一样。
    两把密钥都不能这样改。settings 本身永远不变，返回的是一份新的。

    什么时候出错：变量不认识、想改密钥、值不是文字，抛 SettingsError。
    值格式不对或超出范围，也抛 SettingsError。
    错误信息里点名变量和它的规则。
    """
    if not isinstance(settings, ModelSettings):
        raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
    values: dict[str, object] = {}
    for variable, text in changes.items():
        if not isinstance(variable, Variable):
            raise SettingsError(f"unknown setting {variable!r}; the known ones are {_known()}")
        if variable in KEY_VARIABLES:
            raise SettingsError(
                f"{variable.value}: a key is not changed as a setting; it is set in the "
                "environment, and DeepSeek's may be pasted in its own box on the Settings page"
            )
        if not isinstance(text, str):
            raise SettingsError(f"{variable.value}: a value is text, not {type(text).__name__}")
        field = ABOUT[variable].field
        given = text.strip()
        values[field] = getattr(_DEFAULTS, field) if not given else _read(variable, given)
    return replace(settings, **values)


# 在页面上贴的密钥最长多少个字符：和 _VISIBLE_ASCII 的上限一样，环境里那把也这样查。
TYPED_KEY_MAX_LENGTH = 2048


def typed_deepseek_key(text: str) -> TypedKey | None:
    """这个函数把设置页上贴的文字变成 DeepSeek 的密钥；什么都没贴就答 None。

    先去掉前后的空格，和环境变量那条路一样；再按环境里那把的同一条规矩查。
    举例："  sk-abc123  " → 答装着 "sk-abc123" 的 TypedKey；"   " → 答 None。
    举例："sk-abc 123" → 被拒，说中间有空格。

    什么时候出错：不合规矩抛 SettingsError，只说是哪条规矩，绝不重复贴进来的字。
    """
    given = text.strip()
    if not given:
        return None
    name = Variable.DEEPSEEK_KEY.value
    if len(given) > TYPED_KEY_MAX_LENGTH:
        raise SettingsError(
            f"{name}: a key is at most {TYPED_KEY_MAX_LENGTH} characters; this one is longer"
        )
    if any(character.isspace() for character in given):
        raise SettingsError(f"{name}: a key has no spaces inside; this one has")
    key = TypedKey(given)
    _check_key(key, Variable.DEEPSEEK_KEY)
    return key


def _known() -> str:
    return ", ".join(sorted(variable.value for variable in Variable))


def _read(variable: Variable, text: str) -> object:
    """这个函数把已去掉空格、不为空的 text，读成 variable 的值，这时还没检查。"""
    if variable is Variable.PLUG:
        return _plug(text)
    if variable is Variable.URL:
        return _strip_trailing_slash(text)
    if variable in (Variable.NAME, Variable.VISION_NAME):
        return text
    if variable is Variable.THINK:
        return _thinking(text)
    if variable in KEY_VARIABLES:
        return Secret(text)
    if variable in _WHOLE_VARIABLES:
        return _whole(variable)(text)
    return _number(variable)(text)


_WHOLE_VARIABLES = frozenset(
    {
        Variable.MAX_REPLY_TOKENS,
        Variable.CONTEXT_TOKENS,
        Variable.RETRIES,
        Variable.SCREENSHOT_MAX_MB,
    }
)


def _refuse_unknown_variables(source: Mapping[str, str]) -> None:
    known = {variable.value for variable in Variable}
    unknown = sorted(name for name in source if name.startswith(ENV_PREFIX) and name not in known)
    if unknown:
        raise SettingsError(f"unknown setting {', '.join(unknown)}; the known ones are {_known()}")


def _given(source: Mapping[str, str], variable: Variable) -> str | None:
    """这个函数取变量去掉前后空格的值，没设或全是空格就返回 None。"""
    value = source.get(variable.value)
    if value is None or not value.strip():
        return None
    return value.strip()


def _plugs() -> str:
    return " or ".join(plug.value for plug in Plug)


def _plug(text: str) -> Plug:
    try:
        return Plug(text)
    except ValueError:
        raise SettingsError(
            f"{Variable.PLUG.value}: {_shown(text)} is not a plug; it is {_plugs()}"
        ) from None


def _thinkings() -> str:
    return ", ".join(thinking.value for thinking in Thinking)


def _thinking(text: str) -> Thinking:
    try:
        return Thinking(text)
    except ValueError:
        raise SettingsError(
            f"{Variable.THINK.value}: {_shown(text)} is not a thinking setting; "
            f"it is one of {_thinkings()}"
        ) from None


def _strip_trailing_slash(text: str) -> str:
    return text.rstrip("/") if text.rstrip("/") else text


def _number(variable: Variable) -> Callable[[str], float]:
    def convert(text: str) -> float:
        if _PLAIN_NUMBER.fullmatch(text) is None:
            raise SettingsError(
                f"{variable.value}: {_shown(text)} is not a plain number such as 0.5 "
                "(digits, at most one point, no sign or exponent)"
            )
        return float(text)

    return convert


def _whole(variable: Variable) -> Callable[[str], int]:
    def convert(text: str) -> int:
        if _WHOLE_NUMBER.fullmatch(text) is None:
            raise SettingsError(
                f"{variable.value}: {_shown(text)} is not a whole number of at most 9 digits"
            )
        return int(text)

    return convert


def _shown(text: str) -> str:
    """这个函数把一个值加引号并截短，好放进错误信息。绝不能用在密钥上。"""
    return repr(text if len(text) <= 40 else text[:40] + "...")


def _check_base_url(url: object) -> None:
    name = Variable.URL.value
    if not isinstance(url, str) or _VISIBLE_ASCII.fullmatch(url) is None:
        raise SettingsError(f"{name}: an address is printable ASCII without spaces")
    not_an_address = SettingsError(
        f"{name}: {_shown(url)} is not an address such as {DEFAULT_BASE_URL}"
    )
    try:
        parts = urlsplit(url)
    except ValueError:
        raise not_an_address from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise not_an_address
    try:
        port_is_valid = parts.port is None or parts.port > 0
    except ValueError:
        port_is_valid = False
    if not port_is_valid:
        raise SettingsError(f"{name}: {_shown(url)} has a port that is not a valid number")
    if parts.username is not None or parts.password is not None:
        raise SettingsError(
            f"{name}: an address may not hold a user name or password; use {Variable.KEY.value}"
        )
    if parts.query or parts.fragment or url.endswith(("?", "#")):
        raise SettingsError(f"{name}: an address may not have a query or a fragment")


def _check_visible(variable: Variable, value: object) -> None:
    if not isinstance(value, str) or _VISIBLE_ASCII.fullmatch(value) is None:
        raise SettingsError(f"{variable.value}: {value!r} is not printable ASCII without spaces")


def _check_key(key: Secret, variable: Variable = Variable.KEY) -> None:
    # 只说错在哪里，绝不重复密钥。
    value = key.reveal()
    if not isinstance(value, str) or _VISIBLE_ASCII.fullmatch(value) is None:
        raise SettingsError(
            f"{variable.value}: a key is printable ASCII without spaces; this one is not"
        )


def _check_range(
    variable: Variable, value: object, keeps: Callable[[float], bool], expected: str
) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SettingsError(f"{variable.value}: must be a number, not {type(value).__name__}")
    if not math.isfinite(value) or not keeps(value):
        raise SettingsError(f"{variable.value}: {value!r} is out of range; it must be {expected}")


def _check_whole(
    variable: Variable, value: object, *, lowest: int, highest: int | None = None
) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SettingsError(f"{variable.value}: must be a whole number, not {type(value).__name__}")
    if value < lowest or (highest is not None and value > highest):
        top = "" if highest is None else f" and at most {highest}"
        raise SettingsError(
            f"{variable.value}: {value} is out of range; it must be {lowest} or more{top}"
        )


# 设置页上留空的值代表什么，和留空的变量一样。
# 放在最后造，因为它要用到的每个检查都已经定义好了。
_DEFAULTS = ModelSettings()


# --- 数据放在哪里 ---------------------------------------------------------

DATA_DIRECTORY_VARIABLE = "LEDGER_HAND_DATA_DIR"
# 放在程序旁边，仓库自己的忽略文件把它挡在 Git 之外。
DEFAULT_DATA_DIRECTORY = "data"
# 小账：存买卖的 SQLite 文件。
BOOK_FILE_NAME = "ledger-hand-book.sqlite3"
# 导出文件写进的文件夹。
EXPORTS_DIRECTORY_NAME = "exports"
# 助手在这台机器上的记录：对它说的每件事写成一行 JSON。
# 是明文，从不进 Git，也不进小账。
ASSISTANT_RECORD_FILE_NAME = "assistant-record.jsonl"
# 用户用代码回答过的资产名，存成明文 JSON，从不进 Git，也不进小账。
# 删掉这个文件，它们就被忘掉。
ASSET_NAMES_FILE_NAME = "asset-names.json"


@dataclass(frozen=True)
class DataPlaces:
    """这个类说明数据放在哪里。

    有数据文件夹、里面的小账、导出文件夹、助手的记录，和用户回答过的资产名。"""

    directory: Path

    @property
    def book(self) -> Path:
        """这个属性是小账的文件，里面存确认过的买卖。"""
        return self.directory / BOOK_FILE_NAME

    @property
    def exports(self) -> Path:
        """这个属性是放导出 JSON 的文件夹。"""
        return self.directory / EXPORTS_DIRECTORY_NAME

    @property
    def assistant_record(self) -> Path:
        """这个属性是助手在这台机器上的记录文件。"""
        return self.directory / ASSISTANT_RECORD_FILE_NAME

    @property
    def asset_names(self) -> Path:
        """这个属性是存用户回答过的资产名的文件。"""
        return self.directory / ASSET_NAMES_FILE_NAME


def load_data_places(
    environ: Mapping[str, str] | None = None, *, working_directory: Path | None = None
) -> DataPlaces:
    """这个函数读数据放在哪里，从 environ 读，是 None 时读本进程的环境。

    文件夹由 LEDGER_HAND_DATA_DIR 指定，没设就是当前工作目录下的 data。
    这个变量不带模型设置的前缀，所以它不是模型设置，脚本读的别的 LEDGER_HAND_ 变量也不受影响。
    相对路径和默认值，从 working_directory 算起，是 None 就从当前目录算；开头的 ~ 是用户主目录。
    这里什么也不建，文件夹由第一个往里写的人去建。

    什么时候出错：文件夹名里有 NUL 字符，抛 SettingsError。
    """
    source = os.environ if environ is None else environ
    base = Path.cwd() if working_directory is None else working_directory
    value = source.get(DATA_DIRECTORY_VARIABLE)
    if value is None or not value.strip():
        return DataPlaces(base / DEFAULT_DATA_DIRECTORY)
    named = value.strip()
    if "\0" in named:
        raise SettingsError(
            f"{DATA_DIRECTORY_VARIABLE}: a folder's name cannot hold a NUL character"
        )
    return DataPlaces(base / Path(named).expanduser())


# --- 助手一轮最多走几步 ---------------------------------------------------

ASSISTANT_STEPS_VARIABLE = "LEDGER_HAND_ASSISTANT_STEPS"
# 6：改一笔买卖是助手要做的事里步数最多的（查这笔、提议改、回答）。
# 6 步够这三步，再留出走错一步的余地。
# 而模型原地打转时，在这台机器上约半分钟就会被停下。
DEFAULT_ASSISTANT_STEPS = 6
# 2：一步调用工具，一步照回来的结果回答。
FEWEST_ASSISTANT_STEPS = 2
# 20：每一步是一次调用模型，在这里各要几秒。
# 超过 20 步，人为等一句话就要等一分钟以上。
MOST_ASSISTANT_STEPS = 20


def load_assistant_steps(environ: Mapping[str, str] | None = None) -> int:
    """这个函数读助手一轮最多可以问几次模型，从 environ 读，是 None 时读本进程的环境。

    变量是 LEDGER_HAND_ASSISTANT_STEPS，没设就是 6。它不是模型设置，设置页不显示。
    没设或只有空格，用默认值 6。

    什么时候出错：不是 FEWEST_ASSISTANT_STEPS 到 MOST_ASSISTANT_STEPS 之间的整数，
    抛 SettingsError，并点名变量。举例："2" 和 "20" 合格，"1" 和 "21" 被拒。
    """
    source = os.environ if environ is None else environ
    value = source.get(ASSISTANT_STEPS_VARIABLE)
    if value is None or not value.strip():
        return DEFAULT_ASSISTANT_STEPS
    written = value.strip()
    if not re.fullmatch(r"[0-9]{1,3}", written) or not (
        FEWEST_ASSISTANT_STEPS <= int(written) <= MOST_ASSISTANT_STEPS
    ):
        raise SettingsError(
            f"{ASSISTANT_STEPS_VARIABLE}: a whole number from {FEWEST_ASSISTANT_STEPS} "
            f"to {MOST_ASSISTANT_STEPS}, not {written!r}"
        )
    return int(written)


# --- 成交价离市场价多远算可疑 ---------------------------------------------

PRICE_GAP_TIMES_VARIABLE = "LEDGER_HAND_PRICE_GAP_TIMES"
# 5：2026-11-25 由派活会话定，没有出处，产品负责人可以改（81A 第 5 部分第 7 条）。
# 成交价至少是市场价的 5 倍，或至多是它的五分之一，就标可疑；正好 5 倍也算。
DEFAULT_PRICE_GAP_TIMES = Decimal("5")
# 要大于 1：等于或小于 1，每个成交价都会被标。最多 1000：超过它就等于不比。
# 两个界限先这样取，等有了理由再定（2026-11-25 定）。
LEAST_PRICE_GAP_TIMES = Decimal("1")
MOST_PRICE_GAP_TIMES = Decimal("1000")


def load_price_gap_times(environ: Mapping[str, str] | None = None) -> Decimal:
    """这个函数读成交价和市场价差几倍，才标成可疑，从 environ 读，是 None 时读本进程的环境。

    变量是 LEDGER_HAND_PRICE_GAP_TIMES，没设就是 5。它不是模型设置，设置页不显示。
    举例：默认 5，市场价是 100，成交价 500 或 20 都标可疑，成交价 300 不标。
    正好 5 倍也算。

    什么时候出错：不是大于 LEAST_PRICE_GAP_TIMES、不超过 MOST_PRICE_GAP_TIMES 的小数，
    抛 SettingsError，并点名变量。举例："5" 和 "2.5" 合格，"1" 和 "abc" 被拒。
    """
    source = os.environ if environ is None else environ
    value = source.get(PRICE_GAP_TIMES_VARIABLE)
    if value is None or not value.strip():
        return DEFAULT_PRICE_GAP_TIMES
    written = value.strip()
    refused = SettingsError(
        f"{PRICE_GAP_TIMES_VARIABLE}: a number above {LEAST_PRICE_GAP_TIMES} and at most "
        f"{MOST_PRICE_GAP_TIMES}, such as 5 or 2.5, not {written!r}"
    )
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,6})?", written, flags=re.ASCII):
        raise refused
    try:
        times = Decimal(written)
    except InvalidOperation:
        raise refused from None
    if not LEAST_PRICE_GAP_TIMES < times <= MOST_PRICE_GAP_TIMES:
        raise refused
    return times


# --- 两种钱之间的汇率离上一次多远算可疑 ------------------------------------

RATE_GAP_PERCENT_VARIABLE = "LEDGER_HAND_RATE_GAP_PERCENT"
# 百分之 10：2026-11-25 由派活会话定，没有出处，产品负责人可以改。
# 出处在 87B 第 4 部分第 6 条，和 88 第 29 条。
# 同样用这种钱付、资产也用同一种钱计价的买卖，最近一笔的汇率是比较对象。
# 汇率比它差得超过这个数，就标可疑；正好差这么多不算。
DEFAULT_RATE_GAP_PERCENT = Decimal("10")
# 要大于 0：等于 0 时，只有一模一样的汇率才不被标。最多 1000：超过它，说错了十倍的数也永远不被标。
# 两个界限先这样取，等有了理由再定（2026-11-26 定）。
LEAST_RATE_GAP_PERCENT = Decimal("0")
MOST_RATE_GAP_PERCENT = Decimal("1000")


def load_rate_gap_percent(environ: Mapping[str, str] | None = None) -> Decimal:
    """这个函数读汇率和上一次差百分之几，才标成可疑，从 environ 读，是 None 时读本进程的环境。

    指的是用另一种钱付的买卖，它的汇率（costRate）和账本里最近一笔同样的买卖比。
    变量是 LEDGER_HAND_RATE_GAP_PERCENT，没设就是 10。它不是模型设置，设置页不显示。
    举例：默认 10，上一次汇率是 1.0859，这次是 1.2 就差得远，是 1.1 就不远。

    什么时候出错：不是大于 LEAST_RATE_GAP_PERCENT、不超过 MOST_RATE_GAP_PERCENT 的小数，
    抛 SettingsError，并点名变量。举例："10" 和 "2.5" 合格，"0" 和 "abc" 被拒。
    """
    source = os.environ if environ is None else environ
    value = source.get(RATE_GAP_PERCENT_VARIABLE)
    if value is None or not value.strip():
        return DEFAULT_RATE_GAP_PERCENT
    written = value.strip()
    refused = SettingsError(
        f"{RATE_GAP_PERCENT_VARIABLE}: a number above {LEAST_RATE_GAP_PERCENT} and at most "
        f"{MOST_RATE_GAP_PERCENT}, such as 10 or 2.5, not {written!r}"
    )
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,6})?", written, flags=re.ASCII):
        raise refused
    try:
        percent = Decimal(written)
    except InvalidOperation:
        raise refused from None
    if not LEAST_RATE_GAP_PERCENT < percent <= MOST_RATE_GAP_PERCENT:
        raise refused
    return percent


# --- 账本助手连接怎么启动 -------------------------------------------------

LEDGER_DIRECTORY_VARIABLE = "LEDGER_HAND_LEDGER_DIR"
LEDGER_LINK_PORT_VARIABLE = "LEDGER_HAND_LEDGER_LINK_PORT"
LEDGER_PAGE_PORT_VARIABLE = "LEDGER_HAND_LEDGER_PAGE_PORT"
# 这是账本自己的默认值（账本里 assistant-link/README.md 的「启动助手连接」一节）。
# 这样什么都不设时，两边也对得上。
DEFAULT_LEDGER_LINK_PORT = 47651
DEFAULT_LEDGER_PAGE_PORT = 3000
# 启动连接时，除口令外，只带本进程的这两个变量。
# PATH 用来找到 Node.js，HOME 是 Node.js 找它自己设置的地方。
_LINK_INHERITED_VARIABLES = ("PATH", "HOME")
# 在 Windows 上多带三个。
# 没有 SYSTEMROOT，Node.js 拿不到系统的随机数，马上以退出码 134 停下。
# 这是 2026-11-27 在 Windows 11、Node.js 24 上量的。
# 同一次量里，把 WINDIR、SYSTEMDRIVE、TEMP、TMP、USERPROFILE、APPDATA、
# LOCALAPPDATA、PATHEXT、COMSPEC 逐个拿掉，连接都还能启动、能答一个工具调用。
# 没有 TEMP 和 TMP，连接也能启动，但 tsx 会把缓存放进 Windows 文件夹自己的 Temp。
# 带上它们，缓存就放进用户自己的临时文件夹，不往系统文件夹里写任何东西（2026-11-27 定）。
_LINK_INHERITED_ON_WINDOWS = ("SYSTEMROOT", "TEMP", "TMP")
_HIGHEST_PORT = 65535


@dataclass(frozen=True)
class LedgerLinkSettings:
    """这个类装启动账本助手连接要用的东西。

    directory 是账本的文件夹，没写明就是 None。
    environment 只装启动连接时要带的变量，口令不在其中，口令在造连接的地方现造。
    """

    directory: Path | None
    link_port: int = DEFAULT_LEDGER_LINK_PORT
    page_port: int = DEFAULT_LEDGER_PAGE_PORT
    environment: Mapping[str, str] = MappingProxyType({})


def load_ledger_link_settings(
    environ: Mapping[str, str] | None = None, *, platform: str | None = None
) -> LedgerLinkSettings:
    """这个函数读启动账本助手连接要用的设置，从 environ 读，是 None 时读本进程的环境。

    助手连接是账本自己文件夹里的一个小 Node.js 程序，把助手的工具调用交给账本页。
    读的有账本文件夹（LEDGER_HAND_LEDGER_DIR）。
    还有连接监听的端口、账本页打开的端口，和启动连接时带的几个环境变量。它们都不是模型设置。
    文件夹可以不设，那 directory 就是 None；开头的 ~ 是用户主目录。
    platform 是系统名，写法同 sys.platform，None 就用本机的。
    win32 上带的变量是 PATH、HOME、SYSTEMROOT、TEMP、TMP，别的系统只带 PATH 和 HOME；没设的不带。
    这里不查磁盘，也不启动任何东西。

    什么时候出错：端口不是 1 到 65535 的整数，或文件夹名里有 NUL 字符，抛 SettingsError。
    """
    source = os.environ if environ is None else environ
    system = sys.platform if platform is None else platform
    inherited = _LINK_INHERITED_VARIABLES
    if system == "win32":
        inherited = (*inherited, *_LINK_INHERITED_ON_WINDOWS)
    folder = source.get(LEDGER_DIRECTORY_VARIABLE, "").strip()
    if "\0" in folder:
        raise SettingsError(
            f"{LEDGER_DIRECTORY_VARIABLE}: a folder's name cannot hold a NUL character"
        )
    return LedgerLinkSettings(
        directory=Path(folder).expanduser() if folder else None,
        link_port=_port(source, LEDGER_LINK_PORT_VARIABLE, DEFAULT_LEDGER_LINK_PORT),
        page_port=_port(source, LEDGER_PAGE_PORT_VARIABLE, DEFAULT_LEDGER_PAGE_PORT),
        environment=MappingProxyType({name: source[name] for name in inherited if name in source}),
    )


def _port(source: Mapping[str, str], variable: str, default: int) -> int:
    """这个函数读 variable 指的端口，没设或全是空格就用 default。

    举例：值是 "47651"，答 47651。值是 "70000"，超过 65535，抛 SettingsError。
    """
    value = source.get(variable, "").strip()
    if not value:
        return default
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= _HIGHEST_PORT:
        raise SettingsError(f"{variable}: a whole number from 1 to {_HIGHEST_PORT}, not {value!r}")
    return int(value)


# --- 助手页先找哪个账本 ---------------------------------------------------

ASSISTANT_LEDGER_VARIABLE = "LEDGER_HAND_ASSISTANT_LEDGER"


class AssistantLedger(enum.Enum):
    """这个类说明助手页找哪个账本，值就是变量要设成的字。

    DEMO 是内存里编出来的演示账本，PAGE 是用户自己的账本页（经助手连接）。
    DEMO 是默认值（68B3 第二部分第 1 条，2026-11-25 定）。
    原因：检查、量过的结果、演示用的九句话都对着它跑，没有账本文件夹的机器上也有它。
    """

    # 默认值（68B3 第二部分第 1 条，2026-11-25 定）。
    # 检查、量过的结果、演示用的九句话都对着它跑。
    # 没有账本文件夹的机器上也有它。
    DEMO = "demo"
    PAGE = "page"


def load_assistant_ledger(environ: Mapping[str, str] | None = None) -> AssistantLedger:
    """这个函数读助手页新开一页先找哪个账本，从 environ 读，是 None 时读本进程的环境。

    变量是 LEDGER_HAND_ASSISTANT_LEDGER。页面随时可以来回切换，这里只管新开的一页从哪个开始。
    没设或只有空格，答演示账本。

    什么时候出错：值不是 demo 也不是 page，抛 SettingsError，并点名变量。
    """
    source = os.environ if environ is None else environ
    value = source.get(ASSISTANT_LEDGER_VARIABLE, "").strip()
    if not value:
        return AssistantLedger.DEMO
    for choice in AssistantLedger:
        if value == choice.value:
            return choice
    allowed = " or ".join(choice.value for choice in AssistantLedger)
    raise SettingsError(f"{ASSISTANT_LEDGER_VARIABLE}: {allowed}, not {value!r}")


# --- 助手怎么配资产的名字 -------------------------------------------------

NAME_TABLE_VARIABLE = "LEDGER_HAND_NAME_TABLE"
REMEMBER_NAMES_VARIABLE = "LEDGER_HAND_REMEMBER_NAMES"


class Switch(enum.StrEnum):
    """这个类是一个开关，值就是变量要设成的字：on 或 off。"""

    ON = "on"
    OFF = "off"


# 关：2026-11-27 在名字集的练习那一半上量过。
# 整个助手对「2股微软和英特尔」发了两股。
# 因为提取把这句拆成了两笔买卖，对照表又各配上一个名字。
# 所以对照表先关着，等有办法通过名字集再说。
# 关着时，「微软」这样的名字照旧去问用户；开着时，按对照表配。
DEFAULT_NAME_TABLE = Switch.OFF
# 开：只记用户说过、又用账本代码回答过的名字，所以不会是模型编出来的（2026-11-27 定）。
DEFAULT_REMEMBER_NAMES = Switch.ON


def load_name_table(environ: Mapping[str, str] | None = None) -> bool:
    """这个函数读助手要不要按程序里的公司名对照表去配名字。

    从 environ 读，是 None 时读本进程的环境。

    名字指账本自己的名单不认识的资产名，比如「微软」。变量是 LEDGER_HAND_NAME_TABLE。
    没设或只有空格，用默认值（关）。

    什么时候出错：值不是 on 也不是 off，抛 SettingsError，并点名变量。
    """
    return _switch(environ, NAME_TABLE_VARIABLE, DEFAULT_NAME_TABLE)


def load_remember_names(environ: Mapping[str, str] | None = None) -> bool:
    """这个函数读助手要不要按用户以前的回答去配名字，并记住它们。

    读法和 load_name_table 一样，变量是 LEDGER_HAND_REMEMBER_NAMES，默认开。
    记下的回答存在数据文件夹里的 asset-names.json。
    """
    return _switch(environ, REMEMBER_NAMES_VARIABLE, DEFAULT_REMEMBER_NAMES)


def _switch(environ: Mapping[str, str] | None, variable: str, default: Switch) -> bool:
    """这个函数读一个开关变量，没设或全是空格就用 default，返回它是不是开。"""
    source = os.environ if environ is None else environ
    value = source.get(variable)
    if value is None or not value.strip():
        return default is Switch.ON
    written = value.strip()
    try:
        return Switch(written) is Switch.ON
    except ValueError:
        raise SettingsError(
            f"{variable}: {Switch.ON.value} or {Switch.OFF.value}, not {written!r}"
        ) from None
