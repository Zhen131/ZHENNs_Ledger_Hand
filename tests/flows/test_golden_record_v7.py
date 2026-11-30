"""这个文件测助手记录文件第 7 版的黄金样例。
程序要读得懂它，并且能和第 1 到 6 版的记录接在一个文件里一起读。
样例是 3 条编的记录。
一次问现金余额，一次说入金，
一次对没有现金工具的账本问现金余额。
第 7 版加了「manual」和「cash」两项。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import RECORD_VERSION, RecordRead, entry_for, read_record
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_cash_balances_examples import k1, said_once

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v7.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in (1, 2, 3, 4, 5, 6)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "9e5425d6fd853000cf807ba06f1a46f8a94f2ba19fc65da9ab8a61c73c472bb9"

BALANCES = "我还有多少USDT"
DEPOSIT = "我今天入金了500 USDT"


def made_now() -> list[tuple[str, Said]]:
    """这个函数把 3 句话各对一本账本说一遍，和造样例文件时一样。"""
    return [
        (BALANCES, said_once(BALANCES, k1())),
        (DEPOSIT, said_once(DEPOSIT, k1())),
        (BALANCES, said_once(BALANCES, FakeLedger())),
    ]


def entry_now(words: str, said: Said) -> dict[str, object]:
    """这个函数把一句话的结果，用现在的程序造成一条记录。"""
    return entry_for(
        said, words=words, at=INVENTED_NOW, model="invented-model", ledger=LedgerKind.DEMO
    )


def _read(place: Path) -> RecordRead:
    """这个函数读指定位置的记录文件，返回读出的结果。"""
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_seven() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 7 的记录。
    第 1 条余额依次是 USDT 1200.5、USD 830、CNY 0、EUR 250，日期 2026-11-24。
    第 2 条的「manual」是只有入金、没有买卖；第 3 条的「cash」没有工具、没有余额。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [7, 7, 7]
    assert [entry["route"] for entry in entries] == ["cash", "manual", "cash"]
    shown = entries[0]["cash"]
    assert shown["tool"] is True and shown["day"] == "2026-11-24"
    assert [(row["code"], row["balance"]) for row in shown["balances"]] == [
        ("USDT", "1200.5"),
        ("USD", "830"),
        ("CNY", "0"),
        ("EUR", "250"),
    ]
    assert entries[1]["manual"] == {"kinds": ["deposit"], "with_trade": False}
    assert entries[1]["cash"] is None
    assert entries[2]["cash"]["tool"] is False and entries[2]["cash"]["balances"] == []


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """用同样 3 句话现在造出的记录，字段名和顺序应该和样例每条的一样。
    后来版本加的「rates」不算。
    第 1 条「cash」和第 2 条「manual」里的字段名也一样，第 1 条「cash」内容也一样。
    """
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == [name for name in now if name != "rates"]
    assert list(entries[0]["cash"]) == list(made[0]["cash"])  # type: ignore[arg-type]
    assert list(entries[1]["manual"]) == list(made[1]["manual"])  # type: ignore[arg-type]
    assert entries[0]["cash"] == made[0]["cash"]


def test_a_file_with_entries_of_all_seven_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 7 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、
    5 的 2 条、6 的 3 条、7 的 3 条。前 18 条没有「cash」和「manual」，文件末尾没有被截断的行。
    """
    place = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(EARLIER[0], place)
    with place.open("ab") as out:
        for earlier in EARLIER[1:]:
            out.write(earlier.read_bytes())
        out.write(GOLDEN.read_bytes())

    read = _read(place)

    versions = [entry["format_version"] for entry in read.entries]
    assert versions == [1] * 4 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 2 + [6] * 3 + [7] * 3
    assert all("cash" not in entry and "manual" not in entry for entry in read.entries[:18])
    assert not read.cut_line
