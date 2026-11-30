"""这个文件测「读模型对一段话的判断清单」。
模型回的是一个清单，每条是一个类别，外加从原话抄来的一小段依据。
回复形状完全对才读，不对就读不出，并说明差在哪一条。
它存在是为了防两种错：把形状不对的回复硬读成判断，或形状对的反而读不出。
回复都是编的。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.extraction.screen_table import (
    MAX_REPORTS,
    MAX_SCREEN_REPLY_CHARACTERS,
    NOT_TO_RECORD,
    SCREEN_TABLE,
    Kind,
    ScreenProblem,
    ScreenReplyUnreadable,
    ScreenReport,
    read_screen_reply,
)
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord


def reply(text: str, finish: FinishReason = FinishReason.STOPPED) -> ModelReply:
    """这个函数造一条假的模型回复，`text` 是回复的文字，`finish` 是结束原因。"""
    record = ReplyRecord(
        model="scripted", elapsed_seconds=0.0, prompt_tokens=None, reply_tokens=None, finish=finish
    )
    return ModelReply(text=text, record=record)


def test_the_kinds_and_the_ones_not_recorded() -> None:
    """类别共五种：现货买卖、合约或杠杆、币换币、挂单、计划，值依次写在测试里。
    账本不记的是现货买卖以外的四种。
    """
    assert [kind.value for kind in Kind] == [
        "spot_trade",
        "futures_or_leverage",
        "coin_for_coin",
        "open_order",
        "plan",
    ]
    assert frozenset(Kind) - {Kind.SPOT_TRADE} == NOT_TO_RECORD


def test_the_schema_lists_every_kind_and_asks_for_kind_and_evidence() -> None:
    """回复表里列着全部五种类别，每条必须写类别和依据两栏。"""
    item = SCREEN_TABLE["properties"]["reports"]["items"]  # type: ignore[index]

    assert item["properties"]["kind"]["enum"] == [kind.value for kind in Kind]
    assert item["required"] == ["kind", "evidence"]


def test_a_list_of_reports_is_read_in_order() -> None:
    """判断清单按先后读出：现货买卖在前，计划在后。
    条目里多出的键和最外层多出的键都不理。
    """
    text = json.dumps(
        {
            "reports": [
                {"kind": "spot_trade", "evidence": "买了 1 ETH"},
                {"kind": "plan", "evidence": "明天再说", "extra": 1},
            ],
            "note": "ignored",
        },
        ensure_ascii=False,
    )

    assert read_screen_reply(reply(text)) == (
        ScreenReport(Kind.SPOT_TRADE, "买了 1 ETH"),
        ScreenReport(Kind.PLAN, "明天再说"),
    )


def test_an_empty_list_and_a_missing_evidence_are_read() -> None:
    """空清单读成没有判断。
    一条只写了类别、没写依据时，也读得出，依据当成空。
    """
    assert read_screen_reply(reply('{"reports": []}')) == ()
    assert read_screen_reply(reply('{"reports": [{"kind": "plan"}]}')) == (
        ScreenReport(Kind.PLAN, ""),
    )


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("not json", ScreenProblem.NOT_JSON),
        ('{"reports": [], "reports": []}', ScreenProblem.REPEATED_KEY),
        (
            '{"reports": [{"kind": "plan", "kind": "plan", "evidence": ""}]}',
            ScreenProblem.REPEATED_KEY,
        ),
        ('{"reports": NaN}', ScreenProblem.NOT_JSON),
        ("[]", ScreenProblem.NO_REPORTS_LIST),
        ('{"trades": []}', ScreenProblem.NO_REPORTS_LIST),
        ('{"reports": {}}', ScreenProblem.NO_REPORTS_LIST),
        ('{"reports": ["plan"]}', ScreenProblem.REPORT_NOT_AN_OBJECT),
        ('{"reports": [{"kind": "swap", "evidence": ""}]}', ScreenProblem.KIND_NOT_ALLOWED),
        ('{"reports": [{"kind": 3, "evidence": ""}]}', ScreenProblem.KIND_NOT_ALLOWED),
        ('{"reports": [{"evidence": "x"}]}', ScreenProblem.KIND_NOT_ALLOWED),
        ('{"reports": [{"kind": "plan", "evidence": 1}]}', ScreenProblem.EVIDENCE_NOT_TEXT),
        ('{"reports": [{"kind": "plan", "evidence": "\\ud800"}]}', ScreenProblem.EVIDENCE_NOT_TEXT),
        # 给它起个短名字：这段文字太长，不适合当测试名。
        pytest.param("[" * 100_000, ScreenProblem.NOT_JSON, id="deep-brackets"),
    ],
)
def test_a_reply_that_misses_the_shape_is_unreadable(text: str, problem: ScreenProblem) -> None:
    """形状不对的回复读不出，并说明差在哪一条，十四组。
    例如不是 JSON、键写了两遍、没有 `reports` 列表、条目不是对象。
    类别不在表里、依据不是文字、落单的半个字符编码，还有 10 万层方括号。
    """
    assert read_screen_reply(reply(text)) == ScreenReplyUnreadable(problem)


def test_a_reply_cut_off_or_too_long_is_unreadable() -> None:
    """回复因撞到长度上限而停时，读不出，原因是「被截断」。
    回复字数超过 `MAX_SCREEN_REPLY_CHARACTERS` 时，读不出，原因是「太长」。
    """
    assert read_screen_reply(reply('{"reports": []}', FinishReason.LENGTH_LIMIT)) == (
        ScreenReplyUnreadable(ScreenProblem.CUT_OFF)
    )
    too_long = '{"reports": []}' + " " * MAX_SCREEN_REPLY_CHARACTERS
    assert read_screen_reply(reply(too_long)) == ScreenReplyUnreadable(ScreenProblem.TOO_LONG)


def test_too_many_reports_is_unreadable() -> None:
    """清单条数超过 `MAX_REPORTS` 一条时，读不出，原因是「条数太多」。"""
    many = {"reports": [{"kind": "plan", "evidence": ""}] * (MAX_REPORTS + 1)}

    assert read_screen_reply(reply(json.dumps(many))) == ScreenReplyUnreadable(
        ScreenProblem.TOO_MANY_REPORTS
    )
