"""这个文件测助手记录文件第 6 版的黄金样例。
程序要读得懂它，并且能和第 1 到 5 版的记录接在一个文件里一起读。
样例是 3 条编的记录。
一笔 ETH 买入带三种标记；一笔 ADA 买入没有标记；
一笔 ETH 买入的成交价和市场价币种不同。
第 6 版加了「marks」这一项。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from decimal import Decimal
from pathlib import Path

from ledger_hand.flows.assistant_record import RECORD_VERSION, RecordRead, entry_for, read_record
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.demo_book import DEMO_ASSETS, DEMO_TRADES, demo_ledger
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_marks_examples import send

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v6.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in (1, 2, 3, 4, 5)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "e65a4479a49896763c4320fb82c11b11171d4379a1ccaeb7e2c29178cab0f7ab"

THREE_KINDS = (
    "今天上午10点花了30美金买了ETH，均价240，手续费0",
    {
        "side": "buy",
        "coin": "ETH",
        "total": "30美金",
        "price": "240",
        "fee": "0",
        "time": "今天上午10点",
    },
)
NO_MARK = (
    "今天上午10点买了100个ADA，价格5 USDT，共500 USDT，手续费0",
    {
        "side": "buy",
        "coin": "ADA",
        "quantity": "100个ADA",
        "price": "5 USDT",
        "total": "500 USDT",
        "fee": "0",
        "time": "今天上午10点",
    },
)
OTHER_MONEY = (
    "今天上午10点买了0.1个ETH，成交价2600 USDT，手续费0",
    {
        "side": "buy",
        "coin": "ETH",
        "quantity": "0.1个ETH",
        "price": "2600 USDT",
        "fee": "0",
        "time": "今天上午10点",
    },
)


def priced_in_dollars() -> FakeLedger:
    """这个函数造出演示账本，ETH 的市场价只有美元这一种。"""
    return FakeLedger(
        assets=DEMO_ASSETS, trades=DEMO_TRADES, prices={("ETH", "USD"): Decimal("2700")}
    )


def made_now() -> list[tuple[str, Said]]:
    """这个函数把 3 句话各对一本账本说一遍，和造样例文件时一样。"""
    made = []
    for (words, cells), ledger in (
        (THREE_KINDS, demo_ledger()),
        (NO_MARK, demo_ledger()),
        (OTHER_MONEY, priced_in_dollars()),
    ):
        said, _ = send(words, cells, ledger=ledger)
        made.append((words, said))
    return made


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


def test_the_current_code_reads_every_entry_of_version_six() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 6 的记录。
    第 1 条的标记依次是三种，第 2 条没有标记，第 3 条只有 1 个。
    三条的成交价核对结论依次是 far、no_market_price、other_money。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [6, 6, 6]
    kinds = [[mark["kind"] for mark in entry["marks"][0]["marks"]] for entry in entries]
    assert kinds == [["computed", "suspicious", "inferred"], [], ["computed"]]
    checks = [entry["marks"][0]["price_check"]["verdict"] for entry in entries]
    assert checks == ["far", "no_market_price", "other_money"]
    assert [entry["marks"][0]["empty"] for entry in entries] == [[], [], []]


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """用同样 3 句话现在造出的记录，字段名和顺序应该和样例每条的一样。
    后来版本加的「manual」「cash」「rates」不算。
    「marks」和它里面的成交价核对的字段名也一样，第 1 条的「marks」内容也一样。
    """
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    # 第 7 版只加了「manual」和「cash」，没有别的。
    # 现在造出的记录的字段名，在第 7 版黄金样例的测试里再核对。
    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == [name for name in now if name not in ("manual", "cash", "rates")]
        assert list(entry["marks"][0]) == list(now["marks"][0])  # type: ignore[index]
        assert list(entry["marks"][0]["price_check"]) == list(now["marks"][0]["price_check"])  # type: ignore[index]
    assert entries[0]["marks"] == made[0]["marks"]


def test_a_file_with_entries_of_all_six_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 6 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、5 的 2 条、6 的 3 条。
    前 15 条没有「marks」，文件末尾没有被截断的行。
    """
    place = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(EARLIER[0], place)
    with place.open("ab") as out:
        for earlier in EARLIER[1:]:
            out.write(earlier.read_bytes())
        out.write(GOLDEN.read_bytes())

    read = _read(place)

    versions = [entry["format_version"] for entry in read.entries]
    assert versions == [1] * 4 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 2 + [6] * 3
    assert all("marks" not in entry for entry in read.entries[:15])
    assert not read.cut_line
