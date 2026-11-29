"""这个文件管一件事：助手系统提示词的一个版本是什么，和它写出的那条系统消息。

AssistantPrompt 是一个名字加提示词的字，字里有两个记号，
程序在那里放进当前时刻和时区（NOW_MARK、ZONE_MARK）。
system_message 把它们填上：时刻按时区写，带星期几，精确到分钟。
这样模型读「今天」「昨天」，是站在用户的位置上读的。
程序也从不要求模型自己把它们换成日期。

这个文件不管提示词的字写什么，各版本在 prompts/ 里。
没有特别的决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from ledger_hand.ports import Message, Role

NOW_MARK = "<now>"
ZONE_MARK = "<zone>"


@dataclass(frozen=True, kw_only=True)
class AssistantPrompt:
    """系统提示词的一个版本：名字和它的字；字里每个记号都要正好出现一次。"""

    name: str
    words: str

    def __post_init__(self) -> None:
        for mark in (NOW_MARK, ZONE_MARK):
            if self.words.count(mark) != 1:
                raise ValueError(f"a prompt holds {mark} exactly once")


def system_message(prompt: AssistantPrompt, now: datetime, zone: str) -> Message:
    """这个函数写出 prompt 在 zone 时区、now 这一刻的系统消息。

    举例：now 是 2026-11-27 的 UTC 时间 02:30，zone 是 "Asia/Shanghai"
    → 消息里写 "2026-11-27 (Friday) 10:30"。

    什么时候出错：now 不带时区偏移，抛 ValueError。
    """
    if now.utcoffset() is None:
        raise ValueError("the current moment must carry an offset")
    local = now.astimezone(ZoneInfo(zone))
    written = local.strftime("%Y-%m-%d (%A) %H:%M")
    return Message(Role.SYSTEM, prompt.words.replace(NOW_MARK, written).replace(ZONE_MARK, zone))
