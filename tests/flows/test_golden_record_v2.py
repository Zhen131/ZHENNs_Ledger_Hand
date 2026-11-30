"""这个文件测助手记录文件第 2 版的黄金样例。
程序要读得懂它，现在造的记录也要和它同名同字段。
第 2 版（2026-11-25）起，发出买卖的那条记录里，每笔发出的买卖各有一行「sent」。
这一行写它在话里的序号，和它自己的提案，或账本拒绝它的代码。
样例是 3 条编的记录：一次发出两笔、账本收了一笔，一笔美元买的股票，一次删除。
它存在是为了防记录的内容变了却没升版本、没换样例。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import (
    RecordRead,
    entry_for,
    read_record,
)
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_conversation_screenshot import SHARES, SHARES_ROW, typed

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v2.jsonl"
VERSION_ONE = Path(__file__).parent / "golden" / "assistant-record-v1.jsonl"
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "923f100d865de4a06f24a886f57102e7a8877efa698185c9a8017bcc3eaef9a7"


def golden() -> RecordRead:
    """这个函数读黄金样例，返回读出的结果。"""
    read = read_record(GOLDEN)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_two() -> None:
    """现在的程序读样例，应该读出 3 条记录，格式版本都是 2。
    结局依次是只发出一部分、已发出、没有记账结局；第 3 条的修改结局是已发出。
    """
    read = golden()

    assert [entry["format_version"] for entry in read.entries] == [2, 2, 2]
    assert [entry["endings"]["recorded"] for entry in read.entries] == [
        "partly_sent",
        "sent",
        None,
    ]
    assert read.entries[2]["endings"]["edited"] == "sent"


def test_two_trades_sent_at_once_keep_a_line_each_the_one_turned_down_with_its_code() -> None:
    """一次发出两笔，每笔各有一行「sent」。
    第 1 笔等确认，第 2 笔被账本拒绝，写着拒绝的代码「卖出多于持仓」。
    另两条是一笔等确认的记账，和一笔等确认的删除（没有序号）。
    """
    partly, shares, deleted = golden().entries

    assert partly["sent"] == [
        {"number": 1, "what": "record", "proposal": "proposal-1", "status": "pending"},
        {
            "number": 2,
            "what": "record",
            "proposal": None,
            "status": "refused",
            "code": "sells_more_than_held",
        },
    ]
    assert [trade["asset"] for trade in partly["trades"]] == ["BTC", "ETH"]
    assert shares["sent"] == [
        {"number": 1, "what": "record", "proposal": "proposal-1", "status": "pending"}
    ]
    assert deleted["sent"] == [
        {"number": None, "what": "delete", "proposal": "proposal-1", "status": "pending"}
    ]


def test_an_entry_of_version_two_keeps_every_name_an_entry_of_version_three_has() -> None:
    """现在造出的记录，字段名和顺序应该和第 2 版样例里每条的一样。
    后来版本加的字段不算。买卖和「sent」那一行的字段名也要一样。
    """
    # 第 3 版只加了「read_as」，没有别的。
    # 现在造出的记录的字段名，在第 3 版黄金样例的测试里再核对。
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())
    made = entry_for(said, words=SHARES, at=INVENTED_NOW, model="invented-model")
    entries = golden().entries

    for entry in entries:
        assert list(entry) == [
            name
            for name in made
            if name not in ("read_as", "asset_picks", "ledger", "marks", "manual", "cash", "rates")
        ]
    assert list(entries[1]["trades"][0]) == list(made["trades"][0])
    assert list(entries[1]["sent"][0]) == list(made["sent"][0])


def test_a_file_of_both_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 版样例后面接上第 2 版样例，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条。
    """
    both = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(VERSION_ONE, both)
    with both.open("ab") as file:
        file.write(GOLDEN.read_bytes())

    read = read_record(both)

    assert isinstance(read, RecordRead)
    assert [entry["format_version"] for entry in read.entries] == [1, 1, 1, 1, 2, 2, 2]
