"""这个文件测助手记录文件第 1 版的黄金样例。
程序现在还要读得懂它，往它的副本里加记录也不能坏。
黄金样例是提交进仓库的文件，里面 4 条记录是第 1 版造的，之后一个字节也没改过。
测试不改原文件，加记录只往临时文件夹里的副本加。
它存在是为了防止改了记录格式，却读不了用户手里的老记录。
记录里的内容都是编的。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from ledger_hand.flows.assistant_record import (
    Kept,
    RecordRead,
    entry_for,
    keep,
    read_record,
)
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW
from tests.flows.test_conversation_screenshot import SHARES, SHARES_ROW, typed

GOLDEN = Path(__file__).parent / "golden" / "assistant-record-v1.jsonl"
# 这个文件提交时的摘要（SHA-256）。黄金样例永远不改。
GOLDEN_SHA256 = "f75426f37e96b704e3ec81df835594e5962c46a4b5f43c8fc8359ab2659aab29"


def copy_of(folder: Path) -> Path:
    """这个函数把黄金样例抄进临时文件夹，返回副本的位置。"""
    target = folder / "assistant-record.jsonl"
    shutil.copyfile(GOLDEN, target)
    return target


def read_copy(folder: Path) -> RecordRead:
    """这个函数读黄金样例的副本，返回读出的结果。"""
    read = read_record(copy_of(folder))
    assert isinstance(read, RecordRead)
    return read


def test_the_file_is_still_the_bytes_that_were_committed() -> None:
    """黄金样例文件的 SHA-256，应该仍是提交时记下的那个值。"""
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256


def test_the_current_code_reads_every_entry_of_version_one(tmp_path: Path) -> None:
    """现在的程序读副本，应该读出 4 条记录，没有被截断的最后一行。
    四条的格式版本都是 1。
    走的路线依次是模型、模型、截图、模型，话由谁写依次是程序、问题、程序、模型。
    """
    read = read_copy(tmp_path)

    assert len(read.entries) == 4
    assert not read.cut_line
    assert [entry["format_version"] for entry in read.entries] == [1, 1, 1, 1]
    assert [entry["route"] for entry in read.entries] == ["model", "model", "screenshot", "model"]
    assert [entry["words_by"] for entry in read.entries] == [
        "program",
        "question",
        "program",
        "model",
    ]


def test_the_first_entry_holds_a_trade_left_out_a_reminder_and_a_share_in_dollars(
    tmp_path: Path,
) -> None:
    """第 1 条记录里应该有：一笔没发的买卖（25 U 买 ETH，数量用了别的单位）、一条提醒。
    还有一笔 MSFT 按 USD 记的买卖（成交价 410、手续费 1 USD）、一条等确认的提案。
    以及调用的工具和用到的模型名。
    """
    first = read_copy(tmp_path).entries[0]

    assert first["left_out"] == [
        {
            "number": 1,
            "why": "quantity_in_other_unit",
            "asset": "ETH",
            "quantity": "25",
            "unit": "U",
        }
    ]
    assert first["reminders"] == ["numbers_left_over"]
    (trade,) = first["trades"]
    assert (trade["asset"], trade["price"], trade["quote"], trade["fee"], trade["fee_asset"]) == (
        "MSFT",
        "410",
        "USD",
        "1",
        "USD",
    )
    assert first["sent"] == [{"proposal": "proposal-1", "what": "record", "status": "pending"}]
    assert first["steps"][0]["calls"][0]["tool"] == "propose_trade_add"
    assert first["models"] == {"tools": "qwen2.5:7b", "vision": None}


def test_the_other_entries_hold_a_question_a_screenshot_and_the_models_answer(
    tmp_path: Path,
) -> None:
    """后三条记录各是一样东西。
    第 2 条是程序提的一个问题（在追问，没发出）。
    第 3 条是一次截图（用到读图的模型和提示词）。第 4 条是模型自己写的一句回答。
    """
    _, question, screenshot, answer = read_copy(tmp_path).entries

    assert question["question_by"] == "program"
    assert question["endings"]["recorded"] == "asking"
    assert question["sent"] == []
    assert screenshot["from_screenshot"] is True
    assert screenshot["models"] == {"tools": "qwen2.5:7b", "vision": "qwen3-vl:8b"}
    assert "reading" in screenshot["prompts"]
    assert answer["endings"]["turn"] == "answered"
    assert answer["reply"] == "I can look that up in the ledger for you."


def test_an_entry_of_version_one_keeps_every_name_an_entry_of_version_two_has() -> None:
    """现在造出的记录，字段名和顺序应该和第 1 版样例里每条的一样。
    后来版本加的字段不算。
    """
    # 第 2 版改的是「sent」每一行放什么，记录的字段名没变。
    # 现在造出的记录的字段名，在第 2 版黄金样例的测试里再核对。
    golden = read_record(GOLDEN)
    assert isinstance(golden, RecordRead)
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())
    made = entry_for(said, words=SHARES, at=INVENTED_NOW, model="invented-model")

    for entry in golden.entries:
        assert list(entry) == [
            name
            for name in made
            if name not in ("read_as", "asset_picks", "ledger", "marks", "manual", "cash", "rates")
        ]


def test_adding_to_a_copy_keeps_the_golden_entries_as_they_were(tmp_path: Path) -> None:
    """往副本里再加一条记录。
    应该共 5 条，副本的开头仍是黄金样例的原样，样例文件本身不变。
    """
    place = copy_of(tmp_path)
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())

    kept = keep(place, entry_for(said, words=SHARES, at=INVENTED_NOW, model="invented-model"))

    assert kept == Kept(5)
    assert place.read_bytes().startswith(GOLDEN.read_bytes())
    assert hashlib.sha256(GOLDEN.read_bytes()).hexdigest() == GOLDEN_SHA256
