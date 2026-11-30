"""这个文件测账本给一只股票起的名字就是它的代码时，回复里只说一遍代码。
比如 MSFT 的名字也是「MSFT」。名字可能是公司名表对上的，用户以前答过的，或模型从账本清单里挑的。
不管哪一种，回复里「把名字当成了哪个资产」那一句都只说一次代码。
名字和代码不同，还是写在括号里；只有和代码一模一样才省掉。用的是假模型，话都是编的。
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
    """账本里 MSFT 的名字也是 MSFT，用户说「微软的股票」，由公司名表对上。
    回复里那句「Took」只说一次 MSFT，资产格上记的原因也是同样的写法。
    """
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
    """用户 2026-11-24 答过「微软」是 MSFT，这次公司名表关着，账本里 MSFT 的名字也是 MSFT。
    回复里说是按用户 2026-11-24 的回答对上的，只说一次 MSFT。
    """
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
    """打开挑资产这一步、关掉公司名表后，模型从账本清单里把「微软」挑成 MSFT。
    账本里 MSFT 的名字也是 MSFT，回复里只说一次 MSFT，并说明是模型挑的，要用户核对。
    """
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
    """账本里没有 NVDA 时，查它的名字得到空，只说 NVDA 本身。"""
    (said,), _ = talk("微软的股票", ledger=ledger_with(stock("MSFT", "Microsoft")))
    assert said.recorded is not None

    found = _name_of(said.recorded.progress, "NVDA")

    assert found is None
    assert named_asset("NVDA", found) == "NVDA"


def test_a5_a_name_that_is_not_the_code_is_still_said_in_brackets() -> None:
    """账本里 MSFT 的名字是 Microsoft，用户说「微软的股票」。
    回复里说成 MSFT (Microsoft)，名字照旧写在括号里。
    """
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
    """名字和代码一模一样、是 `None` 或空串时，只说代码。
    名字是 Microsoft，或大小写不同的 msft，或前面带一个空格的 " MSFT"，都还写在括号里。
    """
    assert named_asset(code, name) == said
