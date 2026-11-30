"""这个文件测助手记录文件第 11 版的黄金样例。
程序要读得懂它，并且能和第 1 到 10 版的记录接在一个文件里一起读。
样例是 3 条编的记录。
一条对演示账本记一笔买入。一条把 9月25号那笔 ADA 的平台改成 Binance。
一条删掉这笔 ADA。
第 11 版给修改和删除的「trades」行加了「before」，写着账本里原来的样子，包括备注。
2026-11-28 重做过一次样例，因为第一版没带备注。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import RECORD_VERSION, RecordRead, entry_for, read_record
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.standing import LedgerKind
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_cards_examples import one
from tests.flows.test_editing import delete, talk, update

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v11.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl"
    for number in range(1, 11)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "79a5221dab1eefd74e3b688c9409564e75d4a3b3c5d6224a759855a52b05dd91"

RECORDED = "2026年11月19号16点在Binance买了1个ETH，成交价2650 USDT，手续费1 USDT"
CHANGED = "把9月25号那笔ADA的平台改成Binance"
DELETED = "把9月25号那笔ADA删掉"
# 编出来的账本里 9月25号那笔 ADA 买入，账本里原来的样子。
ADA_BEFORE = {
    "occurred": "2026-09-25T20:37:00+02:00",
    "side": "buy",
    "asset": "ADA",
    "quantity": "640",
    "price": "0.2931",
    "total": "187.584",
    "quote": "USDT",
    "fee": "0.64",
    "fee_asset": "ADA",
    "platform": "OKX",
    "note": "small bet",
}


def made_now() -> list[tuple[str, Said]]:
    """这个函数用现在的程序把这三句话各说一遍，每句话在各自的聊天里，返回话和回应。"""
    recorded = one(
        RECORDED,
        {
            "side": "buy",
            "coin": "ETH",
            "quantity": "1个ETH",
            "price": "2650 USDT",
            "fee": "1 USDT",
            "time": "2026年11月19号16点",
            "platform": "Binance",
        },
    )
    (changed,), _, _ = talk(
        CHANGED,
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )
    (deleted,), _, _ = talk(DELETED, steps=[delete(period="9月25号", asset="ADA")])
    return [(RECORDED, recorded), (CHANGED, changed), (DELETED, deleted)]


def entry_now(words: str, said: Said) -> dict[str, object]:
    """这个函数把一次回应造成现在版本的记录，账本用演示账本，模型是本机的 qwen2.5:7b。"""
    return entry_for(
        said,
        words=words,
        at=INVENTED_NOW,
        model="qwen2.5:7b",
        ledger=LedgerKind.DEMO,
        plug="local",
        address="http://127.0.0.1:11434",
    )


def _read(place: Path) -> RecordRead:
    """这个函数读指定位置的记录文件，返回读出的结果。"""
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_eleven() -> None:
    """读样例应该得到 3 条格式版本都是 11 的记录，买入那条没有「before」。
    修改那条写明改成 Binance，备注仍是「small bet」，「before」是原来的那笔 ADA。
    删除那条的「before」也是原来的那笔 ADA。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [11, 11, 11]
    (recorded,) = entries[0]["trades"]
    assert "before" not in recorded
    (changed,) = entries[1]["trades"]
    assert (changed["kind"], changed["trade"], changed["platform"]) == ("change", "t-03", "Binance")
    assert changed["note"] == "small bet"
    assert changed["before"] == ADA_BEFORE
    (deleted,) = entries[2]["trades"]
    assert deleted == {"kind": "delete", "trade": "t-03", "before": ADA_BEFORE}


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """现在造出的记录，字段名和顺序应该和第 11 版样例里每条的一样。
    每条里那一行「trades」的字段名也要一样。同时确认现在的记录版本号是 11。
    """
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == list(now)
        (golden_trade,) = entry["trades"]
        (trade_now,) = now["trades"]  # type: ignore[misc]
        assert list(golden_trade) == list(trade_now)


def test_a_file_with_entries_of_all_eleven_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 11 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条、5 的 2 条，之后 6 到 11 版各 3 条。
    前 30 条的「trades」行里没有「before」，文件末尾没有被截断的行。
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
        + [11] * 3
    )
    assert not any(
        "before" in trade for entry in read.entries[:30] for trade in entry.get("trades", [])
    )
    assert not read.cut_line
