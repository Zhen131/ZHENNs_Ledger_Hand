"""这个文件测「每次读回复的记录」。
记录里写每次调用读到哪些原话、各对应哪份草稿，以及怎么还原回来。

一段话先被切成几段时，草稿来自好几次回复。
只看最后一次回复，会漏掉前面几段的原话，所以成绩行里另存一份 `reads`。
大部分测试用手算的例子测 `reads_of` 和 `copied_from_reads`。
另有一条查每个已提交的成绩文件：每行读出的原话要和 `copied` 一样，有 `reads` 的行也查还原。
这里不调用模型。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.reads import copied_from_reads, reads_of
from evals.records import produced_from_line, read_results
from evals.run import RESULTS_DIR
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.splitting import CallStep, Purpose
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord
from tests.extraction.scripted_runs import row, table

RUNS = sorted(RESULTS_DIR.glob("*.jsonl")) if RESULTS_DIR.is_dir() else []
WHOLE = CallStep(Purpose.EXTRACT, None)
SPLIT = CallStep(Purpose.SPLIT, None)


def reply(text: str) -> ModelReply:
    """造一条只带文字的假模型回复。"""
    record = ReplyRecord(
        model="x",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.STOPPED,
    )
    return ModelReply(text=text, record=record)


def test_one_call_after_an_unreadable_reply_gives_the_rows_of_the_last_reply() -> None:
    """第一次回复读不出来，第二次回复有三行（其中一行是空的），草稿取自第二次。

    记录里第一次没有行也没有草稿；第二次留下两个非空行，草稿位置是 0 和 1，还原出两份原话。
    """
    rows = table(row(side="buy", coin="ETH", quantity="1 ETH"), row(), row(coin="SOL"))

    reads = reads_of([reply("not json"), reply(rows)], [WHOLE, WHOLE], [1])

    assert reads == [
        {"call": 0, "step": "extract", "segment": None, "rows": None, "drafts": []},
        {
            "call": 1,
            "step": "extract",
            "segment": None,
            "rows": [{"coin": "ETH", "quantity": "1 ETH"}, {"coin": "SOL"}],
            "drafts": [0, 1],
        },
    ]
    assert copied_from_reads(reads) == (
        {Field.COIN: "ETH", Field.QUANTITY: "1 ETH"},
        {Field.COIN: "SOL"},
    )


def test_segments_give_their_rows_in_turn_and_the_split_none() -> None:
    """先切段，再各段抽取：切段那次不带草稿，两段依次得到草稿 0、1 和草稿 2。

    三份草稿的币种依次是 ETH、BTC、SOL。
    """
    first = table(row(coin="ETH"), row(coin="BTC"))
    second = table(row(coin="SOL"))
    steps = [SPLIT, CallStep(Purpose.EXTRACT, 0), CallStep(Purpose.EXTRACT, 1)]

    reads = reads_of([reply('{"trades": []}'), reply(first), reply(second)], steps, [1, 2])

    assert reads[0] == {"call": 0, "step": "split", "segment": None}
    assert [entry["drafts"] for entry in reads[1:]] == [[0, 1], [2]]
    assert [cells[Field.COIN] for cells in copied_from_reads(reads)] == ["ETH", "BTC", "SOL"]


def test_replies_the_drafts_were_not_made_from_give_no_draft() -> None:
    """草稿不是取自某次回复时，那次回复在记录里没有草稿位置，还原时也不算。

    例如两次抽取里只有第二次（SOL）出了草稿，还原出来只有这一份。
    """
    steps = [CallStep(Purpose.EXTRACT, 0), WHOLE]

    reads = reads_of([reply(table(row(coin="ETH"))), reply(table(row(coin="SOL")))], steps, [1])

    assert reads[0]["drafts"] == []
    assert copied_from_reads(reads) == ({Field.COIN: "SOL"},)


def test_no_draft_gives_no_phrases() -> None:
    """没有草稿时，还原出来的原话是空的。

    两种情形都测：空记录；只有一次读不出来的回复，且没有草稿取自它。
    """
    assert copied_from_reads([]) == ()
    assert copied_from_reads(reads_of([reply("no")], [WHOLE], [])) == ()


@pytest.mark.parametrize(
    "reads",
    [
        "not a list",
        [{"call": 0, "rows": [{"coin": "A"}], "drafts": [1]}],
        [{"call": 0, "rows": [{"coin": "A"}, {"coin": "B"}], "drafts": [0]}],
    ],
)
def test_a_record_that_does_not_count_the_drafts_from_0_is_refused(reads: object) -> None:
    """三种坏记录都报 `ValueError`，原因各不相同。

    不是列表；草稿位置只有 1、缺了 0；一次调用有两行，却只有一个草稿位置。
    """
    with pytest.raises(ValueError):
        copied_from_reads(reads)


def test_a_step_is_needed_for_every_reply() -> None:
    """有一条回复却没有给它的步骤时，报 `ValueError`。"""
    with pytest.raises(ValueError):
        reads_of([reply("x")], [], [])


@pytest.mark.parametrize("path", RUNS, ids=lambda path: path.name)
def test_a_committed_line_holds_the_phrases_its_record_gives_one_per_draft(path: Path) -> None:
    """对每个已提交的成绩文件的每一句：读出的原话等于 `copied` 里写的，一份草稿一项。

    有 `reads` 的行，从它还原的原话也等于 `copied`，份数等于草稿数。
    """
    for line in read_results(path).sentences:
        copied = line.get("copied") or []
        as_written = tuple(
            {Field(name): text for name, text in entry.items()}
            for entry in copied  # type: ignore[union-attr]
        )
        produced = produced_from_line(line)
        assert produced.copied == as_written, line["id"]
        if "reads" in line:
            assert copied_from_reads(line["reads"]) == as_written
            assert len(as_written) == len(produced.drafts), line["id"]
