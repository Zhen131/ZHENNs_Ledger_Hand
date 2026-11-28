"""Tests of the golden record of version 11: the program reads it, and reads it beside 1 to 10.

The golden record of version 11 is a committed file of three invented
entries made by this program's own code at version 11, and never changed
afterwards: a trade recorded on the demo ledger, then a change of the
platform of the ADA buy of 25 September and a deletion of that trade, on
the invented book. Version 11 added "before" to a change's and a
deletion's line of "trades": the trade as the ledger held it, its note
among them, and the note of the trade after a change.

Remade once on 2026-11-28, before version 11 left its branch: the first
file had no note, and no copy of it was kept anywhere else.

- The file is still the bytes that were committed.
- The change's and the deletion's "before" is the trade as it was.
- An entry made now has the same names as the golden ones, in order, and
  so does its first line of "trades".
- A file holding entries of all eleven versions is read whole; no entry
  before version 11 has a "before".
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
# The digest of the file as committed. A golden sample is never changed.
GOLDEN_SHA256 = "79a5221dab1eefd74e3b688c9409564e75d4a3b3c5d6224a759855a52b05dd91"

RECORDED = "2026年11月19号16点在Binance买了1个ETH，成交价2650 USDT，手续费1 USDT"
CHANGED = "把9月25号那笔ADA的平台改成Binance"
DELETED = "把9月25号那笔ADA删掉"
# The ADA buy of 25 September in the invented book, as the ledger holds it.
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
    """The three things said, each in a chat of its own, as the golden file was made."""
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
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_eleven() -> None:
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
    made = [entry_now(words, said) for words, said in made_now()]
    entries = _read(GOLDEN).entries

    assert RECORD_VERSION == 11
    for entry, now in zip(entries, made, strict=True):
        assert list(entry) == list(now)
        (golden_trade,) = entry["trades"]
        (trade_now,) = now["trades"]  # type: ignore[misc]
        assert list(golden_trade) == list(trade_now)


def test_a_file_with_entries_of_all_eleven_versions_is_read_whole(tmp_path: Path) -> None:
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
