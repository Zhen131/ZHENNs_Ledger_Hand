"""这个文件测助手把改或删一笔买卖送给账本之后，回复怎么说。
回复是一句说明，加上「是按什么找到这笔买卖的」。
含糊钱词怎么取、没办的事这类话，照旧排在后面。
改前改后的买卖，或要删的那一笔，摆在回复下面的表里。
它存在是为了防同一件事在回复和表里各说一遍。用的是假模型，话都是编的。
"""

from __future__ import annotations

from ledger_hand.assistant.edit_words import change_lines
from ledger_hand.ledger.demo_book import demo_ledger
from ledger_hand.ui.assistant_tables import CHANGED_MARK, change_rows
from tests.flows.test_editing import calls, delete, talk, update

FOUND_BY_ADA = ["Found by:", "  Time: 2026-09-25", "  Asset: ADA", "  Side: buys and sells"]


def test_e1_a_change_sent_says_its_sentence_and_what_it_was_found_by() -> None:
    """用户说把 9 月 25 号那笔 ADA 的平台改成 Binance。
    回复应该只有两部分：一句说明（改动等账本里确认才生效），和找到这笔买卖的依据。
    """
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
    """用户说把 9 月 25 号那笔 ADA 删掉。
    回复应该只有两部分：一句说明（确认前什么也没删），和找到这笔买卖的依据。
    """
    (said,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])

    assert said.reply.splitlines() == [
        "I asked the ledger to delete this trade. It waits there as proposal-1 until you "
        "confirm it; nothing is deleted before that.",
        *FOUND_BY_ADA,
    ]


def test_e3_a_vague_money_taken_is_said_after_what_it_was_found_by() -> None:
    """用户说把 8 月 12 号那笔 MSFT 的手续费改成 2 美金。
    「美金」可能是 USDT 也可能是美元，这里按手续费现在用的 USD 取。
    这句话排在找到依据的后面，是回复的最后一行；回复里没有「changed」的标记。
    """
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
    """用户一次说了改平台和改备注两件事，助手一次只办一件。
    回复里找到依据照旧排在前面。
    没办的备注改动说在最后一行，请用户办完这件再说一遍。
    """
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
    """把 9 月 25 号那笔 ADA 的平台从 OKX 改成 Binance。
    回复下面的表里，时间那一行前后都是 2026-09-25 20:37、没有改动标记。
    平台那一行（第 8 行）是 OKX 变 Binance 并带标记，全表只有这一行有标记。
    """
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
    """改平台那笔，试跑脚本把改前改后写成 10 行，只有平台那行带「changed」的标记。
    删的那笔只写一行，里面是那笔买卖原来的样子。
    """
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
