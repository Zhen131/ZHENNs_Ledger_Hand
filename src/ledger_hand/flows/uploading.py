"""这个文件管一件事：人上传截图后，先做几道检查，都过了才交给视觉模型去念。

念成了，返回 UploadRead，里面是念出的文字（PictureRead）。
这段文字可以给人看、让人改、再和备注合成一段话（screenshot.start_from_reading）。
没念成，返回 UploadNotRead：哪种问题、文件大小、上限，有的话再带模型的错。

这个文件不管图片怎么念，那是 extraction/picture_reading 的事。
视觉模型和检查都从外面传进来，这里不读时钟、时区和环境，也不留图片。
一个决定：「念出来是空的」靠本地插头的一句话 EMPTY_REPLY_WORDS 判断。
插头就是这样说空回复的，整段回复都花在思考上的模型也算。有一个测试把它和插头对上。
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass

from ledger_hand.extraction.picture_reading import PictureNotRead, PictureRead, ReadingProblem
from ledger_hand.flows.screenshot import read_screenshot
from ledger_hand.ports import (
    ModelError,
    ModelErrorKind,
    ModelPort,
    Picture,
    PictureKind,
    picture_kind,
)
from ledger_hand.settings import ModelSettings, Plug

# 一个 MB 是 1024 乘 1024 字节，设置和 Streamlit 自己的上传上限都这样算。
BYTES_PER_MB = 1024 * 1024
# 本地插头的消息里，说回复文字是空白的那句话。
EMPTY_REPLY_WORDS = "has an empty reply"


class VisionModelPresence(enum.Enum):
    """模型服务有没有设置里写的那个视觉模型。"""

    PRESENT = "the model server has the vision model"
    MISSING = "the model server does not have the vision model"


type VisionModelCheck = Callable[[], VisionModelPresence]
"""Asks the model server whether it has the vision model; raises ``ModelError`` when it cannot."""


class UploadProblem(enum.Enum):
    """上传的截图为什么没念成，枚举的值就是那句原因。"""

    CLOUD_PLUG = "the cloud plug sends no pictures"
    TOO_LARGE = "the file is larger than the limit"
    NOT_A_PICTURE = "the file is neither a PNG nor a JPEG"
    VISION_MODEL_MISSING = "the model server does not have the vision model"
    VISION_MODEL_UNCHECKED = "the model server could not be asked for the vision model"
    MODEL_FAILED = "the vision model failed while reading"
    EMPTY = "the vision model read nothing"
    CUT_OFF = "the reading reached the longest reply and was cut off"


@dataclass(frozen=True)
class UploadRead:
    """截图念成了：视觉模型念出的内容。"""

    reading: PictureRead


@dataclass(frozen=True)
class UploadNotRead:
    """截图为什么没念成，以及把这件事说清要用的东西。

    size_bytes 是文件大小，limit_mb 是设置里的上限。
    error 是模型的错，在问不成服务或视觉模型出错时有。
    reading 是没念成的那次结果，图片送出去之后才有。
    """

    problem: UploadProblem
    size_bytes: int
    limit_mb: int
    error: ModelError | None = None
    reading: PictureNotRead | None = None


UploadOutcome = UploadRead | UploadNotRead

# 回复回来了但有毛病，每种毛病在这里怎么说。
_READING_PROBLEMS = {ReadingProblem.CUT_OFF: UploadProblem.CUT_OFF}


def read_upload(
    data: bytes,
    settings: ModelSettings,
    *,
    vision_model: ModelPort | None,
    check: VisionModelCheck | None,
) -> UploadOutcome:
    """这个函数把上传的 data 一步步检查，每步都过了才去念，碰到第一个不过的就停。

    不过的五种。云端插头不送图片。文件比上限大（正好等于上限就收）。
    文件头不是 PNG 或 JPEG（只看开头几个字节，空文件也不是）。
    模型服务没有视觉模型，或问不成。念的时候模型出错、什么也没念出、回复被截断。
    前三种不问任何人，所以立刻说明。

    举例：设置上限 5 MB，文件 5242880 字节正好收，5242881 字节就是 TOO_LARGE。

    什么时候出错：data 不是 bytes、settings 不是 ModelSettings，抛 TypeError。
    本地插头却没给 vision_model 或 check（只有云端插头可以是 None），抛 ValueError。
    别的不过都不抛错，返回 UploadNotRead。
    """
    if not isinstance(data, bytes):
        raise TypeError(f"an upload is bytes, not {type(data).__name__}")
    if not isinstance(settings, ModelSettings):
        raise TypeError(f"settings must be ModelSettings, not {type(settings).__name__}")
    size, limit = len(data), settings.screenshot_max_mb
    kind = picture_kind(data)
    problem = _before_asking(size, kind, settings)
    if problem is not None:
        return UploadNotRead(problem, size, limit)
    if vision_model is None or check is None or kind is None:
        raise ValueError("the local plug reads a screenshot with the vision model and its check")
    try:
        presence = check()
    except ModelError as error:
        return UploadNotRead(UploadProblem.VISION_MODEL_UNCHECKED, size, limit, error=error)
    if presence is not VisionModelPresence.PRESENT:
        return UploadNotRead(UploadProblem.VISION_MODEL_MISSING, size, limit)
    reading = read_screenshot(Picture(data, kind), vision_model)
    if isinstance(reading, PictureNotRead):
        return UploadNotRead(_not_read(reading), size, limit, error=reading.error, reading=reading)
    if not reading.text.strip():
        return UploadNotRead(UploadProblem.EMPTY, size, limit)
    return UploadRead(reading)


def _before_asking(
    size: int, kind: PictureKind | None, settings: ModelSettings
) -> UploadProblem | None:
    """这个函数返回不向任何人要东西的前三步里第一个没过的，都过了返回 None。"""
    if settings.plug is not Plug.LOCAL:
        return UploadProblem.CLOUD_PLUG
    if size > settings.screenshot_max_mb * BYTES_PER_MB:
        return UploadProblem.TOO_LARGE
    if kind is None:
        return UploadProblem.NOT_A_PICTURE
    return None


def _not_read(reading: PictureNotRead) -> UploadProblem:
    """这个函数说明没念成的原因：有模型的错先看它，没有就取第一个毛病。"""
    if reading.error is not None:
        return UploadProblem.EMPTY if _is_empty_reply(reading.error) else UploadProblem.MODEL_FAILED
    first, *_ = reading.problems
    return _READING_PROBLEMS[first]


def _is_empty_reply(error: ModelError) -> bool:
    """这个函数判断 error 是不是本地插头在说「回复是空白的」。"""
    return error.kind is ModelErrorKind.MALFORMED_REPLY and EMPTY_REPLY_WORDS in error.message
