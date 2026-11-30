"""这个文件测提议卡片上说的话：卡片里装的是什么，查过以后写到哪一步。

卡片有三种：记录买卖、改一笔、删一笔。
在账本页上保存后，记录买卖那种卡片写出它记下的那笔。
改和删那两种写的是被改、被删的那笔，不会写得像新存了一笔。
其他状态，三种卡片说得一样。
用到的编号都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.core.proposals import ProposalState, ProposalStatus
from ledger_hand.flows.editing import EditKind
from ledger_hand.flows.standing import Standing
from ledger_hand.ports import LedgerError, LedgerErrorKind
from ledger_hand.ui.assistant_card_words import (
    NOT_CHECKED,
    CardContent,
    CardKind,
    Recording,
    card_contents,
    card_title,
    page_status,
    proposal_label,
)
from ledger_hand.ui.assistant_how import sent_line
from tests.flows.test_editing import delete, talk, update

KINDS: tuple[CardKind, ...] = (Recording.RECORD, EditKind.CHANGE, EditKind.DELETE)


def saved(trade_id: str | None) -> Standing:
    """这个函数造出提议 `p-9` 已保存的状态，账本报回的买卖编号是 `trade_id`（可以没有）。"""
    state = ProposalState(proposal_id="p-9", status=ProposalStatus.SAVED, trade_id=trade_id)
    return Standing(proposal="p-9", status=ProposalStatus.SAVED, state=state)


def test_d1_a_deletion_saved_says_the_trade_was_deleted() -> None:
    """删一笔的卡片保存后，状态行写「trade t-03 was deleted」。"""
    assert page_status(saved("t-03"), EditKind.DELETE) == (
        "Status: saved in your ledger: trade t-03 was deleted"
    )


def test_d2_a_change_saved_says_the_trade_was_changed() -> None:
    """改一笔的卡片保存后，状态行写「trade t-06 was changed」。"""
    assert page_status(saved("t-06"), EditKind.CHANGE) == (
        "Status: saved in your ledger: trade t-06 was changed"
    )


@pytest.mark.parametrize("kind", KINDS)
def test_d3_saved_with_no_trade_named_is_said_alike_for_every_kind(kind: CardKind) -> None:
    """账本没报回买卖编号时，三种卡片都只写「Status: saved in your ledger」。"""
    assert page_status(saved(None), kind) == "Status: saved in your ledger"


def test_d4_a_recording_saved_still_names_the_trade_it_wrote() -> None:
    """记录买卖的卡片保存后，状态行写「as trade trade-77」，说出记下的那笔。"""
    assert page_status(saved("trade-77"), Recording.RECORD) == (
        "Status: saved in your ledger, as trade trade-77"
    )


def standings() -> list[Standing | None]:
    """这个函数造出除了已保存以外的各种状态。

    有：没查过、等待中、已拒绝、作废、断开作废、两种问不到。
    """
    found: list[Standing | None] = [None]
    for status in (ProposalStatus.PENDING, ProposalStatus.REJECTED, ProposalStatus.VOID):
        state = ProposalState(proposal_id="p-9", status=status)
        found.append(Standing(proposal="p-9", status=status, state=state))
    void = ProposalState(
        proposal_id="p-9",
        status=ProposalStatus.VOID,
        reason="ASSISTANT_DISCONNECTED",
        message="the page left",
    )
    found.append(Standing(proposal="p-9", status=ProposalStatus.VOID, state=void))
    for kind in (LedgerErrorKind.UNREACHABLE, LedgerErrorKind.TIMED_OUT):
        failure = LedgerError(kind, "X", "the page is gone")
        found.append(Standing(proposal="p-9", failure=failure))
    return found


@pytest.mark.parametrize("now", standings())
def test_d5_every_status_but_saved_reads_the_same_for_every_kind(now: Standing | None) -> None:
    """除了已保存，每种状态在三种卡片上都说一模一样的话。

    没查过（`None`）时，这句话就是 `NOT_CHECKED`。
    """
    said = {page_status(now, kind) for kind in KINDS}

    assert len(said) == 1
    if now is None:
        assert said == {NOT_CHECKED}


def test_d6_a_card_holds_its_kind_and_says_what_it_holds() -> None:
    """把 ADA 的平台改成 Binance、删掉一笔 ADA，各发出一张卡片，带着种类和用话说的内容。

    改的写「change of trade t-03」，删的写「delete of trade t-03」，标题和发出那一行跟着对。
    """
    (changed,), _, _ = talk(
        "把9月25号那笔ADA的平台改成Binance",
        steps=[update(period="9月25号", asset="ADA", field="platform", new_value="Binance")],
    )
    (deleted,), _, _ = talk("把9月25号那笔ADA删掉", steps=[delete(period="9月25号", asset="ADA")])

    (change,) = card_contents(changed)
    (deletion,) = card_contents(deleted)

    assert (change.kind, change.proposals, change.holds) == (
        EditKind.CHANGE,
        ("proposal-1",),
        "change of trade t-03",
    )
    assert (deletion.kind, deletion.holds) == (EditKind.DELETE, "delete of trade t-03")
    assert card_title(change, 2) == "proposal-1: change of trade t-03, sent by message 2"
    assert sent_line(deleted) == (
        "Sent to the ledger: proposal-1 (delete of trade t-03), waiting for you to confirm"
    )


def test_d6_trades_recorded_at_once_share_one_card_labelled_one_by_one() -> None:
    """一次记两笔共用一张卡片，标题列出两个提议，第二笔的状态行以「Trade 2 (proposal-2). 」开头。

    只有一笔时，状态行不加这个开头。
    """
    content = CardContent(
        kind=Recording.RECORD, proposals=("proposal-1", "proposal-2"), holds="2 trades to record"
    )

    assert card_title(content, 1) == "proposal-1, proposal-2: 2 trades to record, sent by message 1"
    assert proposal_label(content, 2, "proposal-2") == "Trade 2 (proposal-2). "
    one = CardContent(kind=Recording.RECORD, proposals=("proposal-1",), holds="1 trade to record")
    assert proposal_label(one, 1, "proposal-1") == ""
