"""这个文件问本机 Ollama 服务器：你是哪个版本，设置里的模型指纹是什么。

量分的结果要和「是谁跑出来的」放在一起才有意义。
ask_identity 向设置里的 Ollama 服务器要版本（GET /api/version）和模型清单（GET /api/tags），
返回版本，加上设置所指模型的指纹（digest）。同一个模型名过一阵可能换了权重，指纹不会。

它不属于模型接口，只有本机插头才有这种话可说。
认得的回答有三样。
版本由字母、数字、点、加号、减号组成。
清单里有一条的 name 或 model 等于所要的模型。名字不带标签时，也认带 latest 标签的同名模型。
指纹是 64 位十六进制数，前面带不带 sha256: 都行。

这个文件不聊天，只问身份。
没有特别的决定。
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from ledger_hand.llm.exchange import Answer, Endpoint, exchange, failure_for_status, malformed
from ledger_hand.llm.reply_json import read_json_object
from ledger_hand.ports import ModelError, ModelErrorKind
from ledger_hand.settings import ModelSettings

VERSION_PATH = "/api/version"
MODELS_PATH = "/api/tags"

_VERSION = re.compile(r"[0-9A-Za-z.+-]{1,64}")
_FINGERPRINT = re.compile(r"(?:sha256:)?[0-9a-f]{64}")


@dataclass(frozen=True)
class BackendIdentity:
    """服务器的版本、所要的模型名，和这个模型的指纹。"""

    server_version: str
    model: str
    fingerprint: str


def ask_identity(
    settings: ModelSettings,
    *,
    transport: httpx.BaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> BackendIdentity:
    """这个函数问设置里的服务器它是谁，回答不出就抛 ModelError。

    什么时候出错：清单里没有这个模型，抛 MODEL_NOT_FOUND。
    版本或指纹的样子不认识，抛 MALFORMED_REPLY。连接失败和状态码按聊天时的办法分类。
    """
    endpoint = Endpoint(
        base_url=settings.base_url, api_key=settings.api_key, transport=transport, clock=clock
    )
    version_answer = _get(endpoint, VERSION_PATH, settings.timeout_seconds)
    version = read_json_object(version_answer, endpoint).get("version")
    if not isinstance(version, str) or _VERSION.fullmatch(version) is None:
        raise malformed("has no version in a known form", version_answer, endpoint)
    models_answer = _get(endpoint, MODELS_PATH, settings.timeout_seconds)
    entry = _entry_for(settings.model, models_answer, endpoint)
    fingerprint = entry.get("digest")
    if not isinstance(fingerprint, str) or _FINGERPRINT.fullmatch(fingerprint) is None:
        raise malformed("has no fingerprint in a known form for the model", models_answer, endpoint)
    return BackendIdentity(server_version=version, model=settings.model, fingerprint=fingerprint)


def _get(endpoint: Endpoint, path: str, timeout_seconds: float) -> Answer:
    answer = exchange(endpoint, "GET", path, content=None, timeout_seconds=timeout_seconds)
    if answer.status != 200:
        raise failure_for_status(answer, endpoint)
    return answer


def _entry_for(model: str, answer: Answer, endpoint: Endpoint) -> dict[str, object]:
    models = read_json_object(answer, endpoint).get("models")
    if not isinstance(models, list):
        raise malformed("has no list of models", answer, endpoint)
    wanted = {model} if ":" in model else {model, f"{model}:latest"}
    for entry in models:
        if not isinstance(entry, dict):
            raise malformed("has a model entry that is not an object", answer, endpoint)
        names = {entry.get("name"), entry.get("model")} if _plain(entry) else set()
        if names & wanted:
            return entry
    message = f"the model server at {endpoint.base_url} does not have the model {model!r}"
    raise ModelError(ModelErrorKind.MODEL_NOT_FOUND, message, status=answer.status)


def _plain(entry: dict[str, object]) -> bool:
    """这个函数判断清单条目的两个名字是文字或没有，能不能拿来比较。"""
    return all(isinstance(entry.get(key), str | None) for key in ("name", "model"))
