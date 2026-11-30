"""这个文件测「抽取之前先判断这段话」这一步，假模型照剧本回复。
模型只说这段话讲了哪几类事，下一步做什么由程序定。
它存在是为了防三种错。
一是把账本不记的事（杠杆、挂单等）放过去，二是把现货买卖拦下。
三是模型的回复读不出时，程序替它决定。
原话和回复都是编的。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.extraction.extractor import DEFAULT_ASKS_AGAIN, PassageProblem, PassageRefused
from ledger_hand.extraction.prompts.screen import SCREEN_PROMPT
from ledger_hand.extraction.screen_table import SCREEN_TABLE, Kind, ScreenProblem
from ledger_hand.extraction.screening import (
    REASONS,
    Decision,
    Report,
    Screened,
    ScreenFailed,
    ScreenUnreadable,
    screen,
)
from ledger_hand.ports import ModelError, ModelErrorKind, ModelParameters, Role
from tests.fakes.scripted_model import ScriptedModel

LEVERAGE = "前天用 5 倍杠杆开多 SOL，开仓 150"
MIXED = "早上买了 0.3 ETH，价格 3,050；打算周末再卖掉"


def reports(*items: tuple[str, str]) -> str:
    """这个函数把若干条（类别，依据）装成模型会回的判断清单文字。"""
    return json.dumps(
        {"reports": [{"kind": kind, "evidence": evidence} for kind, evidence in items]},
        ensure_ascii=False,
    )


def screened(passage: str, *steps: str | ModelError) -> tuple[object, ScriptedModel]:
    """这个函数让假模型按 `steps` 回复，判断 `passage`，交回结果和用过的假模型。"""
    model = ScriptedModel(steps)
    return screen(passage, model), model


def test_only_a_kind_not_recorded_stops_the_passage_with_its_words() -> None:
    """只报了账本不记的事（杠杆开多）时，停下，不抽取，只问模型一次。
    结果里带着那条依据原话「5 倍杠杆开多」。
    """
    result, model = screened(LEVERAGE, reports(("futures_or_leverage", "5 倍杠杆开多")))

    assert result == Screened(
        Decision.STOP,
        (Report(Kind.FUTURES_OR_LEVERAGE, "5 倍杠杆开多"),),
        result.calls,  # type: ignore[union-attr]
    )
    assert len(model.calls) == 1


def test_a_filled_spot_trade_goes_on_and_hands_on_the_rest() -> None:
    """报了已成交的现货买卖时，接着抽取。
    同时报的「计划」当作提醒带过去，放在 `set_aside` 里。
    """
    result, _ = screened(
        MIXED, reports(("spot_trade", "早上买了 0.3 ETH"), ("plan", "打算周末再卖掉"))
    )

    assert isinstance(result, Screened)
    assert result.decision is Decision.EXTRACT
    assert result.set_aside == (Report(Kind.PLAN, "打算周末再卖掉"),)


def test_nothing_reported_is_no_trade() -> None:
    """一条判断都没有时，结论是「没有买卖」，不抽取。
    原话是「今天行情真无聊」。
    """
    result, _ = screened("今天行情真无聊", reports())

    assert isinstance(result, Screened)
    assert result.decision is Decision.NO_TRADE
    assert result.reports == ()


def test_evidence_that_is_not_a_piece_of_the_passage_is_dropped_and_the_kind_kept() -> None:
    """模型写的依据不是原话的一部分时，依据丢掉，类别留着。
    原话是杠杆开多，模型抄成英文「opened a 5x long」，结果仍是停下，依据为空。
    """
    result, _ = screened(LEVERAGE, reports(("futures_or_leverage", "opened a 5x long")))

    assert isinstance(result, Screened)
    assert result.decision is Decision.STOP
    assert result.reports == (Report(Kind.FUTURES_OR_LEVERAGE, None),)


def test_evidence_is_given_in_the_passage_s_own_writing() -> None:
    """依据交回的是原话自己的写法：原话写全角「５倍」，交回的也是全角。"""
    result, _ = screened("用５倍杠杆开多 SOL", reports(("futures_or_leverage", "用5倍杠杆开多")))

    assert isinstance(result, Screened)
    assert result.reports == (Report(Kind.FUTURES_OR_LEVERAGE, "用５倍杠杆开多"),)


def test_the_same_report_twice_is_kept_once() -> None:
    """模型把同一条判断写了两遍，只留一条。"""
    result, _ = screened(
        LEVERAGE,
        reports(("futures_or_leverage", "5 倍杠杆"), ("futures_or_leverage", "5 倍杠杆")),
    )

    assert isinstance(result, Screened)
    assert result.reports == (Report(Kind.FUTURES_OR_LEVERAGE, "5 倍杠杆"),)


def test_a_spot_trade_beside_a_kind_not_recorded_is_never_stopped_nor_hidden() -> None:
    """现货买卖和杠杆一起报时，不停下，接着抽取。
    杠杆那一条放在 `set_aside` 里带过去，不藏起来。
    """
    result, _ = screened(LEVERAGE, reports(("spot_trade", ""), ("futures_or_leverage", "")))

    assert isinstance(result, Screened)
    assert result.decision is Decision.EXTRACT
    assert result.set_aside == (Report(Kind.FUTURES_OR_LEVERAGE, None),)


def test_the_model_is_asked_with_the_prompt_the_passage_and_the_list() -> None:
    """问模型时发两条消息：系统消息是判断用提示词的说明，用户消息是原话。
    回复格式是判断清单表，传进去的参数原样带上。
    """
    parameters = ModelParameters(
        temperature=0.0, top_p=1.0, max_reply_tokens=10, context_tokens=100, timeout_seconds=5.0
    )
    model = ScriptedModel([reports()])

    screen(MIXED, model, parameters=parameters)

    (call,) = model.calls
    assert [(message.role, message.content) for message in call.messages] == [
        (Role.SYSTEM, SCREEN_PROMPT.instructions),
        (Role.USER, MIXED),
    ]
    assert call.reply_schema == SCREEN_TABLE
    assert call.parameters == parameters


def test_an_unreadable_reply_is_asked_again_once_with_what_was_wrong() -> None:
    """第一次回复读不出时，再问一次，并告诉模型上次错在哪（不是 JSON）。
    第二次读得出，就用第二次。默认只重问一次。
    """
    result, model = screened(MIXED, "not json", reports(("spot_trade", "早上买了 0.3 ETH")))

    assert isinstance(result, Screened)
    assert len(model.calls) == 2
    assert ScreenProblem.NOT_JSON.value in model.calls[1].messages[-1].content
    assert DEFAULT_ASKS_AGAIN == 1


def test_replies_that_stay_unreadable_decide_nothing() -> None:
    """两次回复都读不出时，什么也不决定。
    结果带着两次的原因：不是 JSON，类别不在表里。一共问了两次。
    """
    result, model = screened(MIXED, "not json", '{"reports": [{"kind": "swap"}]}')

    assert result == ScreenUnreadable(
        (ScreenProblem.NOT_JSON, ScreenProblem.KIND_NOT_ALLOWED),
        result.calls,  # type: ignore[union-attr]
    )
    assert len(model.calls) == 2


def test_a_model_error_is_handed_back_as_raised_and_decides_nothing() -> None:
    """模型接口出错（超时）时，错误原样交回，什么也不决定。"""
    error = ModelError(ModelErrorKind.TIMED_OUT, "invented")

    result, _ = screened(MIXED, error)

    assert isinstance(result, ScreenFailed)
    assert result.error is error


@pytest.mark.parametrize(
    ("passage", "problem"),
    [
        ("", PassageProblem.EMPTY),
        ("  \n ", PassageProblem.EMPTY),
        ("\ud800", PassageProblem.NOT_VALID_TEXT),
    ],
)
def test_a_passage_that_cannot_be_sent_is_never_sent(passage: str, problem: PassageProblem) -> None:
    """原话是空的、只有空白、或带落单的半个字符编码时，不发给模型。
    三组，结果是原话被拒，一次也没问模型。
    """
    result, model = screened(passage)

    assert result == PassageRefused(problem)
    assert model.calls == []


def test_every_kind_not_recorded_has_a_reason() -> None:
    """账本不记的每一类，都有一句写给用户看的原因。"""
    assert set(REASONS) == set(Kind) - {Kind.SPOT_TRADE}
