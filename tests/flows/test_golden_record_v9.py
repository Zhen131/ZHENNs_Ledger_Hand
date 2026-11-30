"""这个文件测助手记录文件第 9 版的黄金样例。
程序要读得懂它，并且能和第 1 到 8 版的记录接在一个文件里一起读。
样例是 3 条编的记录，同一句话对 3 本不同的账本说。
第 1 条的账本里有一笔汇率，来源是 frankfurter；
第 2 条的账本里有一笔汇率，隔了 15 天；第 3 条账本没有汇率工具。
第 9 版给「rates」每一项加了「ledger_rate」。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import RECORD_VERSION, RecordRead, entry_for, read_record
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows import paid_apart_books as books
from tests.flows.test_ledger_rate_examples import EUR, SAID, USD, rate, said_to, with_rates

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v9.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in (1, 2, 3, 4, 5, 6, 7, 8)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "179567b34db8cc886c27796ba9858e7c0ab0dc44dd0a6961791867afddb71a6e"


def made_now() -> list[tuple[str, Said]]:
    """这个函数把同一句话各对一本账本说一遍，和造样例文件时一样。"""
    online = rate(USD, EUR, "0.925", "2026-11-19", "online", "frankfurter")
    return [
        (SAID, said_to(with_rates(online))),
        (SAID, said_to(with_rates(rate(EUR, USD, "1.30", "2026-11-05")))),
        (SAID, said_to(books.jia())),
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


def test_the_current_code_reads_every_entry_of_version_nine() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 9 的记录。
    第 1 条结论 `compared`，换算后 1.0810810811，方向取反，来源 frankfurter，隔 1 天。
    第 2 条算远，隔 15 天。第 3 条结论是 `no_tool`，`reference` 的资产是 AAPL。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [9, 9, 9]
    (compared,) = entries[0]["rates"]
    ledger = compared["ledger_rate"]
    assert (ledger["outcome"], ledger["converted"], ledger["inverted"]) == (
        "compared",
        "1.0810810811",
        True,
    )
    assert ledger["row"]["onlineSourceId"] == "frankfurter"
    assert (ledger["gap_percent"], ledger["far"], ledger["days_apart"]) == ("0.1", False, 1)
    assert compared["reference"] is None
    (far,) = entries[1]["rates"]
    assert (far["ledger_rate"]["far"], far["ledger_rate"]["days_apart"]) == (True, 15)
    (old,) = entries[2]["rates"]
    assert old["ledger_rate"]["outcome"] == "no_tool"
    assert old["reference"]["asset"] == "AAPL"


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """用同样的话现在造出的记录，字段名和顺序应该和样例每条的一样。
    「rates」每项的字段名、每项「ledger_rate」的字段名也一样。
    第 1 条的「rates」内容也一样。
    """
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == list(now)
        for kept, fresh in zip(entry["rates"], now["rates"], strict=True):  # type: ignore[call-overload]
            assert list(kept) == list(fresh)
            assert list(kept["ledger_rate"]) == list(fresh["ledger_rate"])
    assert entries[0]["rates"] == made[0]["rates"]


def test_a_file_with_entries_of_all_nine_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 9 版样例首尾相接放进一个文件，应该整个读完。
    版本 1 到 9 依次是 4、3、3、3、2、3、3、3、3 条。
    前 24 条的「rates」里没有「ledger_rate」，文件末尾没有被截断的行。
    """
    place = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(EARLIER[0], place)
    with place.open("ab") as out:
        for earlier in EARLIER[1:]:
            out.write(earlier.read_bytes())
        out.write(GOLDEN.read_bytes())

    read = _read(place)

    versions = [entry["format_version"] for entry in read.entries]
    assert versions == (
        [1] * 4 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 2 + [6] * 3 + [7] * 3 + [8] * 3 + [9] * 3
    )
    assert all(
        "ledger_rate" not in rate for entry in read.entries[:24] for rate in entry.get("rates", [])
    )
    assert not read.cut_line
