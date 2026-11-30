"""这个文件测用户答过的资产名字存成的那个普通文件：怎么读，怎么存，坏了怎么办。
它存在是为了防三件事。一是演示账本上答的名字跑进账本页面。
二是读不了的文件被盖掉。三是手改过的文件被程序改坏。
每个文件都在临时文件夹里，数据文件夹不碰。名字都是编的。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from ledger_hand.core.stock_names import RememberedName
from ledger_hand.flows.asset_names import NAMES_VERSION, NamesFile, read_names, remember
from ledger_hand.flows.standing import LedgerKind

DAY = date(2026, 11, 20)


def demo(place: Path) -> NamesFile:
    return NamesFile(place, LedgerKind.DEMO)


def test_no_file_gives_no_answer_and_may_be_written(tmp_path: Path) -> None:
    """还没有这个文件时，读出来没有任何答案，而且可以写。"""
    read = read_names(demo(tmp_path / "asset-names.json"))

    assert read.names == ()
    assert read.writable


def test_an_answer_kept_is_read_back_on_the_same_kind_of_ledger_only(tmp_path: Path) -> None:
    """在演示账本上把「小可」记成 KO（回答日 2026-11-20）后，演示账本读得回这一条。
    账本页面一条也读不到。文件里 `demo` 下是这一条，`page` 下是空的。
    """
    place = tmp_path / "folder" / "asset-names.json"

    assert remember(demo(place), "小可", "KO", DAY)

    assert read_names(demo(place)).names == (RememberedName("小可", "KO", DAY),)
    assert read_names(NamesFile(place, LedgerKind.PAGE)).names == ()
    assert json.loads(place.read_text(encoding="utf-8")) == {
        "version": NAMES_VERSION,
        "demo": [{"name": "小可", "code": "KO", "day": "2026-11-20"}],
        "page": [],
    }


def test_a_later_answer_for_the_same_name_takes_the_place_of_the_earlier(tmp_path: Path) -> None:
    """「小可」先答 KO，后来在 2026-11-21 又答 PEP。
    旧的那条被换掉，「大可」那条原样留着，新的排在最后。
    """
    place = tmp_path / "asset-names.json"
    remember(demo(place), "小可", "KO", DAY)
    remember(demo(place), "大可", "KO", DAY)

    remember(demo(place), "小可", "PEP", date(2026, 11, 21))

    assert read_names(demo(place)).names == (
        RememberedName("大可", "KO", DAY),
        RememberedName("小可", "PEP", date(2026, 11, 21)),
    )


def test_an_entry_written_by_hand_that_may_not_be_remembered_is_passed_over(
    tmp_path: Path,
) -> None:
    """手写的文件里有一条名字是「股票」（它指一类资产，不能当名字记），另一条「小可」是好的。
    读出来跳过「股票」，只剩「小可」，文件仍然可以写。
    """
    place = tmp_path / "asset-names.json"
    place.write_text(
        json.dumps(
            {
                "version": 1,
                "demo": [
                    {"name": "股票", "code": "MSFT", "day": "2026-11-01"},
                    {"name": "小可", "code": "KO", "day": "2026-11-02"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    read = read_names(demo(place))

    assert read.names == (RememberedName("小可", "KO", date(2026, 11, 2)),)
    assert read.writable


@pytest.mark.parametrize(
    "text",
    [
        "not json at all",
        json.dumps({"version": 2, "demo": [{"name": "小可", "code": "KO", "day": "2026-11-02"}]}),
        json.dumps({"version": True, "demo": []}),
        json.dumps(["小可", "KO"]),
        json.dumps({"version": 1, "demo": {"小可": "KO"}}),
    ],
)
def test_a_file_that_cannot_be_read_is_taken_as_empty_and_never_written(
    tmp_path: Path, text: str
) -> None:
    """读不了的文件，读出来没有答案，也不能写；再记名字也失败，文件字节不变。
    五种文件：不是 JSON；版本号 2（比现在的 1 新）；`version` 是 True；
    整个文件是列表；`demo` 是对象不是列表。
    """
    place = tmp_path / "asset-names.json"
    place.write_text(text, encoding="utf-8")
    before = place.read_bytes()

    read = read_names(demo(place))

    assert read.names == ()
    assert not read.writable
    assert not remember(demo(place), "大可", "KO", DAY)
    assert place.read_bytes() == before


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "大可", "day": "2026-11-02"},
        {"name": "大可", "code": "BRK.B", "day": "2026-11-02"},
        {"name": "大可", "code": "KO", "day": "the second"},
        "大可 KO",
    ],
)
def test_a_bad_entry_is_passed_over_the_rest_used_and_the_file_never_written(
    tmp_path: Path, entry: object
) -> None:
    """文件里有一条坏的，另一条「小可」是好的。坏的例如缺 `code`，或代码 BRK.B 不合规矩，
    或日期写成 the second，或整条只是一句字符串。读出来只用好的那条，但文件不能写。
    这时再去记一个名字失败，文件的字节一点没变。
    """
    place = tmp_path / "asset-names.json"
    good = {"name": "小可", "code": "KO", "day": "2026-11-02"}
    place.write_text(
        json.dumps({"version": 1, "demo": [entry, good]}, ensure_ascii=False), encoding="utf-8"
    )
    before = place.read_bytes()

    read = read_names(demo(place))

    assert read.names == (RememberedName("小可", "KO", date(2026, 11, 2)),)
    assert not read.writable
    assert not remember(demo(place), "老可", "PEP", DAY)
    assert place.read_bytes() == before


def test_the_answers_of_the_other_kind_of_ledger_are_kept_as_they_were(tmp_path: Path) -> None:
    """账本页面上记了「小可」是 KO 之后，在演示账本上把「小可」记成 PEP。
    页面上那一条还是 KO，演示里是 PEP，临时文件夹里没有留下写了一半的文件。
    """
    place = tmp_path / "asset-names.json"
    remember(NamesFile(place, LedgerKind.PAGE), "小可", "KO", DAY)

    remember(demo(place), "小可", "PEP", DAY)

    assert read_names(NamesFile(place, LedgerKind.PAGE)).names == (
        RememberedName("小可", "KO", DAY),
    )
    assert read_names(demo(place)).names == (RememberedName("小可", "PEP", DAY),)
    assert not list(tmp_path.glob(".*partial"))
