"""这个文件造一个按调用种类分开回答的假模型，给别处的测试用，假装成模型接口。

记账流程向模型要五样东西。判断一段话、抽取、写追问、读回答、从资产表里挑资产。
假模型靠调用发来的 JSON 格式分清是哪一样。每一样各有自己的剧本，按顺序取回复。
这样测试不必知道各种调用怎么穿插。哪一样的剧本用完了，测试就失败。
两样例外：追问和挑资产没剧本时，当成模型连不上。程序改用自己的句子，或让买卖照常往下走。
带图片的调用（读截图）不发格式，取 `pictures` 这份；带工具的调用取 `tools` 这份。
这两份用完再调用，测试失败。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from ledger_hand.asking.question_text import QUESTION_TABLE
from ledger_hand.extraction.answer_table import ANSWER_TABLE
from ledger_hand.extraction.asset_picking import PICK_TABLE
from ledger_hand.extraction.reply_table import REPLY_TABLE
from ledger_hand.extraction.screen_table import SCREEN_TABLE
from ledger_hand.ports import (
    ChatItem,
    JsonSchema,
    Message,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelReply,
    Picture,
    ToolReply,
    ToolSpec,
)
from tests.fakes.scripted_model import ScriptedModel, Step


class RoutedModel:
    """这个类是按调用种类分开回答的假模型：每一种调用各配一个照剧本回答的假模型。"""

    def __init__(
        self,
        *,
        screen: Iterable[Step] = (),
        extraction: Iterable[Step] = (),
        questions: Iterable[Step] = (),
        answers: Iterable[Step] = (),
        pictures: Iterable[Step] = (),
        tools: Iterable[Step] = (),
        picks: Iterable[Step] = (),
    ) -> None:
        self.screen = ScriptedModel(screen)
        self.extraction = ScriptedModel(extraction)
        self.questions = ScriptedModel(questions)
        self.answers = ScriptedModel(answers)
        self.pictures = ScriptedModel(pictures)
        self.tools = ScriptedModel(tools)
        self.picks = ScriptedModel(picks)
        # 每一次写追问的尝试用的参数，不管有没有剧本都记下。
        self.question_parameters: list[ModelParameters | None] = []

    def chat(
        self,
        messages: Sequence[Message],
        *,
        reply_schema: JsonSchema | None = None,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法按 `reply_schema` 认出调用的种类，从那一种的剧本取回复。

        格式不认识就当场报错；追问和挑资产的剧本用完时，抛「连不上」。
        """
        routes = {
            id(SCREEN_TABLE): self.screen,
            id(REPLY_TABLE): self.extraction,
            id(QUESTION_TABLE): self.questions,
            id(ANSWER_TABLE): self.answers,
            id(PICK_TABLE): self.picks,
        }
        scripted = routes.get(id(reply_schema))
        if scripted is None:
            raise AssertionError(f"a call with an unknown schema: {reply_schema!r}")
        if scripted is self.questions:
            self.question_parameters.append(parameters)
            if scripted.steps_left == 0:
                raise ModelError(ModelErrorKind.UNREACHABLE, "no question is scripted")
        if scripted is self.picks and scripted.steps_left == 0:
            raise ModelError(ModelErrorKind.UNREACHABLE, "no pick is scripted")
        return scripted.chat(messages, reply_schema=reply_schema, parameters=parameters)

    def chat_with_pictures(
        self,
        messages: Sequence[Message],
        pictures: Sequence[Picture],
        *,
        parameters: ModelParameters | None = None,
    ) -> ModelReply:
        """这个方法回答带图片的调用，回复取自 `pictures` 那份剧本。"""
        return self.pictures.chat_with_pictures(messages, pictures, parameters=parameters)

    def chat_with_tools(
        self,
        items: Sequence[ChatItem],
        tools: Sequence[ToolSpec],
        *,
        parameters: ModelParameters | None = None,
    ) -> ToolReply:
        """这个方法回答带工具的调用，回复取自 `tools` 那份剧本。"""
        return self.tools.chat_with_tools(items, tools, parameters=parameters)
