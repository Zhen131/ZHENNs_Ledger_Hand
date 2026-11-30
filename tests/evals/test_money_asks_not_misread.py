"""这个文件测两种提前读句子的办法有没有读错。没有一句普通的话该被当成「钱的进出」或「问余额」。

`evals/sets/` 里每个考题集（锁起来的那一半不打开）和演示句子文件里的每一句话，都试一遍。
次序同对话：先看是不是说了助手不记录的钱的进出。
没接住、也没被「问现金」的程序拦住，再看是不是在问某种钱还剩多少。
专门写来被接住的 `cash/cash-balances.json`，只试它「不该读错」那一组。
还没启用、在等现金余额或分红功能的句子，被读到是故意的。这样的句子单独列出，现在没有。
它存在是为了防止新办法把普通的话读错，让它们到不了模型。不调用模型。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ledger_hand.core.cash_words import held_names
from ledger_hand.core.ledger_table import names_of
from ledger_hand.core.money_asks import left_asked, statement
from ledger_hand.flows.cash_question import caught
from ledger_hand.ledger.demo_book import DEMO_ASSETS, demo_ledger

REPO = Path(__file__).resolve().parents[2]
SETS = [
    path for path in sorted((REPO / "evals" / "sets").rglob("*.json")) if "hidden" not in path.name
]
DEMO_SENTENCES = REPO / "tests" / "live" / "demo_sentences.json"
HELD = (*(name for name, _ in names_of(()).built_in), *held_names(DEMO_ASSETS))
# 还没启用的句子在等的功能；这两种办法读到它们是故意的。
_ON_PURPOSE = frozenset({"cash_balance", "dividend"})


def _sentences(found: Any) -> Iterator[dict[str, Any] | str]:
    """找出每一句话：键是 ``text`` 或 ``said`` 的，标准答案不算。"""
    if isinstance(found, dict):
        for key, value in found.items():
            if key == "gold":
                continue
            if key in ("text", "said") and isinstance(value, str):
                yield found if "enabled" in found else value
            else:
                yield from _sentences(value)
    elif isinstance(found, list):
        for value in found:
            yield from _sentences(value)


def _all() -> list[tuple[str, str, bool]]:
    """每一句话、它所在的文件，以及它是不是在故意等功能。"""
    found = []
    for path in (*SETS, DEMO_SENTENCES):
        data = json.loads(path.read_text(encoding="utf-8"))
        if path.name == "cash-balances.json":
            data = data["must_pass"]
        for one in _sentences(data):
            if isinstance(one, str):
                found.append((path.name, one, False))
                continue
            waits = not one.get("enabled", True) and one.get("wait_for") in _ON_PURPOSE
            found.append((path.name, str(one.get("text") or one.get("said")), waits))
    return found


def _read(said: str) -> str | None:
    """按对话读的次序，哪种办法接住了 ``said``；都没接住就是 ``None``。"""
    if statement(said, HELD) is not None:
        return "money moved, said"
    if caught(said, demo_ledger()) is None and left_asked(said):
        return "a balance asked"
    return None


def test_the_sets_and_the_demo_sentences_are_all_read() -> None:
    """被试的句子至少 300 句，来自 `cash.json`、`final.json`、`stocks.json`、演示句子文件。

    也含两份练习那一半的记账考题集，没有任何锁起来那一半的文件。
    """
    sentences = _all()
    names = {name for name, _, _ in sentences}

    assert len(sentences) >= 300
    assert {"cash.json", "final.json", "stocks.json", "demo_sentences.json"} <= names
    assert {"spoken-r100-practice.json", "spoken-r80-practice.json"} <= names
    assert not any("hidden" in name for name in names)


def test_no_sentence_in_use_is_caught_by_either_reading() -> None:
    """除了故意等功能的句子，每一句话两种办法都没接住：既不是钱的进出，也不是问余额。"""
    caught_now = [
        (name, said, reading)
        for name, said, on_purpose in _all()
        if not on_purpose and (reading := _read(said)) is not None
    ]

    assert caught_now == []


def test_the_sentences_waiting_on_purpose_are_listed_apart() -> None:
    """故意等功能的句子单独列出来。现在没有这样的句子，所以列表是空的。"""
    waiting = [(name, said, _read(said)) for name, said, on_purpose in _all() if on_purpose]

    print(f"waiting on purpose: {waiting}")
    assert waiting == []
