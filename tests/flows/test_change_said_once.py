"""Tests of a change or a deletion sent: the reply says it once, the table lays out the trade.

The reply of a change or a deletion sent is its sentence and what the
trade was found by; the trade before and after, or the trade to delete,
is laid out in the page's table under it, as a recording's figures are,
and printed by the try-out script. Lines added after (a vague money taken,
what else was not done) follow as before. A scripted model stands in;
every sentence is invented.
"""

from __future__ import annotations

from ledger_hand.assistant.edit_words import change_lines
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ui.assistant_tables import CHANGED_MARK, change_rows
from tests.flows.test_editing import calls, delete, talk, update

FOUND_BY_ADA = ["Found by:", "  Time: 2026-09-25", "  Asset: ADA", "  Side: buys and sells"]


def test_e1_a_change_sent_says_its_sentence_and_what_it_was_found_by() -> None:
    (said,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )

    assert said.reply.splitlines() == [
        "I asked the ledger to change this trade. It waits there as proposal-1 until you "
        "confirm it; nothing changes before that.",
        *FOUND_BY_ADA,
    ]


def test_e2_a_deletion_sent_says_its_sentence_and_what_it_was_found_by() -> None:
    (said,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])

    assert said.reply.splitlines() == [
        "I asked the ledger to delete this trade. It waits there as proposal-1 until you "
        "confirm it; nothing is deleted before that.",
        *FOUND_BY_ADA,
    ]


def test_e3_a_vague_money_taken_is_said_after_what_it_was_found_by() -> None:
    (said,), _, _ = talk(
        "把8月12号那笔MSFT的手续费改成2美金",
        steps=[update(period="8月12号", asset="MSFT", field="fee", new_value="2美金")],
        ledger=demo_ledger(),
    )

    lines = said.reply.splitlines()
    assert lines[0].startswith("I asked the ledger to change this trade.")
    assert lines[1] == "Found by:"
    assert lines[-1] == (
        '"美金" may mean USDT or the US dollar; it was taken as USD, what the fee is in now.'
    )
    assert "<- changed" not in said.reply


def test_e4_what_else_was_not_done_is_still_said_last() -> None:
    (said,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance，备注改成x",
        steps=[
            calls(
                (
                    "propose_trade_update",
                    {
                        "period": "9月25号",
                        "asset": "ADA",
                        "field": "platform",
                        "new_value": "Binance",
                    },
                ),
                (
                    "propose_trade_update",
                    {"period": "9月25号", "asset": "ADA", "field": "note", "new_value": "x"},
                ),
            )
        ],
    )

    lines = said.reply.splitlines()
    assert lines[1:5] == FOUND_BY_ADA
    assert lines[-1] == (
        "I do one change or deletion at a time, so this was not done: changing the note to "
        "'x'. Please say it again once this one is settled."
    )


def test_e5_the_table_under_the_reply_is_as_before() -> None:
    (changed,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )
    assert changed.edited is not None and changed.edited.before is not None

    rows = change_rows(changed.edited.before, changed.edited.after)

    assert rows[0] == {
        "Part": "Time",
        "Before": "2026-09-25 20:37",
        "After": "2026-09-25 20:37",
        "Changes": "",
    }
    assert rows[7] == {
        "Part": "Platform",
        "Before": "OKX",
        "After": "Binance",
        "Changes": CHANGED_MARK,
    }
    assert [row["Changes"] for row in rows].count(CHANGED_MARK) == 1


def test_e5_change_lines_write_the_trade_before_and_after_and_the_trade_deleted() -> None:
    (changed,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )
    (deleted,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])
    assert changed.edited is not None and changed.edited.before is not None
    assert deleted.edited is not None and deleted.edited.before is not None

    assert change_lines(changed.edited.before, changed.edited.after) == [
        "  part | before | after",
        "  time | 2026-09-25 20:37 | 2026-09-25 20:37",
        "  side | buy | buy",
        "  asset | ADA | ADA",
        "  quantity | 640 | 640",
        "  price | 0.2931 USDT | 0.2931 USDT",
        "  total | 187.584 USDT | 187.584 USDT",
        "  fee | 0.64 ADA | 0.64 ADA",
        "  platform | OKX | Binance  <- changed",
        "  note | small bet | small bet",
    ]
    assert change_lines(deleted.edited.before, None) == [
        "  2026-09-25 20:37 | buy | ADA | 640 | price 0.2931 USDT | total 187.584 USDT | "
        "fee 0.64 ADA | OKX"
    ]
