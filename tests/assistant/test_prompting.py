"""这个文件测助手的系统提示词：现在的时刻和时区填进去了，几条规矩也写在里面。

时刻按时区写，带星期几，精确到分。
提示词里写着程序要求模型守的规矩。
只靠工具回答，不下单，不预测涨跌，不给建议，还没成交的单不算买卖。
问账本的事要用读工具，改或删买卖前先查到它，参数要照抄，用用户的语言回答。
它存在是为了防改提示词时，悄悄丢了某条规矩。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from ledger_hand.assistant.prompting import AssistantPrompt, system_message
from ledger_hand.assistant.prompts.assistant_first import ASSISTANT_FIRST
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import Role


def test_the_moment_is_written_in_the_zone_with_its_weekday() -> None:
    """现在的时刻是 UTC 时间，写进提示词时换成布达佩斯时区，带星期几。

    写成「2026-11-24 (Tuesday) 23:55, time zone Europe/Budapest」。
    """
    message = system_message(ASSISTANT_FIRST, INVENTED_NOW.astimezone(timezone.utc), INVENTED_ZONE)

    assert message.role is Role.SYSTEM
    assert "2026-11-24 (Tuesday) 23:55, time zone Europe/Budapest" in message.content


@pytest.mark.parametrize(
    "rule",
    [
        "only through the tools",
        "never place, buy or sell",
        "never say whether a price will rise or fall",
        "never advise",
        "still waiting to be filled is not a trade",
        "Never answer from memory",
        "first call list_trades",
        "copying the user's own words exactly",
        "Never convert a time into a date",
        "Reply in the user's language",
    ],
)
def test_the_first_version_says_each_rule(rule: str) -> None:
    """第一版提示词里，这 10 句规矩的原话都在，例如「never advise」。"""
    assert rule in ASSISTANT_FIRST.words


def test_a_moment_without_an_offset_is_refused() -> None:
    """现在的时刻不带时区偏移（`datetime` 没有时区信息）时，拒绝填进提示词，抛 `ValueError`。"""
    with pytest.raises(ValueError):
        system_message(ASSISTANT_FIRST, datetime(2026, 11, 24, 23, 55), INVENTED_ZONE)


def test_a_version_holds_each_mark_once() -> None:
    """提示词的文字里，时刻和时区两个记号没有各出现一次，就建不出来，抛 `ValueError`。

    这里的文字一个记号都没有。
    """
    with pytest.raises(ValueError):
        AssistantPrompt(name="broken", words="no marks")
