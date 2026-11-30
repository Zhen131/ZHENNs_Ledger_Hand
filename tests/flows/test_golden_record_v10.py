"""这个文件测助手记录文件第 10 版的黄金样例。
程序要读得懂它，并且能和第 1 到 9 版的记录接在一个文件里一起读。
样例是 3 条编的记录，说的是第 9 版样例里同样的三句话。
第一条问的是 DeepSeek 云服务（deepseek-v4-pro）。
第二条问的是手填地址的云服务，第三条问的是本机模型。
第 10 版给「models」加了「plug」「service」「address」三项。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import RECORD_VERSION, RecordRead, entry_for, read_record
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_golden_record_v9 import made_now

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v10.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in range(1, 10)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "37b6cc029b365c298126db1b294ece8905a8437b13db60098bd12d5cca398f1e"


def _read(place: Path) -> RecordRead:
    """这个函数读指定位置的记录文件，返回读出的结果。"""
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_ten() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 10 的记录。
    三条的「models」依次写着 DeepSeek 云服务、手填地址的云服务、本机模型。
    各写着模型名、接入方式、服务名和地址，后两条的服务名为空。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [10, 10, 10]
    assert [entry["models"] for entry in entries] == [
        {
            "tools": "deepseek-v4-pro",
            "vision": None,
            "plug": "deepseek",
            "service": "DeepSeek",
            "address": "https://api.deepseek.com",
        },
        {
            "tools": "invented-cloud-model",
            "vision": None,
            "plug": "cloud",
            "service": None,
            "address": "https://api.example.com/v1",
        },
        {
            "tools": "qwen2.5:7b",
            "vision": None,
            "plug": "local",
            "service": None,
            "address": "http://127.0.0.1:11434",
        },
    ]


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """现在造出的记录，字段名和顺序应该和第 10 版样例里每条的一样。
    「models」里的字段名也要一样。同时确认现在的记录版本号是 11。
    """
    made = [
        entry_for(
            said,
            words=words,
            at=INVENTED_NOW,
            model="invented-model",
            ledger=LedgerKind.DEMO,
            plug="deepseek",
            service="DeepSeek",
            address="https://api.deepseek.com",
        )
        for words, said in made_now()
    ]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == list(now)
        assert list(entry["models"]) == list(now["models"])  # type: ignore[call-overload]


def test_a_file_with_entries_of_all_ten_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 10 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、5 的 2 条，之后 6 到 10 版各 3 条。
    前 27 条的「models」里没有「plug」，文件末尾没有被截断的行。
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
        [1] * 4
        + [2] * 3
        + [3] * 3
        + [4] * 3
        + [5] * 2
        + [6] * 3
        + [7] * 3
        + [8] * 3
        + [9] * 3
        + [10] * 3
    )
    assert all("plug" not in entry["models"] for entry in read.entries[:27])
    assert not read.cut_line
