"""这个文件测追问的句子是怎么写出来的，这里用照剧本回答的假模型扮演记账员。

问什么、前面的标签，都由程序定。
模型写的句子要同时满足两条才用。一是朴素的单个问句，二是没带进已知信息以外的东西。
它存在是为了防模型乱问、多问，或编出用户没说过的数。
这里的已知信息和模型回复都是编的。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from ledger_hand.asking.prompts.bookkeeper import BOOKKEEPER_PROMPT
from ledger_hand.asking.question_text import (
    MAX_SENTENCE_LENGTH,
    QUESTION_TABLE,
    Fallback,
    QuestionFacts,
    Writer,
    WrittenQuestion,
    facts_text,
    label_of,
    write_question,
)
from ledger_hand.asking.templates import template_sentence
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.followup import (
    FOLLOW_UP_ORDER,
    AskCell,
    AskWhichCell,
    CannotRecord,
    Cell,
    ConfirmCoin,
    next_follow_up,
)
from ledger_hand.core.trade import Side, TradeDraft
from ledger_hand.core.validation import DraftProblems, Missing, Violation
from ledger_hand.ports import (
    FinishReason,
    ModelError,
    ModelErrorKind,
    ModelParameters,
    ModelReply,
    ReplyRecord,
    Role,
)
from tests.fakes.scripted_model import ScriptedModel

PRICE_FACTS = QuestionFacts(
    trade=2,
    trades=3,
    asked=AskCell(Cell.PRICE, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL),
    known=(("side", "buy"), ("coin", "ETH"), ("quantity", "2")),
    quoted="0.0062 BTC 一个",
    notes=("Only trades priced in USDT are recorded.",),
)


def said(question: str) -> str:
    """这个函数把一句追问包成模型回复的文字：一个只含 `question` 的 JSON。"""
    return json.dumps({"question": question}, ensure_ascii=False)


def written(facts: QuestionFacts, *steps: str | ModelReply | ModelError) -> WrittenQuestion:
    """这个函数让假模型按 `steps` 依次回答，写出追问，并确认剧本一步不剩。"""
    model = ScriptedModel(steps)
    result = write_question(facts, model, BUILT_IN_TABLE)
    assert model.steps_left == 0
    return result


def test_the_model_s_question_is_used_behind_the_program_s_label() -> None:
    """模型写了一句合格的问句，就用它，前面配程序定的标签「[Trade 2 of 3: price]」。"""
    result = written(PRICE_FACTS, said("What was the price of one ETH, in USDT?"))

    assert result.writer is Writer.MODEL
    assert result.fallback is None
    assert result.label == "[Trade 2 of 3: price]"
    assert result.sentence == "What was the price of one ETH, in USDT?"
    assert result.text == "[Trade 2 of 3: price] What was the price of one ETH, in USDT?"


def test_the_model_is_given_the_persona_and_only_the_facts() -> None:
    """程序只给模型两条消息：记账员的角色设定，和已知信息。

    回复格式和调用参数也原样传过去。
    """
    parameters = ModelParameters(
        temperature=0.7, top_p=1.0, max_reply_tokens=64, context_tokens=2048, timeout_seconds=9.0
    )
    model = ScriptedModel([said("What was the price?")])

    write_question(PRICE_FACTS, model, BUILT_IN_TABLE, parameters=parameters)

    (call,) = model.calls
    assert [(m.role, m.content) for m in call.messages] == [
        (Role.SYSTEM, BOOKKEEPER_PROMPT.instructions),
        (Role.USER, facts_text(PRICE_FACTS)),
    ]
    assert call.reply_schema == QUESTION_TABLE
    assert call.parameters == parameters
    assert BOOKKEEPER_PROMPT.instructions.startswith("You are a meticulous bookkeeper")


def test_the_facts_are_given_one_per_line() -> None:
    """已知信息一项一行：第几笔、问什么、为什么问、已填的栏、原话、提醒。"""
    assert facts_text(PRICE_FACTS).splitlines() == [
        "Trade: 2 of 3",
        "Ask for: the price",
        "Why: one more of quantity, price and total",
        "Known: side: buy; coin: ETH; quantity: 2",
        "The passage says: '0.0062 BTC 一个'",
        "Note: Only trades priced in USDT are recorded.",
    ]


def _cut_off() -> ModelReply:
    """这个函数造一条被长度上限截断的模型回复（回复本身是合格的 JSON）。"""
    record = ReplyRecord(
        model="scripted",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.LENGTH_LIMIT,
    )
    return ModelReply(text=said("What was the price?"), record=record)


@pytest.mark.parametrize(
    ("step", "fallback"),
    [
        (ModelError(ModelErrorKind.UNREACHABLE, "invented"), Fallback.MODEL_FAILED),
        (ModelError(ModelErrorKind.TIMED_OUT, "invented"), Fallback.MODEL_FAILED),
        ("What was the price?", Fallback.REPLY_UNREADABLE),
        ('{"text": "What was the price?"}', Fallback.REPLY_UNREADABLE),
        (_cut_off(), Fallback.REPLY_UNREADABLE),
        (said(""), Fallback.NOT_ONE_QUESTION),
        (said("What was the price?\n\nAnd the fee?"), Fallback.NOT_ONE_QUESTION),
        (said("What was the price.\nThank you!"), Fallback.NOT_ONE_QUESTION),
        (said("Tell me the price."), Fallback.NOT_ONE_QUESTION),
        (said("What was the price? And the time?"), Fallback.NOT_ONE_QUESTION),
        (said("What " + "very " * 60 + "price?"), Fallback.NOT_ONE_QUESTION),
        (said("Was the price 94900 USDT?"), Fallback.ADDS_FACTS),
        (said("What was the price of one SOL?"), Fallback.ADDS_FACTS),
        (said("你买的价格是多少?"), Fallback.ADDS_FACTS),
    ],
)
def test_the_program_s_sentence_stands_in_whenever_the_model_s_will_not_do(
    step: str | ModelReply | ModelError, fallback: Fallback
) -> None:
    """模型的句子不能用时，换成程序自己的句子，标签不变，并记下原因。
    14 种：连不上或超时 2；回复格式不对或被截断 3；不是单个问句 6；带进已知信息以外的东西 3。
    """
    result = written(PRICE_FACTS, step)

    assert result.writer is Writer.PROGRAM
    assert result.fallback is fallback
    assert result.sentence == template_sentence(PRICE_FACTS.asked, None)
    assert result.label == "[Trade 2 of 3: price]"


def test_quoting_the_passage_s_own_words_and_the_known_values_is_allowed() -> None:
    """句子里原样引用用户那句话里的词，和已填的币，不算带进新东西，仍用模型的句子。"""
    sentence = "The passage says '0.0062 BTC 一个' for the ETH: what was its price in USDT?"

    assert written(PRICE_FACTS, said(sentence)).writer is Writer.MODEL


def test_the_longest_sentence_allowed() -> None:
    """句子恰好是长度上限时，用模型的；再多一个字，就换成程序的句子。"""
    sentence = "W" + "h" * (MAX_SENTENCE_LENGTH - 2) + "?"

    assert written(PRICE_FACTS, said(sentence)).writer is Writer.MODEL
    assert written(PRICE_FACTS, said("W" + sentence)).writer is Writer.PROGRAM


# --- 每种追问都有程序自己的句子和标签 --------------------


def every_follow_up() -> list[AskCell | ConfirmCoin | AskWhichCell]:
    """这个函数把追问顺序表里的每一项问题各造一份，不能追问的（`CannotRecord`）不要。"""
    draft = TradeDraft(side=Side.BUY, quantity=Decimal("1"), price=Decimal("2"))
    asked: list[AskCell | ConfirmCoin | AskWhichCell] = []
    for problem, _ in FOLLOW_UP_ORDER:
        problems = DraftProblems(
            missing=(problem,) if isinstance(problem, Missing) else (),
            violations=(problem,) if isinstance(problem, Violation) else (),
        )
        follow_up = next_follow_up(draft, problems)
        if not isinstance(follow_up, CannotRecord):
            asked.append(follow_up)
    return asked


@pytest.mark.parametrize("asked", every_follow_up(), ids=lambda asked: asked.because.name)
def test_every_question_has_one_plain_sentence_of_the_program_s_own(
    asked: AskCell | ConfirmCoin | AskWhichCell,
) -> None:
    """程序对每种追问都有自己的句子：以问号结尾，只有一行、一个问号，不超过长度上限。"""
    sentence = template_sentence(asked, "PIKA")

    assert sentence.endswith("?")
    assert "\n" not in sentence
    assert sentence.count("?") == 1
    assert len(sentence) <= MAX_SENTENCE_LENGTH


@pytest.mark.parametrize(
    ("asked", "word", "label"),
    [
        (AskCell(Cell.FEE, Missing.FEE), None, "[Trade 1 of 1: fee]"),
        (
            ConfirmCoin(Cell.COIN, Missing.COIN_CONFIRMATION),
            "PIKA",
            "[Trade 1 of 1: is 'PIKA' a coin?]",
        ),
        (
            AskWhichCell((Cell.QUANTITY, Cell.PRICE, Cell.TOTAL), Violation.AMOUNTS_DISAGREE),
            None,
            "[Trade 1 of 1: quantity or price or total]",
        ),
    ],
)
def test_the_label_names_the_trade_and_what_is_asked(
    asked: AskCell | ConfirmCoin | AskWhichCell, word: str | None, label: str
) -> None:
    """标签写明第几笔、问什么。

    三种各举一例：问手续费；确认 PIKA 是不是币；数量、成交价、成交金额三选一。
    """
    assert label_of(QuestionFacts(trade=1, trades=1, asked=asked, word=word)) == label
