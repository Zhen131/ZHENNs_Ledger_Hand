"""What the assistant page's proposal cards say: what a card holds and where it stands.

The cards themselves are drawn by ``assistant_cards``; every sentence on
them is worked out here, by plain functions that draw nothing, so a test
reads the words without a page and a new look for the page keeps them:

- ``card_contents``: what one thing said sent, one ``CardContent`` for
  each kind sent: its kind (``CardKind``: trades to record, or a change or
  a deletion of one trade), its proposals, and what it holds in words
  ("1 trade to record", "change of trade t-06"). The card on the page
  (``card_title``, ``proposal_label``) and the line under the reply
  ("Sent to the ledger: ...") both say it from here.
- ``status_text``: where a proposal stands on the demo ledger
  (``STATUS_WORDS``), or that the ledger could not be asked.
- ``page_status``: where a proposal of a card of one kind stands on the
  ledger page as last checked (``PAGE_STATUS_WORDS``; saved, the trade
  written, changed or deleted, by the kind), or that it was not checked yet
  (``NOT_CHECKED``), let go when the page disconnected
  (``DISCONNECTED_VOID``), or could not be asked (``PAGE_NOT_CONNECTED``).
- ``SENT_TO_PAGE``: the line above the cards on the ledger page.

It does not ask the ledger anything: where a proposal stands is handed in.

Why: the words were spelled out beside the page's drawing code, and what
a card holds twice over (on the card and under the reply); a card told
what it holds only by its words. Moved here on 2026-11-28, so the kind is
known once and the words are said once.

Names defined here: ``Recording``, ``CardKind``, ``CardContent``,
``card_contents``, ``named``, ``card_title``, ``proposal_label``,
``STATUS_WORDS``, ``PAGE_STATUS_WORDS``, ``SENT_TO_PAGE``, ``NOT_CHECKED``,
``DISCONNECTED_VOID``, ``PAGE_NOT_CONNECTED``, ``status_text`` and
``page_status``.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.editing import EditKind
from ledger_hand.flows.standing import Standing
from ledger_hand.ports import LedgerErrorKind
from ledger_hand.ui.assistant_failure_words import ledger_trouble


class Recording(enum.Enum):
    """The one kind of card that is not a change or a deletion: trades to record."""

    RECORD = "record"


# Which kind of thing a card holds: trades to record, or a change or a
# deletion of one trade (the flows' own ``EditKind``).
type CardKind = Recording | EditKind


@dataclass(frozen=True, kw_only=True)
class CardContent:
    """One kind of thing sent by one thing said: its kind, its proposals, what it holds.

    Example: two trades recorded at once are ``Recording.RECORD``,
    ``("proposal-1", "proposal-2")`` and "2 trades to record"; a deletion
    is ``EditKind.DELETE``, ``("proposal-3",)`` and "delete of trade t-03".
    """

    kind: CardKind
    proposals: tuple[str, ...]
    holds: str


def card_contents(said: Said) -> tuple[CardContent, ...]:
    """What ``said`` sent to the ledger: trades to record first, then a change or a
    deletion; none when nothing was sent."""
    cards: list[CardContent] = []
    if said.sent is not None:
        trades = said.sent.trades
        holds = f"{trades} trade{'s' if trades != 1 else ''} to record"
        cards.append(CardContent(kind=Recording.RECORD, proposals=said.sent.proposals, holds=holds))
    edit_sent = said.edit_sent
    if edit_sent is not None:
        holds = f"{edit_sent.kind.value} of trade {edit_sent.trade}"
        cards.append(CardContent(kind=edit_sent.kind, proposals=(edit_sent.proposal,), holds=holds))
    return tuple(cards)


def named(content: CardContent) -> str:
    """The proposals of ``content`` by their identifiers: "proposal-1, proposal-2"."""
    return ", ".join(content.proposals)


def card_title(content: CardContent, exchange: int) -> str:
    """The first line of a card: its proposals, what it holds, which message sent it.

    Example: "proposal-1, proposal-2: 2 trades to record, sent by message 1".
    """
    return f"{named(content)}: {content.holds}, sent by message {exchange}"


def proposal_label(content: CardContent, number: int, proposal: str) -> str:
    """What starts the status line of one of a card's proposals: nothing when it has one.

    Example: "Trade 2 (proposal-2). " for the second of two trades recorded.
    """
    return f"Trade {number} ({proposal}). " if len(content.proposals) > 1 else ""


# Where a proposal stands on the demo ledger, asked each time the page is
# drawn: one sentence for each status (``status_text`` starts it "Status: ").
STATUS_WORDS: Mapping[ProposalStatus, str] = MappingProxyType(
    {
        ProposalStatus.PENDING: "waiting for you to confirm on the ledger's own page",
        ProposalStatus.SAVED: "saved",
        ProposalStatus.REJECTED: "rejected",
        ProposalStatus.VOID: "void: the ledger changed after it was sent, so it cannot be saved",
    }
)

# Where a proposal stands on the ledger page, as last checked: one sentence
# for each status (``page_status`` starts it "Status: " and, once saved,
# adds the trade by the card's kind).
PAGE_STATUS_WORDS: Mapping[ProposalStatus, str] = MappingProxyType(
    {
        ProposalStatus.PENDING: "still waiting in the pending list on your ledger page",
        ProposalStatus.SAVED: "saved in your ledger",
        ProposalStatus.REJECTED: "rejected on your ledger page",
        ProposalStatus.VOID: "void: it can no longer be saved",
    }
)
SENT_TO_PAGE = (
    "Sent to the pending list on your ledger page; each waits for you to press Save there. "
    "Press Check with the ledger to ask where they stand."
)
# What follows "saved in your ledger" when the ledger names the trade, by the
# card's kind: the trade written, or the trade changed or deleted (2026-11-28).
_SAVED_AS: Mapping[CardKind, str] = MappingProxyType(
    {
        Recording.RECORD: ", as trade {trade}",
        EditKind.CHANGE: ": trade {trade} was changed",
        EditKind.DELETE: ": trade {trade} was deleted",
    }
)
NOT_CHECKED = "Status: sent, waiting for you to press Save on your ledger page (not checked yet)"
# The code the ledger gives a proposal it voided because the ledger page
# disconnected from the assistant: said apart (``DISCONNECTED_VOID``), since
# the person did not reject it and can send it again.
_DISCONNECTED = "ASSISTANT_DISCONNECTED"
DISCONNECTED_VOID = (
    "void because your ledger page disconnected from the assistant, not because you "
    "rejected it; say it again to send it again"
)
PAGE_NOT_CONNECTED = (
    "could not be asked: your ledger page is not connected. Connect it first (the steps "
    "at the top of this page), then press Check with the ledger again"
)


def status_text(now: Standing) -> str:
    """What a card on the demo ledger says of one proposal, asked just now.

    Example: "Status: saved"; "Status: could not be asked. ..." with the
    ledger's trouble in words when it could not say.
    """
    if now.status is not None:
        said = f"Status: {STATUS_WORDS[now.status]}"
        state = now.state
        if state is not None and state.message is not None:
            said += f" ({state.message})"
        return said
    failure = now.failure
    reason = ledger_trouble(failure) if failure is not None else "no answer"
    return f"Status: could not be asked. {reason}"


def page_status(now: Standing | None, kind: CardKind) -> str:
    """What a card of ``kind`` on the ledger page says of one proposal: as last checked, or not.

    Saved, a recording names the trade it wrote ("saved in your ledger, as
    trade t-12"); a change or a deletion names the trade it changed or
    deleted ("saved in your ledger: trade t-03 was deleted"). Every other
    status reads the same for each kind.

    Why: the ledger names the trade deleted as the one saved, and "as trade
    t-03" read as if a new trade had been saved (the product owner's
    walkthrough of 2026-11-27).
    """
    if now is None:
        return NOT_CHECKED
    state = now.state
    if now.status is ProposalStatus.VOID and state is not None and state.reason == _DISCONNECTED:
        said = f"Status: {DISCONNECTED_VOID}"
        return f"{said} ({state.message})" if state.message else said
    if now.status is not None:
        said = f"Status: {PAGE_STATUS_WORDS[now.status]}"
        if state is not None and state.message is not None:
            said += f" ({state.message})"
        if state is not None and state.trade_id is not None:
            said += _SAVED_AS[kind].format(trade=state.trade_id)
        return said
    failure = now.failure
    if failure is not None and failure.kind is LedgerErrorKind.UNREACHABLE:
        return f"Status: {PAGE_NOT_CONNECTED}. ({failure.message})"
    reason = ledger_trouble(failure) if failure is not None else "no answer"
    return f"Status: could not be asked. {reason}"
