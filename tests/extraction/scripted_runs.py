"""这个文件是抽取测试共用的帮手。
它给出编出来的「现在」和时区，以及造回复、跑抽取的几个函数。
它存在是为了让各个抽取测试用同一个「现在」，不用各写一遍。
这里没有一处连真的模型，跑抽取用的都是假模型。
这个文件里有 `ZONE`、`NOW`、`row`、`table` 和 `run`。
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from ledger_hand.extraction.extractor import Extraction, extract
from ledger_hand.extraction.reply_table import Field
from tests.fakes.scripted_model import ScriptedModel, Step

ZONE = "Europe/Budapest"
# 编的一个晚上：「今天下午」和「9:40」都已经过去了。
NOW = datetime(2026, 10, 5, 22, 0, tzinfo=ZoneInfo(ZONE))


def row(**cells: str) -> dict[str, str]:
    """这个函数造表里的一整行：每个字段都有，没给的是空串。
    字段名不在表里时报错。
    """
    unknown = set(cells) - {field.value for field in Field}
    assert not unknown, unknown
    return {field.value: cells.get(field.value, "") for field in Field}


def table(*rows: object) -> str:
    """这个函数造一条模型回复的文字，里面放这些行。"""
    return json.dumps({"trades": list(rows)}, ensure_ascii=False)


def run(passage: str, *steps: Step, **options: object) -> tuple[Extraction, ScriptedModel]:
    """这个函数用会依次给出 `steps` 的假模型，对 `passage` 跑一遍抽取。
    交回抽取结果和那个假模型。
    """
    model = ScriptedModel(steps)
    settings: dict[str, object] = {"now": NOW, "zone": ZONE, **options}
    return extract(passage, model, **settings), model  # type: ignore[arg-type]
