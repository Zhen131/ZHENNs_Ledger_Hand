"""这个文件造一个照剧本回答的假模型，给别处的测试用。它假装成模型接口，绝不碰真模型。

`ScriptedModel` 事先拿到剧本，每次预期的调用占一步。
一步可以是回复的文字、完整的 `ModelReply`，或者要抛出的 `ModelError`。
每次调用按顺序取下一步，并记下收到了什么。测试因此既能查程序怎么用回复，也能查它问了什么。
剧本用完还调用，就抛 `ScriptExhaustedError`，意思是测试预期的调用比程序实际做的少。
带图片和带工具的调用，取的也是同一份剧本的下一步。形状不对时先拒绝，不取步。
它不联网、不读设置，从不等待。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ledger_hand.llm.request_body import check_call, check_pictures, check_tools
from ledger_hand.ports import (
    ChatItem,
    FinishReason,
    JsonSchema,
    Message,
    ModelError,
    ModelParameters,
    ModelReply,
    Picture,
    ReplyRecord,
    ToolReply,
    ToolSpec,
)

SCRIPTED_MODEL_NAME = "scripted"

type Step = str | ModelReply | ModelError | ToolReply


@dataclass(frozen=True)
class RecordedCall:
    """这个类记下对假模型的一次调用发来了什么。"""

    messages: tuple[Message, ...]
    reply_schema: JsonSchema | None
    parameters: ModelParameters | None
    # 带图片的调用发来的图片；别的调用没有。
    pictures: tuple[Picture, ...] = ()
    # 带工具的调用发来的对话和工具；别的调用没有。
    items: tuple[ChatItem, ...] = ()
    tools: tuple[ToolSpec, ...] = ()


class ScriptExhaustedError(AssertionError):
    """这个错误表示：被测的程序调用模型的次数，比剧本的步数多。"""


class ScriptedModel:
    """这个类是照剧本一步步回答的假模型，每次调用取一步。"""

    def __init__(self, steps: Iterable[Step]) -> None:
        self._steps = list(steps)
        for step in self._steps:
            if not isinstance(step, str | ModelReply | ModelError | ToolReply):
                raise TypeError(f"a script step is text, a reply or an error, not {step!r}")
        self.calls: list[RecordedCall] = []

    @property
    def steps_left(self) -> int:
        """这个属性返回剧本还剩几步没用。"""
        return len(self._steps) - len(self.calls)

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法取剧本的下一步当回复，并记下这次调用；那一步是错误就抛出它。"""
        if self.steps_left == 0:
            raise ScriptExhaustedError(
                f"the script is used up: it has {len(self._steps)} step(s) and "
                f"call {len(self.calls) + 1} asked for another"
            )
        step = self._steps[len(self.calls)]
        self.calls.append(RecordedCall(tuple(messages), reply_schema, parameters))
        if isinstance(step, ModelError):
            raise step
        if isinstance(step, ModelReply):
            return step
        return ModelReply(text=step, record=_record())

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法回答带图片的调用，取下一步，并记下图片。

        没有图片，或最后一条消息不是用户发的，就先拒绝，不取步。
        """
        check_call(messages, None, parameters or _ANY_PARAMETERS)
        check_pictures(messages, pictures)
        if self.steps_left == 0:
            raise ScriptExhaustedError(
                f"the script is used up: it has {len(self._steps)} step(s) and "
                f"call {len(self.calls) + 1}, with pictures, asked for another"
            )
        step = self._steps[len(self.calls)]
        self.calls.append(RecordedCall(tuple(messages), None, parameters, tuple(pictures)))
        if isinstance(step, ModelError):
            raise step
        if isinstance(step, ModelReply):
            return step
        return ModelReply(text=step, record=_record())

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        """这个方法回答带工具的调用，取下一步，并记下对话和工具。

        那一步若是纯文字或完整回复，回复里不带工具调用；形状不对先拒绝。
        """
        check_tools(items, tools, parameters or _ANY_PARAMETERS)
        if self.steps_left == 0:
            raise ScriptExhaustedError(
                f"the script is used up: it has {len(self._steps)} step(s) and "
                f"call {len(self.calls) + 1}, with tools, asked for another"
            )
        step = self._steps[len(self.calls)]
        self.calls.append(
            RecordedCall((), None, parameters, items=tuple(items), tools=tuple(tools))
        )
        if isinstance(step, ModelError):
            raise step
        if isinstance(step, ToolReply):
            return step
        text = step.text if isinstance(step, ModelReply) else step
        return ToolReply(text=text, calls=(), record=_record())


# 没带参数的调用用它顶替参数，只为让形状检查能跑。
_ANY_PARAMETERS = ModelParameters(
    temperature=0.0, top_p=1.0, max_reply_tokens=1, context_tokens=1, timeout_seconds=1.0
)


def scripted_record() -> ReplyRecord:
    """这个函数造出每条剧本回复都带的那份记录：模型名是 `scripted`，用时 0，没有 token 数。"""
    return _record()


def _record() -> ReplyRecord:
    return ReplyRecord(
        model=SCRIPTED_MODEL_NAME,
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.STOPPED,
    )
