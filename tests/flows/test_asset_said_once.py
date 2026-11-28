"""Tests of an asset said once when the ledger's name for it is its code.

A ledger may name a share by its code (MSFT named "MSFT"). The reply's line
that says which asset a name was taken as then says the code once, wherever
the name came from: the program's table, the user's earlier answer, or the
model's pick from the ledger's list. A name that differs is still said in
brackets, as before; it must equal the code exactly to be left out. A
scripted model stands in for every call; every sentence is invented.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ledger_hand.core.marks import Field, named_asset
from ledger_hand.flows import conversation
from ledger_hand.flows.asset_names import NamesFile, remember
from ledger_hand.flows.record_words import _name_of
from ledger_hand.flows.standing import LedgerKind
from tests.flows import test_conversation_asset_pick as picking
from tests.flows.test_names_matched import ledger_with, stock, talk


def took_lines(reply: str) -> list[str]:
    return [line for line in reply.splitlines() if line.startswith("Took ")]


def test_a1_the_table_says_a_code_named_by_itself_once() -> None:
    (said,), _ = talk("微软的股票", ledger=ledger_with(stock("MSFT", "MSFT")))

    assert took_lines(said.reply) == [
        'Took "微软的股票" as MSFT from the program\'s table of common company names. '
        "Please check it before you confirm."
    ]
    assert said.recorded is not None
    (marked,) = said.recorded.marked
    (mark,) = [one for one in marked.marks.marks if one.field is Field.ASSET_ID]
    assert mark.reason == (
        '"微软的股票" was taken as MSFT from the program\'s table of common company names'
    )


def test_a2_an_earlier_answer_says_a_code_named_by_itself_once(tmp_path: Path) -> None:
    names = NamesFile(tmp_path / "asset-names.json", LedgerKind.DEMO)
    remember(names, "微软", "MSFT", date(2026, 11, 24))

    (said,), _ = talk(
        "微软", ledger=ledger_with(stock("MSFT", "MSFT")), names=names, name_table=False
    )

    assert took_lines(said.reply) == [
        'Took "微软" as MSFT from your answer on 2026-11-24. Please check it before you confirm.'
    ]


def test_a3_the_models_pick_says_a_code_named_by_itself_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)
    words = picking.said_as("微软的股票")
    model = picking.model_for(
        words, [picking.row_of("微软的股票")], picks=[picking.pick("微软", "MSFT")]
    )

    (said,) = picking.talk(model, words, ledger=ledger_with(stock("MSFT", "MSFT")))

    assert took_lines(said.reply) == [
        'Took "微软" as MSFT from the ledger\'s list of assets. The model matched it, not '
        "the program, so please check it before you confirm."
    ]


def test_a4_a_code_the_asset_table_has_no_name_for_is_said_alone() -> None:
    (said,), _ = talk("微软的股票", ledger=ledger_with(stock("MSFT", "Microsoft")))
    assert said.recorded is not None

    found = _name_of(said.recorded.progress, "NVDA")

    assert found is None
    assert named_asset("NVDA", found) == "NVDA"


def test_a5_a_name_that_is_not_the_code_is_still_said_in_brackets() -> None:
    (said,), _ = talk("微软的股票", ledger=ledger_with(stock("MSFT", "Microsoft")))

    assert took_lines(said.reply) == [
        'Took "微软的股票" as MSFT (Microsoft) from the program\'s table of common company '
        "names. Please check it before you confirm."
    ]


@pytest.mark.parametrize(
    ("code", "name", "said"),
    [
        ("MSFT", "Microsoft", "MSFT (Microsoft)"),
        ("MSFT", "MSFT", "MSFT"),
        ("MSFT", None, "MSFT"),
        ("MSFT", "", "MSFT"),
        ("MSFT", "msft", "MSFT (msft)"),
        ("MSFT", " MSFT", "MSFT ( MSFT)"),
    ],
)
def test_a10_a_name_is_left_out_only_when_it_is_exactly_the_code(
    code: str, name: str | None, said: str
) -> None:
    assert named_asset(code, name) == said
