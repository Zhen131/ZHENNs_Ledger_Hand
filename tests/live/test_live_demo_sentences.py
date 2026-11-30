"""这个文件是真模型那一档的测试，把 `demo_sentences.json` 里的每条演示句子各说一遍（现有 16 条）。
每条在新聊天里对整个助手说，用带欧元、收牌的演示假账本，「现在」固定为虚构账本的 2026-11-24 23:55。
期望结果和文件里这条的 `expect` 一致；只查程序做了什么，不查模型的措辞，每条都印出过程。
它标了 `live_model`，平时被自动跳过，手动跑真模型那一档才会调本机模型。
手册里列的是同样的句子，由 `test_demo_sentences_readme.py` 守着两边一致。
"""

from __future__ import annotations

import io
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ledger_hand.assistant.lookups import Lookup, header_lines, lookup_lines
from ledger_hand.flows.conversation import AssistantChat, Said, say
from ledger_hand.flows.recording import tuning_from
from ledger_hand.ledger.demo_euro import demo_ledger_with_euro
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.llm.local import connect_local_model
from ledger_hand.settings import load_assistant_steps, load_model_settings
from scripts.try_assistant import show_said

pytestmark = pytest.mark.live_model

SENTENCES_FILE = Path(__file__).with_name("demo_sentences.json")
SENTENCES: list[dict[str, Any]] = json.loads(SENTENCES_FILE.read_text(encoding="utf-8"))[
    "sentences"
]
REMINDER = "Reminder:"


def said_once(words: str) -> Said:
    """这个函数在新聊天里，用真模型和带欧元、收牌的演示假账本，把 `words` 说一遍，并印出过程。"""
    settings = load_model_settings()
    said = say(
        AssistantChat(),
        words,
        model=connect_local_model(settings),
        ledger=demo_ledger_with_euro().taking_cards(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=load_assistant_steps(),
        tuning=tuning_from(settings),
    )
    shown = io.StringIO()
    show_said(words, said, shown)
    print("\n" + shown.getvalue())
    return said


def check_recorded(said: Said, expect: dict[str, Any]) -> None:
    """这个函数核对「记一笔买卖」这一类：送到账本的买卖和文件写的一致。
    核对笔数；每笔核对买卖方向、资产、数量、成交价、成交金额、手续费、计价币、手续费币种、时间、平台。
    文件写了 `cost_rate` 就核对汇率；写了 `marked` 就核对每笔空着的格和每格的标记。"""
    assert said.sent is not None, f"nothing was sent: {said.reply}"
    assert said.recorded is not None
    trades = said.recorded.trades
    assert len(trades) == len(expect["trades"]), f"sent {len(trades)} trade(s)"
    for trade, gold in zip(trades, expect["trades"], strict=True):
        assert trade.side.value == gold["side"]
        assert trade.asset == gold["asset"]
        for part in ("quantity", "price", "total", "fee"):
            assert getattr(trade, part) == amount(gold[part]), part
        assert trade.quote == gold["quote"]
        assert trade.fee_asset == gold["fee_asset"]
        assert trade.occurred == datetime.fromisoformat(gold["occurred"])
        assert trade.platform == gold["platform"]
        if "cost_rate" in gold:
            assert trade.cost_rate == amount(gold["cost_rate"]), "cost_rate"
    if "marked" in expect:
        assert len(said.recorded.marked) == len(expect["marked"])
        for marked, gold_marks in zip(said.recorded.marked, expect["marked"], strict=True):
            empty = sorted(field.value for field in marked.marks.empty)
            assert empty == sorted(gold_marks["empty"]), f"empty: {empty}"
            marks = {mark.field.value: mark.kind.value for mark in marked.marks.marks}
            assert marks == gold_marks["marks"], f"marks: {marks}"


def amount(gold: str | None) -> Decimal | None:
    """这个函数把文件里的一个数字字符串变成数；文件里是 `None`（这格送出时是空的）就还是 `None`。"""
    return None if gold is None else Decimal(gold)


def check_held_back(said: Said, expect: dict[str, Any]) -> None:
    """这个函数核对「拦下」这一类：什么也没送到账本，回话里含文件里 `reply_holds` 写的那段话。"""
    assert said.sent is None, f"something was sent: {said.reply}"
    assert expect["reply_holds"] in said.reply, said.reply


def check_asked(said: Said, expect: dict[str, Any]) -> None:
    """这个函数核对「提问」这一类：最后一张表用的工具和表里的行数。
    文件写了表头的时间、资产、买卖方向就核对表头；写了 `items` 就核对表里列的是哪些东西。"""
    assert said.turn is not None and said.turn.lookups, f"no table: {said.reply}"
    lookup = said.turn.lookups[-1]
    assert lookup.tool.value == expect["tool"]
    header = header_lines(lookup)
    for part in ("time", "asset", "side"):
        if part in expect:
            assert expect[part] in header, f"{expect[part]!r} not in {header}"
    rows = len(lookup_lines(lookup)) - len(header)
    assert rows == expect["rows"], f"{rows} row(s)"
    if "items" in expect:
        assert table_items(lookup) == expect["items"]


def table_items(lookup: Lookup) -> list[str]:
    """这个函数给出表里列的东西。有买卖就列账本编号；没有就列持仓的资产代码，再没有就列资产清单的代码。"""
    if lookup.trades:
        return [trade.id for trade in lookup.trades]
    if lookup.positions:
        return [position.asset for position in lookup.positions]
    return [asset.code for asset in lookup.assets]


def check_edited(said: Said, expect: dict[str, Any]) -> None:
    """这个函数核对「改或删」这一类：送到账本的是改还是删、动的是哪一笔。
    是改的话，再核对改的那一项，改后的值转成文字要和文件写的一致。"""
    sent = said.edit_sent
    assert sent is not None, f"no change or deletion was sent: {said.reply}"
    assert sent.kind.value == expect["edit"]
    assert sent.trade == expect["trade"]
    if expect["edit"] == "change":
        assert said.edited is not None and said.edited.after is not None
        assert str(getattr(said.edited.after, expect["field"])) == expect["value"]


CHECKS = {
    "record": check_recorded,
    "held_back": check_held_back,
    "ask": check_asked,
    "change": check_edited,
}


@pytest.mark.parametrize("sentence", SENTENCES, ids=[s["id"] for s in SENTENCES])
def test_a_sentence_for_a_demo_comes_to_what_the_file_says(sentence: dict[str, Any]) -> None:
    """每条演示句子说一遍，结果按它的 `kind` 走四种核对之一（记账、拦下、提问、改或删）。
    文件写了 `reminder_line` 时，还核对回话里有没有「Reminder:」那一行。"""
    said = said_once(sentence["said"])

    CHECKS[sentence["kind"]](said, sentence["expect"])
    if "reminder_line" in sentence["expect"]:
        assert (REMINDER in said.reply) is sentence["expect"]["reminder_line"], said.reply
