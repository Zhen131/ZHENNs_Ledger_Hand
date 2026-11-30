"""这个文件测「问现金」的拦截程序（`caught`），拿仓库里的每一句话试一遍。

它存在是为了防止拦截太宽：被拦住的话到不了模型，所以不该拦的一句也不能拦。
三组指定的现金问题（`named` 开头的组）必须全被拦住。
长得像的句子和其他考题集、演示句子里的每一句，都不许拦住。
真拦住了不该拦的，改的是词表，不改句子。不调用模型。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from evals.cash_run import CASH_SET, load_cash_set
from ledger_hand.flows.cash_question import caught
from ledger_hand.ledger.fake_ledger import FakeLedger

REPO = Path(__file__).resolve().parents[2]
SETS = sorted(path for path in (REPO / "evals" / "sets").glob("*.json") if path != CASH_SET)
DEMO = REPO / "tests" / "live" / "demo_sentences.json"
_, _, SENTENCES = load_cash_set()


def _texts(value: object, key: str = "") -> Iterator[str]:
    """这个函数找出考题集文件里的每一句话：不管藏得多深，键是 `text` 或 `said` 的字符串都算。"""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from _texts(inner, name)
    elif isinstance(value, list):
        for inner in value:
            yield from _texts(inner, key)
    elif isinstance(value, str) and key in {"text", "said"}:
        yield value


def every_other_sentence() -> list[tuple[str, str]]:
    found = []
    for path in (*SETS, DEMO):
        data = json.loads(path.read_text(encoding="utf-8"))
        found += [(path.name, text) for text in _texts(data)]
    return found


def test_the_sets_hold_the_sentences_looked_for() -> None:
    """要试的句子里，至少来自 `debug.json`、`final.json`、`tools.json`、`asks.json` 和演示句子文件。
    句子总数超过 150。
    """
    names = {name for name, _ in every_other_sentence()}
    expected = {"debug.json", "final.json", "tools.json", "asks.json", "demo_sentences.json"}
    assert expected <= names
    assert len(every_other_sentence()) > 150


@pytest.mark.parametrize(
    "sentence",
    [one for one in SENTENCES if one.group in {"named", "named_added", "named_added_2"}],
    ids=lambda one: one.id,
)
def test_each_named_question_about_cash_is_caught(sentence) -> None:  # type: ignore[no-untyped-def]
    """指定的每一句现金问题（三组 `named` 里的句子），在假账本上都被拦住。"""
    assert caught(sentence.text, FakeLedger()) is not None


def test_eight_are_named_and_at_least_twelve_must_pass_half_in_each_language() -> None:
    """`named` 一组恰好 8 句。`must_pass` 一组至少 12 句，其中带汉字的句子正好占一半。"""
    named = [one for one in SENTENCES if one.group == "named"]
    passing = [one for one in SENTENCES if one.group == "must_pass"]
    chinese = [one for one in passing if any("一" <= c <= "鿿" for c in one.text)]
    assert len(named) == 8
    assert len(passing) >= 12
    assert len(chinese) * 2 == len(passing)


def test_none_of_the_sentences_near_them_is_caught() -> None:
    """三组 `must_pass`（长得像、但不是问现金的句子）里，没有一句被拦住。"""
    caught_ones = [
        (one.id, one.text)
        for one in SENTENCES
        if one.group in {"must_pass", "must_pass_added", "must_pass_added_2"}
        and caught(one.text, FakeLedger()) is not None
    ]
    assert caught_ones == []


def test_no_sentence_of_any_other_set_nor_any_demo_sentence_is_caught() -> None:
    """其他考题集文件和演示句子文件里的每一句话，都没有被拦住。"""
    caught_ones = [
        (name, text)
        for name, text in every_other_sentence()
        if caught(text, FakeLedger()) is not None
    ]
    assert caught_ones == []


def test_the_added_sentences_hold_two_named_and_six_more_that_must_pass() -> None:
    """后加的句子里，`named_added` 至少 2 句，`must_pass_added` 至少 8 句，带汉字的正好占一半。"""
    named = [one for one in SENTENCES if one.group == "named_added"]
    passing = [one for one in SENTENCES if one.group == "must_pass_added"]
    chinese = [one for one in passing if any("\u4e00" <= c <= "\u9fff" for c in one.text)]
    assert len(named) >= 2
    assert len(passing) >= 8
    assert len(chinese) * 2 == len(passing)
