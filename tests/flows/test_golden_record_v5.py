"""这个文件测助手记录文件第 5 版的黄金样例。
程序要读得懂它，并且能和第 1 到 4 版的记录接在一个文件里一起读。
样例是 2 条编的记录：同一笔股票买入，一次对演示账本说，一次对账本页面说。
两条都是对着演示账本造的，只有「ledger」这一项能分开它们。
第 5 版加了「ledger」这一项。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import (
    RECORD_VERSION,
    RecordRead,
    entry_for,
    read_record,
)
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_conversation_screenshot import SHARES, SHARES_ROW, typed

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v5.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in (1, 2, 3, 4)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "fdaf7877717e71c11d472b838173709095fea3575298e8dc93c77cab4085229f"


def _read(place: Path) -> RecordRead:
    """这个函数读指定位置的记录文件，返回读出的结果。"""
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_five() -> None:
    """现在的程序读样例，应该读出 2 条格式版本都是 5 的记录。
    「ledger」依次是 demo 和 page，两条的原话都是同一句买入。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [5, 5]
    assert [entry["ledger"] for entry in entries] == ["demo", "page"]
    assert [entry["said"] for entry in entries] == [SHARES, SHARES]


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """对账本页面说一句话，现在造出的记录的「ledger」应该是 page。
    它的字段名和顺序应该和第 5 版样例里每条的一样，后来版本加的字段不算。
    同时确认现在的记录版本号是 11。
    """
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())
    made = entry_for(
        said, words=SHARES, at=INVENTED_NOW, model="invented-model", ledger=LedgerKind.PAGE
    )

    # 第 6 版只加了「marks」，没有别的。
    # 现在造出的记录的字段名，在第 6 版黄金样例的测试里再核对。
    assert RECORD_VERSION == 11
    assert made["ledger"] == "page"
    for entry in _read(GOLDEN).entries:
        assert list(entry) == [
            name for name in made if name not in ("marks", "manual", "cash", "rates")
        ]


def test_an_entry_names_no_port_and_no_token() -> None:
    """样例第 2 条记录的字段名里，不应该有带 port 或 token 的名字。"""
    names = set(_read(GOLDEN).entries[1])

    assert not {name for name in names if "port" in name or "token" in name}


def test_a_file_with_entries_of_all_five_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 5 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、5 的 2 条。
    前 13 条没有「ledger」，文件末尾没有被截断的行。
    """
    place = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(EARLIER[0], place)
    with place.open("ab") as out:
        for earlier in EARLIER[1:]:
            out.write(earlier.read_bytes())
        out.write(GOLDEN.read_bytes())

    read = _read(place)

    versions = [entry["format_version"] for entry in read.entries]
    assert versions == [1] * 4 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 2
    assert all("ledger" not in entry for entry in read.entries[:13])
    assert not read.cut_line
