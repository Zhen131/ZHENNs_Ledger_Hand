"""这个文件测助手记录文件第 8 版的黄金样例。
程序要读得懂它，并且能和第 1 到 7 版的记录接在一个文件里一起读。
样例是 3 条编的记录，都是用欧元付的买入。
前两条买 KO，成交价分别写「美元」「美金」；第三条买 BTC，成交价是 USDT。
第 8 版加了「rates」这一项。样例文件提交后不再改。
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
from tests.flows.test_paid_apart_examples import E1, E1_ROW, E3, E3_ROW, one

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v8.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in (1, 2, 3, 4, 5, 6, 7)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "4af704574164d1356939abc88b75aec46aaafc6b1fa8cfd9c619774faeaeedca"

COIN = "今天上午10点花了95欧元买了0.001个BTC，价格98000 USDT，手续费0"
COIN_ROW = {
    "side": "buy",
    "coin": "BTC",
    "quantity": "0.001个BTC",
    "price": "98000 USDT",
    "total": "95欧元",
    "fee": "0",
    "time": "今天上午10点",
}


def made_now() -> list[tuple[str, Said]]:
    """这个函数把 3 句话各对一本账本说一遍，和造样例文件时一样。"""
    return [
        (E1, one(E1, E1_ROW, books.jia())),
        (E3, one(E3, E3_ROW, books.jia())),
        (COIN, one(COIN, COIN_ROW, books.jia())),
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


def test_the_current_code_reads_every_entry_of_version_eight() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 8 的记录。
    每条的「rates」各 1 项。第 1 条汇率 1.0859375、USD、付 EUR、说的成交价 69.5。
    第 2 条的 `guessed_from.trade` 是 `t-ko`；第 3 条汇率 1.0315789474、USDT。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [8, 8, 8]
    (named,) = entries[0]["rates"]
    assert (named["rate"], named["money"], named["paid"], named["said_price"]) == (
        "1.0859375",
        "USD",
        "EUR",
        "69.5",
    )
    assert named["guessed_from"] is None
    assert (named["reference"]["rate"], named["reference"]["asset"]) == ("1.0859", "AAPL")
    (guessed,) = entries[1]["rates"]
    assert guessed["guessed_from"]["trade"] == "t-ko"
    (coin,) = entries[2]["rates"]
    assert (coin["rate"], coin["money"], coin["reference"]) == ("1.0315789474", "USDT", None)


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """用同样 3 句话现在造出的记录，字段名和顺序应该和样例每条的一样。
    「rates」每项的字段名也一样，只是现在多了后来版本加的「ledger_rate」。
    第 1 条的「rates」，去掉「ledger_rate」后内容也一样。
    """
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == list(now)
        assert [list(rate) for rate in entry["rates"]] == [  # type: ignore[union-attr]
            [name for name in rate if name != "ledger_rate"]
            for rate in now["rates"]  # type: ignore[attr-defined]
        ]
    assert entries[0]["rates"] == [
        {name: value for name, value in rate.items() if name != "ledger_rate"}
        for rate in made[0]["rates"]  # type: ignore[attr-defined]
    ]


def test_a_file_with_entries_of_all_eight_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 8 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、
    5 的 2 条、6 的 3 条、7 的 3 条、8 的 3 条。前 21 条没有「rates」，文件末尾没有被截断的行。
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
        [1] * 4 + [2] * 3 + [3] * 3 + [4] * 3 + [5] * 2 + [6] * 3 + [7] * 3 + [8] * 3
    )
    assert all("rates" not in entry for entry in read.entries[:21])
    assert not read.cut_line
