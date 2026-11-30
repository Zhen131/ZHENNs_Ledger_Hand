"""这个文件测三个量分程序里「点名一个给中文用的抽取提示词版本」这件事。

`judged_run` 点名 `spoken-1` 及以后的版本时，只把有汉字的话交给它，没汉字的交给 `first-3`。
选版本用的是助手自己问的那个函数；点名 `first`、`first-3` 这类更早的版本，仍然每段话都交给它。
`spoken_run` 和 `stock_run` 把点名的版本交给 `say`。
`judged_run` 和 `stock_run` 还在成绩第一行写明中文用哪个版本、英文用哪个。
它存在是为了防止中文提示词被用到英文上，或者成绩里漏记用了哪个版本。
这里不调用真模型，句子是编的，或取自股票考题集。
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import evals.judged_run as judged_run
import evals.spoken_run as spoken_run
import evals.stock_run as stock_run
from evals.gold import DEBUG_SET, Split, load_set
from evals.run import Backend
from evals.stock_set import load_stock_set
from ledger_hand.extraction.prompts.first import FIRST_PROMPT
from ledger_hand.extraction.prompts.first3 import FIRST_PROMPT_3
from ledger_hand.extraction.prompts.screen2 import SCREEN_PROMPT_2
from ledger_hand.extraction.prompts.spoken1 import SPOKEN_PROMPT_1
from ledger_hand.flows.progress import DEFAULT_TUNING

BACKEND = Backend(
    model=None,  # type: ignore[arg-type]
    name="stand-in",
    fingerprint="-",
    server_version="-",
    base_url="-",
    parameters={},
)


def _handed_to_start(monkeypatch: pytest.MonkeyPatch, text: str, extract: Any) -> str:
    """把一句话交给 `judged_run`，返回它最后交给开始记账那一步的抽取提示词名字。"""
    seen: list[str] = []

    def start(passage: str, model: object, **named: Any) -> object:
        seen.append(named["extract_prompt"].name)
        return object()

    monkeypatch.setattr(judged_run, "start", start)
    sentence = replace(load_set(DEBUG_SET, Split.DEBUG)[0], text=text)
    judged_run._one(sentence, None, SCREEN_PROMPT_2, extract)  # type: ignore[arg-type]
    return seen[0]


def test_judged_run_reads_chinese_with_a_version_for_chinese_and_english_with_first_3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点名 `spoken-1` 时，中文「昨天买了 2 ETH」交给 `spoken-1`。

    英文「Bought 2 ETH yesterday」交给 `first-3`。
    """
    assert _handed_to_start(monkeypatch, "昨天买了 2 ETH", SPOKEN_PROMPT_1) == "spoken-1"
    assert _handed_to_start(monkeypatch, "Bought 2 ETH yesterday", SPOKEN_PROMPT_1) == "first-3"


def test_judged_run_hands_an_older_version_every_passage(monkeypatch: pytest.MonkeyPatch) -> None:
    """点名更早的版本时，不分中英文，每段话都交给它。

    英文交给 `first` 仍是 `first`；中文交给 `first-3` 仍是 `first-3`。
    """
    assert _handed_to_start(monkeypatch, "Bought 2 ETH yesterday", FIRST_PROMPT) == "first"
    assert _handed_to_start(monkeypatch, "昨天买了 2 ETH", FIRST_PROMPT_3) == "first-3"


def test_judged_run_knows_the_versions_for_chinese_and_names_both_in_its_first_line() -> None:
    """给中文用的版本登记了四个：`first-3`、`spoken-1`、`spoken-2`、`spoken-3`。

    点名 `spoken-1` 时，第一行同时写中文用 `spoken-1`、英文用 `first-3`。
    """
    assert set(judged_run.CHINESE_EXTRACTS) == {"first-3", "spoken-1", "spoken-2", "spoken-3"}
    assert judged_run.EXTRACTS["spoken-1"] is SPOKEN_PROMPT_1
    options = argparse.Namespace(
        screen="screen-2", extract="spoken-1", hold_other_unit=True, tidy=False
    )

    head = judged_run._head(options, DEBUG_SET, BACKEND, judged_run.datetime.now())

    assert (head["extraction_prompt"], head["english_extraction_prompt"]) == (
        "spoken-1",
        "first-3",
    )


def test_judged_run_says_nothing_more_for_an_older_version() -> None:
    """点名的是 `first-3` 时，第一行不写英文用哪个版本那一项。"""
    options = argparse.Namespace(
        screen="screen-2", extract="first-3", hold_other_unit=True, tidy=False
    )

    head = judged_run._head(options, DEBUG_SET, BACKEND, judged_run.datetime.now())

    assert "english_extraction_prompt" not in head


def test_stock_run_hands_the_version_named_to_the_assistant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """股票考题集的量分，点名 `spoken-1` 时把它交给助手；没点名时交过去的是空。"""
    seen: list[object] = []
    monkeypatch.setattr(stock_run, "say", lambda *_, **named: seen.append(named))
    sentence = load_stock_set().sentences[0]

    stock_run._said(
        sentence,
        None,
        6,
        DEFAULT_TUNING,
        stock_run.STOCK_SET,
        SPOKEN_PROMPT_1,  # type: ignore[arg-type]
    )
    stock_run._said(sentence, None, 6, DEFAULT_TUNING, stock_run.STOCK_SET)  # type: ignore[arg-type]

    assert [named["extract_for_chinese"] for named in seen] == [SPOKEN_PROMPT_1, None]  # type: ignore[index]


def test_stock_run_names_both_versions_in_its_first_line() -> None:
    """股票考题集的量分，第一行写中文用 `spoken-1`、英文用 `first-3`。"""
    head = stock_run._conditions(
        BACKEND, stock_run.datetime.now(), stock_run.STOCK_SET, 6, SPOKEN_PROMPT_1
    )

    assert (head["extraction_prompt"], head["english_extraction_prompt"]) == (
        "spoken-1",
        "first-3",
    )


def test_spoken_run_hands_the_version_named_to_the_assistant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """口语考题集的量分，把点名的 `spoken-1` 交给助手，用来读带中文的话。"""
    seen: list[dict[str, object]] = []

    def say(*_: object, **named: object) -> object:
        seen.append(named)
        return argparse.Namespace(recorded=None, state=None)

    monkeypatch.setattr(spoken_run, "say", say)
    practice = Path(spoken_run.REPO_ROOT) / "evals/sets/spoken/spoken-r70-practice.json"
    spoken = spoken_run.load_spoken_set(practice)
    ports = spoken_run.Ports(
        model=None,  # type: ignore[arg-type]
        ledger_of=spoken_run.exam_ledger,
        steps=6,
        tuning=DEFAULT_TUNING,
        chinese=SPOKEN_PROMPT_1,
    )

    spoken_run.say_sentence(spoken.sentences[0], spoken, ports)

    assert seen[0]["extract_for_chinese"] is SPOKEN_PROMPT_1
