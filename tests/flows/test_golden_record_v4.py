"""这个文件测助手记录文件第 4 版的黄金样例。
程序要读得懂它，并且能和第 1 到 3 版的记录接在一个文件里一起读。
样例是对着演示账本造的 3 条编的记录。
一条是用中文名说的股票，由模型从账本清单里挑出来并发出。一条是模型说清单里没有，被追问。
一条是用代码说的股票，没有交给模型。第 4 版加了「asset_picks」这一项。样例文件提交后不再改。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from ledger_hand.flows import conversation
from ledger_hand.flows.assistant_record import (
    RECORD_VERSION,
    RecordRead,
    entry_for,
    read_record,
)
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.scripted_flow import copied
from tests.flows.test_conversation_asset_pick import model_for, pick, row_of, said_as, talk

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v4.jsonl"
EARLIER = [
    Path(__file__).parent / "golden" / f"assistant-record-v{number}.jsonl" for number in (1, 2, 3)
]
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "06065e7727572dd7adc8a129b73d30df522783748dd8f429777170661ab8f438"


@pytest.fixture(autouse=True)
def _picking_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """这个固定装置打开助手的挑选资产这一步，并关掉公司名表。
    默认两样都是关的，这些测试要先打开挑选才能试它。
    """
    monkeypatch.setattr(conversation, "ASSISTANT_PICKS_ASSETS", True)
    # 程序自带的公司名表会抢在模型之前认出这些名字。
    # 这里把它关掉，这些测试要测的挑选这一步才会走到。
    monkeypatch.setattr(conversation, "ASSISTANT_NAME_TABLE", False)


def _read(place: Path) -> RecordRead:
    """这个函数读指定位置的记录文件，返回读出的结果。"""
    read = read_record(place)
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_four() -> None:
    """现在的程序读样例，应该读出 3 条格式版本都是 4 的记录。
    第 1 条挑中了 MSFT，买卖记成 MSFT，挑选记录里有原词「微软的股票」，提示词版本是 asset-pick-1。
    第 2 条是清单里没有「特斯拉」，在追问。第 3 条没有挑选记录。
    """
    entries = _read(GOLDEN).entries

    assert [entry["format_version"] for entry in entries] == [4, 4, 4]
    taken, missed, plain = entries
    assert taken["asset_picks"] == [
        {"word": "微软的股票", "said": "微软", "code": "MSFT", "picked": True, "miss": None}
    ]
    assert taken["trades"][0]["asset"] == "MSFT"
    assert taken["prompts"]["asset_pick"] == "asset-pick-1"
    assert missed["asset_picks"] == [
        {"word": "特斯拉", "said": "特斯拉", "code": "", "picked": False, "miss": "none_on_list"}
    ]
    assert missed["endings"]["recorded"] == "asking"
    assert plain["asset_picks"] == []
    assert "asset_pick" not in plain["prompts"]


def test_an_entry_made_now_has_the_names_of_the_golden_ones() -> None:
    """现在造出的记录，字段名和顺序应该和第 4 版样例里每条的一样。
    后来版本加的字段不算。挑选记录和买卖的字段名也要一样。
    同时确认现在的记录版本号是 11。
    """
    words = said_as("微软的股票")
    (said,) = talk(model_for(words, [row_of("微软的股票")], picks=[pick("微软", "MSFT")]), words)
    made = entry_for(said, words=words, at=INVENTED_NOW, model="invented-model")
    entries = _read(GOLDEN).entries

    # 第 5 版只加了「ledger」，没有别的。
    # 现在造出的记录的字段名，在第 5 版黄金样例的测试里再核对。
    assert RECORD_VERSION == 11
    for entry in entries:
        assert list(entry) == [
            name for name in made if name not in ("ledger", "marks", "manual", "cash", "rates")
        ]
    assert list(entries[0]["asset_picks"][0]) == list(made["asset_picks"][0])
    assert list(entries[0]["trades"][0]) == list(made["trades"][0])


def test_a_file_with_entries_of_all_four_versions_is_read_whole(tmp_path: Path) -> None:
    """第 1 到 4 版样例首尾相接放进一个文件，应该整个读完。
    格式版本依次是 1 的 4 条、2 的 3 条、3 的 3 条、4 的 3 条。
    前 10 条没有「asset_picks」，文件末尾没有被截断的行。
    """
    place = tmp_path / "assistant-record.jsonl"
    shutil.copyfile(EARLIER[0], place)
    with place.open("ab") as out:
        for earlier in EARLIER[1:]:
            out.write(earlier.read_bytes())
        out.write(GOLDEN.read_bytes())

    read = _read(place)

    assert [entry["format_version"] for entry in read.entries] == [
        1,
        1,
        1,
        1,
        2,
        2,
        2,
        3,
        3,
        3,
        4,
        4,
        4,
    ]
    assert all("asset_picks" not in entry for entry in read.entries[:10])
    assert not read.cut_line


def test_an_answer_keeps_no_pick_the_start_kept() -> None:
    """第一句挑中了 MSFT 但没说手续费，用户再答「1美元」。
    第一句的记录里有挑选记录（MSFT），答话那一条的记录里没有。
    """
    words = "2026年11月20号14:30在IBKR买了2股微软，100美元一股"
    no_fee = row_of("微软") | {"fee": ""}
    model = model_for(words, [no_fee], picks=[pick("微软", "MSFT")], answers=[copied("1美元")])
    first, last = talk(model, words, "1美元")

    begun = entry_for(first, words=words, at=INVENTED_NOW, model="invented-model")
    answered = entry_for(last, words="1美元", at=INVENTED_NOW, model="invented-model")

    assert [found["code"] for found in begun["asset_picks"]] == ["MSFT"]
    assert answered["asset_picks"] == []
