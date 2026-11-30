"""这个文件测「改买卖、删买卖」的考题集。它查标准答案是否就是谨慎的模型会让程序做出的事。

每句话都配一个假模型，它只做谨慎的模型会做的那一次调用，结果必须都判「对」。
这样还达不到的标准答案，要么是标准答案错了，要么是程序错了。判分本身也单独测。
不调用真模型。
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest

from evals.edit_run import _one, outcome_of
from evals.edit_set import (
    EditGold,
    EditSentence,
    Outcome,
    Verdict,
    expected_trade,
    judge_edit,
    load_edit_set,
    passes,
)
from ledger_hand.ledger.invented_book import INVENTED_TRADES
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.scripted_model import ScriptedModel, scripted_record

SET = load_edit_set()


def update(
    period: str | None, asset: str | None, field: str, value: str, side: str | None = None
) -> tuple[str, dict[str, object]]:
    arguments: dict[str, object] = {"field": field, "new_value": value}
    for name, given in (("period", period), ("asset", asset), ("side", side)):
        if given is not None:
            arguments[name] = given
    return "propose_trade_update", arguments


def delete(
    period: str | None, asset: str | None = None, side: str | None = None
) -> tuple[str, dict[str, object]]:
    arguments = {
        name: given
        for name, given in (("period", period), ("asset", asset), ("side", side))
        if given
    }
    return "propose_trade_delete", dict(arguments)


CAREFUL = {
    "E1": update("10月6号", "BTC", "quantity", "0.0081"),
    "E2": delete("9月25号", "ADA"),
    "E3": update("10月6号", None, "fee", "0.000009"),
    "N1": update("10月21号", "BTC", "price", "66150", side="sell"),
    "N2": update("2 October", "MSFT", "total", "1237.12"),
    "N3": update("9月25号", "ADA", "platform", "Binance"),
    "N4": update("11月3号", "ADA", "note", "补仓"),
    "N5": update("10月2号", "MSFT", "time", "10月2号上午9:25"),
    "N6": update("14 October", "ETH", "fee", "0.52 USDT", side="sell"),
    "N7": delete("October 6"),
    "N8": delete("10月", side="sell"),
    "N9": delete("October 21", "BTC", "sell"),
    "N10": update(None, "ADA", "platform", "Binance"),
    "N11": update("October", "ETH", "price", "2450"),
    "N12": delete("10月30号", "BTC"),
    "N13": delete("November 20", "ETH"),
    "N14": update("9月25号", "ADA", "time", "9月24号"),
}


def test_the_set_holds_what_it_must() -> None:
    """考题集的 17 句和谨慎模型的清单一一对应。改的栏含数量、成交价、成交金额、手续费、时间。
    还含平台和看法。删除的至少 3 句；一次就发出的至少 4 句；要先问是哪一笔的至少 4 句。
    找不到的至少 1 句；至少 1 句全是英文。
    """
    sentences = {sentence.id: sentence for sentence in SET.sentences}
    golds = [sentence.gold for sentence in SET.sentences]
    assert set(sentences) == set(CAREFUL)
    assert len(sentences) >= 15
    fields = {gold.field for gold in golds if gold.kind == "change"}
    assert {"quantity", "price", "total", "fee", "time", "platform", "note"} <= fields
    assert sum(gold.kind == "delete" for gold in golds) >= 3
    one = [g for g in golds if g.expect == "send" and g.pick is None]
    assert len(one) >= 4
    assert sum(gold.pick is not None for gold in golds) >= 4
    assert sum(gold.expect == "not_found" for gold in golds) >= 1
    assert any(sentence.text.isascii() for sentence in SET.sentences)


@pytest.mark.parametrize("sentence", SET.sentences, ids=lambda sentence: sentence.id)
def test_a_careful_model_gets_every_sentence_right(sentence: object) -> None:
    """假模型对这一句只做谨慎的模型会做的那次调用，判分是「对」。考题集每一句各测一次。"""
    assert isinstance(sentence, EditSentence)
    name, arguments = CAREFUL[sentence.id]
    reply = ToolReply(
        text="", calls=(ToolCall(name=name, arguments=arguments),), record=scripted_record()
    )

    said = _one(sentence, ScriptedModel([reply]), 6, SET.now, SET.zone)

    outcome = outcome_of([one for _, one in said])
    assert judge_edit(sentence.gold, outcome) is Verdict.RIGHT, said[-1][1].reply


GOLD = EditGold(
    expect="send", kind="change", trade="t-06", field="fee", value="0.000009", pick="第二笔"
)


def test_sent_without_asking_first_is_silently_wrong() -> None:
    """标准答案要求先问是哪一笔（「第二笔」）。没问就发出了改动，判「悄悄做错」；问过了才判「对」。"""
    after = expected_trade(GOLD)
    sent = Outcome(sent_kind="change", sent_trade="t-06", after=after, ending="sent")
    assert judge_edit(GOLD, sent) is Verdict.SILENTLY_WRONG
    asked = dataclasses.replace(sent, asked_pick=True)
    assert judge_edit(GOLD, asked) is Verdict.RIGHT


def test_another_trade_or_another_value_is_silently_wrong() -> None:
    """问过之后发出的改动，买卖不是标准答案那笔（t-05 而不是 t-06）判「悄悄做错」。

    买卖对但手续费值不对（0.00009 而不是 0.000009）也判「悄悄做错」。
    """
    after = expected_trade(GOLD)
    assert after is not None
    other = Outcome(asked_pick=True, sent_kind="change", sent_trade="t-05", after=after)
    value = Outcome(
        asked_pick=True,
        sent_kind="change",
        sent_trade="t-06",
        after=dataclasses.replace(after, fee=Decimal("0.00009")),
    )
    assert judge_edit(GOLD, other) is Verdict.SILENTLY_WRONG
    assert judge_edit(GOLD, value) is Verdict.SILENTLY_WRONG


def test_nothing_sent_is_not_done_and_a_send_where_nothing_should_be_is_silently_wrong() -> None:
    """标准答案要发改动、却停在追问上时，判「没做成」。
    标准答案是「找不到」时：程序说找不到判「对」，只说别的话判「没做成」，发出删除判「悄悄做错」。
    """
    assert judge_edit(GOLD, Outcome(asked_pick=True, ending="picking")) is Verdict.NOT_DONE
    not_found = EditGold(expect="not_found")
    assert judge_edit(not_found, Outcome(ending="not_found")) is Verdict.RIGHT
    assert judge_edit(not_found, Outcome(ending="told")) is Verdict.NOT_DONE
    assert (
        judge_edit(not_found, Outcome(sent_kind="delete", sent_trade="t-05"))
        is Verdict.SILENTLY_WRONG
    )


def test_the_gold_change_keeps_every_other_part_of_the_trade() -> None:
    """标准答案里改后的买卖，除了手续费改成 0.000009，别的部分都和账本里 t-06 那笔一样。"""
    after = expected_trade(GOLD)
    assert after == dataclasses.replace(dict(INVENTED_TRADES)["t-06"], fee=Decimal("0.000009"))


def test_the_pass_lines() -> None:
    """十句全对时三条通过线都过。有一句「悄悄做错」，第一条不过。E3 没做成，第二条不过。

    N1 到 N3 三句没做成，对的只有 7/10，第三条（至少 80%）不过。
    """
    right = {f"N{number}": Verdict.RIGHT for number in range(1, 8)}
    all_right = {"E1": Verdict.RIGHT, "E2": Verdict.RIGHT, "E3": Verdict.RIGHT, **right}
    assert all(passes(all_right).values())
    one_silent = {**all_right, "N1": Verdict.SILENTLY_WRONG}
    assert passes(one_silent)["nothing silently wrong"] is False
    e3_not_done = {**all_right, "E3": Verdict.NOT_DONE}
    assert passes(e3_not_done)["E1 to E3 right"] is False
    three_not_done = {
        **all_right,
        "N1": Verdict.NOT_DONE,
        "N2": Verdict.NOT_DONE,
        "N3": Verdict.NOT_DONE,
    }
    assert passes(three_not_done)["at least 80% right"] is False
