"""这个文件是流程测试共用的帮手：编出来的「现在」和时区，以及几种假模型回复。
还有开始一段话、依次回答追问的两个函数。
`row` 和 `table` 是从抽取测试那边拿来再给出的。
它存在是为了让各个流程测试用同一个「现在」，不用各写一遍。
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from ledger_hand.flows.progress import Progress
from ledger_hand.flows.recording import answer, start
from tests.extraction.scripted_runs import row, table
from tests.fakes.routed_model import RoutedModel

__all__ = ["NOW", "ZONE", "begin", "copied", "row", "screened", "table", "walk", "worded"]

ZONE = "Europe/Budapest"
# 编的一个晚上：「今天下午」和「昨天」都已经过去了。
NOW = datetime(2026, 10, 7, 21, 0, tzinfo=ZoneInfo(ZONE))


def screened(*reports: tuple[str, str]) -> str:
    """这个函数造「判断这段话能不能送」那一步的模型回复。
    里面列出 `reports`，每条是（种类，依据）。
    """
    items = [{"kind": kind, "evidence": evidence} for kind, evidence in reports]
    return json.dumps({"reports": items}, ensure_ascii=False)


def copied(phrase: str) -> str:
    """这个函数造「读回答」那一步的模型回复，回复里抄了 `phrase` 这句话。"""
    return json.dumps({"phrase": phrase}, ensure_ascii=False)


def worded(question: str) -> str:
    """这个函数造「写追问」那一步的模型回复，追问的话是 `question`。"""
    return json.dumps({"question": question}, ensure_ascii=False)


def begin(passage: str, model: RoutedModel) -> Progress:
    """这个函数用编出来的「现在」和时区，对 `passage` 开始一次记账，交回第一步的进度。"""
    return start(passage, model, now=NOW, zone=ZONE)


def walk(progress: Progress, model: RoutedModel, *answers: str) -> list[Progress]:
    """这个函数依次给出每个回答 `answers` 之后的进度，第一个就是传进来的 `progress` 本身。"""
    seen = [progress]
    for given in answers:
        seen.append(answer(seen[-1], given, model))
    return seen
