"""这个文件管一件事：让看图模型把截图上的订单念成文字（念截图）。

只问模型一次，不重问。念出来的文字原样交回，附上这次调用的记录和提示词版本名。
没念出来也说清为什么：模型接口出错，错原样留着；或者回答撞到长度上限被截断。
截断的念法不会当成完整的交出去。

念出来的是模型的回答，和别的回答一样不可信。
这里也没法拿它对照截图，因为没有用户自己写的字可比。
所以它只当文字交给后面，给用户看，再像打出来的话一样抽取。
这个文件不管抽取，也不读时钟，发图的插头由外面传进来。
默认提示词是 prompts/read.py 里的 read-1。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ledger_hand.extraction.picture_prompt import PicturePromptVersion
from ledger_hand.extraction.prompts.read import READ_PROMPT
from ledger_hand.ports import (
    FinishReason,
    Message,
    ModelError,
    ModelPort,
    Picture,
    ReplyRecord,
    Role,
)


class ReadingProblem(enum.Enum):
    """这个类列出回来的回答为什么算不上一次念截图，值就是那句原因。"""

    CUT_OFF = "the reading reached the longest reply and was cut off"


@dataclass(frozen=True)
class PictureRead:
    """这个类是念成功的结果：模型从图上念出的文字、每次调用的记录、用的版本名。"""

    text: str
    calls: tuple[ReplyRecord, ...]
    version: str


@dataclass(frozen=True)
class PictureNotRead:
    """这个类是没念出来的结果：模型的错，或者回答的问题；还有调用记录和版本名。"""

    error: ModelError | None
    problems: tuple[ReadingProblem, ...]
    calls: tuple[ReplyRecord, ...]
    version: str


PictureReading = PictureRead | PictureNotRead


def read_picture(
    picture: Picture, model: ModelPort, *, version: PicturePromptVersion = READ_PROMPT
) -> PictureReading:
    """这个函数把截图给 model 看，交回它念出的文字；念不出来就交回原因。

    系统消息放提示词版本的说明，用户消息放版本的请求，图跟在用户消息上。

    什么时候出错：picture 不是 Picture、version 不是 PicturePromptVersion，
    抛 TypeError。模型接口出错或回答被截断不抛错，返回 PictureNotRead。
    """
    if not isinstance(picture, Picture):
        raise TypeError(f"a picture is a Picture, not {type(picture).__name__}")
    if not isinstance(version, PicturePromptVersion):
        raise TypeError(f"a version is a PicturePromptVersion, not {type(version).__name__}")
    messages = (Message(Role.SYSTEM, version.instructions), Message(Role.USER, version.ask))
    try:
        reply = model.chat_with_pictures(messages, (picture,))
    except ModelError as error:
        return PictureNotRead(error, (), (), version.name)
    if reply.record.finish is FinishReason.LENGTH_LIMIT:
        return PictureNotRead(None, (ReadingProblem.CUT_OFF,), (reply.record,), version.name)
    return PictureRead(reply.text, (reply.record,), version.name)
