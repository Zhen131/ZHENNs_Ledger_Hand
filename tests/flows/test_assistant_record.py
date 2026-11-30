"""这个文件测助手在这台机器上留下的记录：一条里存什么，怎么加，怎么读，怎么清空。
每一条都是用编出来的结果走真的流程做出来的，文件都放在测试的临时文件夹里。
它存在是为了防几种出错。记录漏了内容或写错。文件越长越大。
读不了的文件被悄悄覆盖。改或删的买卖没存下改之前的样子。
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from ledger_hand.flows import assistant_record
from ledger_hand.flows.assistant_record import (
    RECORD_VERSION,
    Cleared,
    Kept,
    NotKept,
    RecordProblem,
    RecordRead,
    Unreadable,
    clear_record,
    entry_for,
    keep,
    read_record,
)
from ledger_hand.flows.conversation import AssistantChat, say
from ledger_hand.ledger.fake_ledger import FakeLedger
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE
from ledger_hand.ports import ToolCall, ToolReply
from tests.fakes.routed_model import RoutedModel
from tests.fakes.scripted_model import scripted_record
from tests.flows.scripted_flow import screened
from tests.flows.test_conversation_screenshot import (
    OTHER_UNIT,
    OTHER_UNIT_ROW,
    SHARES,
    SHARES_ROW,
    from_reading,
    typed,
)
from tests.folder_lock import allow_writing_on_windows, refuse_writing_on_windows

MODEL = "invented-model"


def an_entry(minutes: int = 0) -> dict[str, Any]:
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())
    return entry_for(said, words=SHARES, at=INVENTED_NOW + timedelta(minutes=minutes), model=MODEL)


def a_line(version: int = RECORD_VERSION, said: str = "invented") -> bytes:
    return json.dumps({"format_version": version, "said": said}).encode() + b"\n"


@pytest.fixture
def place(tmp_path: Path) -> Path:
    return tmp_path / "data" / "assistant-record.jsonl"


# --- 一条记录里存什么 -----------------------------------------------------------


def test_an_entry_holds_the_trade_sent_its_amounts_as_text_beside_its_own_money() -> None:
    """用户说在 IBKR 买了 2 股 MSFT、410 美元一股、手续费 1 美元，送出后留下一条记录。
    记录里有版本号、带时区的时刻、原话、走的路 `model`，数量、成交价、成交金额、手续费是文字。
    还有提议 proposal-1（`pending`）、模型和提示词版本，没有提醒；成交价 410 USD、手续费 1 USD。
    """
    entry = an_entry()

    assert entry["format_version"] == RECORD_VERSION
    assert entry["at"] == "2026-11-24T23:55:00+01:00"
    assert entry["said"] == SHARES
    assert entry["route"] == "model"
    assert entry["words_by"] == "program"
    (trade,) = entry["trades"]
    for name in ("quantity", "price", "total", "fee"):
        assert isinstance(trade[name], str)
    assert (trade["price"], trade["quote"], trade["fee"], trade["fee_asset"]) == (
        "410",
        "USD",
        "1",
        "USD",
    )
    assert entry["sent"] == [
        {"number": 1, "what": "record", "proposal": "proposal-1", "status": "pending"}
    ]
    assert entry["reminders"] == []
    assert entry["models"] == {
        "tools": MODEL,
        "vision": None,
        "plug": "local",
        "service": None,
        "address": None,
    }
    assert set(entry["prompts"]) == {"assistant", "screening", "extraction"}


def test_an_entry_holds_why_a_trade_was_not_sent() -> None:
    """用户说「用25U买了ETH」，数量的单位不是 ETH。
    这笔没送出，记录里写着原因 `quantity_in_other_unit`、资产 ETH、数量 25、单位 U。
    送出的是空，这一条的结局是 `nothing_to_send`。
    """
    said, _ = typed(OTHER_UNIT, [OTHER_UNIT_ROW], FakeLedger())

    entry = entry_for(said, words=OTHER_UNIT, at=INVENTED_NOW, model=MODEL)

    assert entry["left_out"] == [
        {
            "number": 1,
            "why": "quantity_in_other_unit",
            "asset": "ETH",
            "quantity": "25",
            "unit": "U",
        }
    ]
    assert entry["sent"] == []
    assert entry["endings"]["recorded"] == "nothing_to_send"


def test_each_tool_is_kept_with_its_arguments_as_given_numbers_as_text_and_those_dropped() -> None:
    """模型叫记账工具，参数是资产 BTC、数量 0.02（数字）、方向 buy。
    记录里这个工具的参数是原样的，数字写成文字 "0.02"，处理方式是 `taken`。
    这三个参数都被去掉了，记在 `dropped` 里。
    """
    call = ToolCall(
        name="propose_trade_add", arguments={"asset": "BTC", "quantity": 0.02, "side": "buy"}
    )
    model = RoutedModel(
        tools=[ToolReply(text="", calls=(call,), record=scripted_record())],
        screen=[screened()],
    )
    said = say(
        AssistantChat(),
        "invented words",
        model=model,
        ledger=FakeLedger(),
        now=INVENTED_NOW,
        zone=INVENTED_ZONE,
        max_steps=6,
    )

    entry = entry_for(said, words="invented words", at=INVENTED_NOW, model=MODEL)

    (step,) = entry["steps"]
    (kept,) = step["calls"]
    assert kept["tool"] == "propose_trade_add"
    assert kept["arguments"] == {"asset": "BTC", "quantity": "0.02", "side": "buy"}
    assert kept["handled"] == "taken"
    assert set(kept["dropped"]) == {"asset", "quantity", "side"}


def test_a_screenshots_entry_says_so_and_names_the_vision_model() -> None:
    """截图念出的字送进来，留下的记录标明是截图来的，走的路是 `screenshot`。
    话是念出的那段，没有模型的步骤，用的看图模型是 seeing，提示词里有 `reading`。
    """
    said, _ = from_reading(SHARES, [SHARES_ROW], FakeLedger())
    assert said.recorded is not None
    passage = said.recorded.progress.passage

    entry = entry_for(said, words=passage, at=INVENTED_NOW, model=MODEL, vision_model="seeing")

    assert entry["from_screenshot"] is True
    assert entry["route"] == "screenshot"
    assert entry["said"] == passage
    assert entry["steps"] == []
    assert entry["models"] == {
        "tools": MODEL,
        "vision": "seeing",
        "plug": "local",
        "service": None,
        "address": None,
    }
    assert "reading" in entry["prompts"]


def test_a_moment_without_an_offset_is_refused() -> None:
    """记录的时刻不带时区时，应该抛 `ValueError`，说明里提到 offset。"""
    said, _ = typed(SHARES, [SHARES_ROW], FakeLedger())

    with pytest.raises(ValueError, match="offset"):
        entry_for(said, words=SHARES, at=INVENTED_NOW.replace(tzinfo=None), model=MODEL)


# --- 加和读 ------------------------------------------------------------


def test_three_entries_make_three_lines_each_read_back_with_its_version(place: Path) -> None:
    """依次加三条，每次返回现在有几条（1、2、3）。文件正好三行。
    读回来三条，每条都带当前版本号，时刻也都对得上。
    """
    for minutes in range(3):
        assert keep(place, an_entry(minutes)) == Kept(minutes + 1)

    assert place.read_bytes().count(b"\n") == 3
    read = read_record(place)
    assert isinstance(read, RecordRead)
    assert [entry["format_version"] for entry in read.entries] == [RECORD_VERSION] * 3
    assert [entry["at"] for entry in read.entries] == [an_entry(m)["at"] for m in range(3)]


def test_no_file_reads_as_no_entries_and_makes_nothing(place: Path) -> None:
    """文件不存在时，读出来是没有记录，而且不会把数据文件夹建出来。"""
    assert read_record(place) == RecordRead(())
    assert not place.parent.exists()


@pytest.mark.parametrize(
    ("lines", "problem"),
    [
        ([a_line(), a_line(RECORD_VERSION + 1), a_line()], RecordProblem.NEWER_VERSION),
        ([a_line(), b"not an entry\n", a_line()], RecordProblem.LINE_NOT_READ),
        ([a_line(), b'{"said": "no version"}\n'], RecordProblem.LINE_NOT_READ),
        ([b'{"format_version": true}\n'], RecordProblem.LINE_NOT_READ),
        ([b"\xff\xfe\n"], RecordProblem.LINE_NOT_READ),
        ([a_line(), b"\n", a_line()], RecordProblem.LINE_NOT_READ),
    ],
    ids=["newer", "not json", "no version", "a true version", "not utf-8", "an empty line"],
)
def test_a_file_that_cannot_be_read_is_left_byte_for_byte_and_nothing_is_added(
    place: Path, lines: list[bytes], problem: RecordProblem
) -> None:
    """六种读不了的文件各跑一次：有一条版本比现在新；有一行不是 JSON；有一行没有版本号；
    版本号写成 true；有一行不是 UTF-8；中间夹着空行。第一种的原因是版本新，其余五种是有一行读不了。
    加记录返回「没加」，读返回读不了，都带原因，文件一个字节都没变。
    """
    place.parent.mkdir(parents=True)
    place.write_bytes(b"".join(lines))
    before = place.read_bytes()

    kept = keep(place, an_entry())
    read = read_record(place)

    assert isinstance(kept, NotKept)
    assert kept.problem is problem
    assert isinstance(read, Unreadable)
    assert read.problem is problem
    assert place.read_bytes() == before


def test_a_last_line_cut_half_way_is_passed_over_then_cut_off_before_the_next(
    place: Path,
) -> None:
    """文件末尾有一行写到一半。读的时候跳过它，只读到完整的那一条，并说最后一行断了。
    再加一条时，先把断的那截截掉，结果有 2 条，文件以换行结束，再读已经没有断行。
    """
    place.parent.mkdir(parents=True)
    whole = a_line(said="one")
    place.write_bytes(whole + b'{"format_version": 1, "sa')

    read = read_record(place)
    assert isinstance(read, RecordRead)
    assert [entry["said"] for entry in read.entries] == ["one"]
    assert read.cut_line

    assert keep(place, an_entry()) == Kept(2)

    data = place.read_bytes()
    assert data.startswith(whole)
    assert data.endswith(b"\n")
    again = read_record(place)
    assert isinstance(again, RecordRead)
    assert [entry["said"] for entry in again.entries] == ["one", SHARES]
    assert not again.cut_line


def test_beyond_the_most_kept_only_the_most_recent_stay_in_a_new_file(
    place: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """把最多留的条数改成 3，文件里已有三条，再加一条。
    只留最近三条，最旧的去掉。这是换成一个新文件完成的，文件夹里只剩这一个文件。
    """
    monkeypatch.setattr(assistant_record, "KEPT_AT_MOST", 3)
    place.parent.mkdir(parents=True)
    place.write_bytes(b"".join(a_line(said=str(n)) for n in range(3)))
    first_file = place.stat().st_ino

    assert keep(place, an_entry()) == Kept(3)

    read = read_record(place)
    assert isinstance(read, RecordRead)
    assert [entry["said"] for entry in read.entries] == ["1", "2", SHARES]
    assert place.stat().st_ino != first_file
    assert sorted(p.name for p in place.parent.iterdir()) == [place.name]


def test_the_most_kept_is_named_with_its_reason() -> None:
    """最多留的条数是 1000。"""
    assert assistant_record.KEPT_AT_MOST == 1000


def test_without_a_data_folder_nothing_is_added_and_it_says_so() -> None:
    """没有数据文件夹时，什么都不加，返回「没有数据文件夹」。"""
    assert keep(None, an_entry()) == NotKept(RecordProblem.NO_DATA_FOLDER)


@pytest.fixture
def locked(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    refuse_writing_on_windows(folder)  # Windows 不看文件夹上的写权限位，所以另外处理
    yield folder
    allow_writing_on_windows(folder)
    folder.chmod(stat.S_IRWXU)


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="the superuser writes anywhere"
)
def test_a_folder_that_cannot_be_written_says_so_and_makes_nothing(locked: Path) -> None:
    """文件夹写不进去时，返回「写不了」和原因，文件夹里什么都没留下。超级用户能随处写，所以这条不测。"""
    kept = keep(locked / "assistant-record.jsonl", an_entry())

    assert isinstance(kept, NotKept)
    assert kept.problem is RecordProblem.CANNOT_WRITE
    assert kept.detail
    assert list(locked.iterdir()) == []


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="the superuser writes anywhere"
)
def test_a_full_file_in_a_folder_that_cannot_be_written_is_left_as_it_is(
    locked: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """最多留的条数改成 1，文件已满，文件夹却写不进去。
    加记录时返回「写不了」，原来的那一行原样留着，文件夹里还是只有这一个文件。
    """
    monkeypatch.setattr(assistant_record, "KEPT_AT_MOST", 1)
    allow_writing_on_windows(locked)
    locked.chmod(stat.S_IRWXU)
    place = locked / "assistant-record.jsonl"
    place.write_bytes(a_line())
    locked.chmod(stat.S_IRUSR | stat.S_IXUSR)
    refuse_writing_on_windows(locked)  # Windows 不看文件夹上的写权限位，所以另外处理

    kept = keep(place, an_entry())

    assert isinstance(kept, NotKept)
    assert kept.problem is RecordProblem.CANNOT_WRITE
    assert place.read_bytes() == a_line()
    assert [p.name for p in locked.iterdir()] == [place.name]


# --- 清空 ------------------------------------------------------------------------


def test_clearing_deletes_the_file_even_one_that_cannot_be_read(place: Path) -> None:
    """清空会删掉文件，哪怕里面是版本比现在新、读不了的内容。再清一次返回「本来就没有」。"""
    place.parent.mkdir(parents=True)
    place.write_bytes(a_line(RECORD_VERSION + 1))

    assert clear_record(place) is Cleared.DELETED
    assert not place.exists()
    assert clear_record(place) is Cleared.NOTHING_THERE


# --- 改或删时存下买卖原来的样子（记录版本 11） ---------------------


def test_a_change_keeps_the_trade_after_and_before() -> None:
    """用户说把 9 月 25 号那笔 ADA 的平台改成 Binance。
    记录里是一条「改」：t-03，平台 Binance，另存着改之前的样子（平台 OKX、数量 640 等）。
    备注 small bet 不变，`before` 排在这一条的最后。
    """
    from tests.flows.test_editing import talk, update

    (said,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )

    entry = entry_for(said, words="把9月25号那笔ADA的平台改成Binance", at=INVENTED_NOW, model=MODEL)

    (change,) = entry["trades"]
    assert (change["kind"], change["trade"], change["platform"]) == ("change", "t-03", "Binance")
    assert change["before"] == {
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
    assert change["note"] == "small bet"
    assert list(change)[-1] == "before"


def test_a_deletion_keeps_the_trade_deleted() -> None:
    """用户说把 9 月 25 号那笔 ADA 删掉。记录里是一条「删」：t-03，
    并存着被删那笔的样子：资产 ADA、数量 640、成交价 0.2931、平台 OKX。
    """
    from tests.flows.test_editing import delete, talk

    (said,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])

    entry = entry_for(said, words="把9月25号那笔ADA删掉", at=INVENTED_NOW, model=MODEL)

    (deletion,) = entry["trades"]
    assert (deletion["kind"], deletion["trade"]) == ("delete", "t-03")
    before = deletion["before"]
    assert (before["asset"], before["quantity"], before["price"], before["platform"]) == (
        "ADA",
        "640",
        "0.2931",
        "OKX",
    )


def test_a_change_of_the_note_keeps_the_old_note_and_the_new() -> None:
    """把那笔 ADA 的备注改成 hello。
    记录里新备注是 hello，改之前的备注 small bet 存在 `before` 里。
    """
    from tests.flows.test_editing import talk, update

    (said,), _, _ = talk(
        "把9月25号那笔ADA的备注改成hello",
        steps=[update(period="9月25号", asset="ADA", field="note", new_value="hello")],
    )

    entry = entry_for(said, words="把9月25号那笔ADA的备注改成hello", at=INVENTED_NOW, model=MODEL)

    (change,) = entry["trades"]
    assert (change["kind"], change["note"], change["before"]["note"]) == (
        "change",
        "hello",
        "small bet",
    )


def test_a_deletion_keeps_the_note_of_the_trade_deleted() -> None:
    """删那笔 ADA 时，被删那笔的备注 small bet 存在 `before` 里。删除这一条自己没有备注。"""
    from tests.flows.test_editing import delete, talk

    (said,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])

    entry = entry_for(said, words="把9月25号那笔ADA删掉", at=INVENTED_NOW, model=MODEL)

    (deletion,) = entry["trades"]
    assert deletion["before"]["note"] == "small bet"
    assert "note" not in deletion


def test_a_trade_recorded_keeps_the_names_it_always_had() -> None:
    """记新买卖的那一条，买卖里仍然没有「备注」这个键，和以前一样。"""
    entry = an_entry()

    (trade,) = entry["trades"]
    assert "note" not in trade
