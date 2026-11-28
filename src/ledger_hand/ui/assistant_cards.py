"""The assistant page's proposal cards: one for each proposal of this chat, and the demo buttons.

Each card says the proposal's identifier, which message sent it, what it
holds, and where it stands now. One message that recorded several trades
leaves one proposal for each trade the ledger took: its card stays one, and
lists each with its own status and, on the demo ledger, its own buttons.
With the demo ledger, where it stands is asked of the ledger every time
the page is drawn (``standing.standing``); Refresh draws the page again,
and so asks again. A ledger that cannot say is said as such, never as the
last status seen.

With the ledger page, a card says that its proposals were sent to the
pending list on the ledger page and wait for the person to press Save
there, one line each. The ledger page is asked only when "Check with the
ledger" is pressed on a card: every proposal of that card is asked, and
what came back is kept in this tab (``assistant_session.checked``) and
shown until the next check; drawing the page asks nothing, since a ledger
page left in the background can take most of a minute to answer. There is
no Refresh then. What came back is said in one of seven ways
(``assistant_card_words.page_status``): still waiting; saved;
rejected; void, with the ledger's words; void because the ledger page
disconnected, which is not a rejection; the ledger page not connected, so
it could not be asked; and the ledger no longer able to say (its page
reloaded) or not answering in time, as the plug's failure words say.

The demo buttons, "Save in the demo ledger" and "Reject", are drawn only
when the parts say the ledger is the demo ledger (``standing.LedgerKind``)
and the proposal waits: they do what the person does on the real ledger's
own page, on the invented book alone. With any other ledger this block is
not drawn: a proposal is confirmed on the ledger's own page.

Every sentence on a card is worked out in ``assistant_card_words``; this
module only lays them out, with the buttons.

Names defined here: ``CARDS_KEY``, ``REFRESH_KEY``, ``card_key``,
``check_key``, ``save_key``, ``reject_key`` and ``draw``.
"""

from __future__ import annotations

from collections.abc import Sequence

import streamlit as st

from ledger_hand.core.proposals import ProposalStatus
from ledger_hand.flows.standing import LedgerKind, standing
from ledger_hand.ports import LedgerPort
from ledger_hand.ui import assistant_session, assistant_turns
from ledger_hand.ui.assistant_card_words import (
    SENT_TO_PAGE,
    card_title,
    page_status,
    proposal_label,
    status_text,
)
from ledger_hand.ui.assistant_session import Card
from ledger_hand.wiring import Parts

CARDS_KEY = "assistant_cards"
REFRESH_KEY = "assistant_refresh"


def card_key(proposal: str) -> str:
    """The key of the card of ``proposal``."""
    return f"assistant_card_{proposal}"


def check_key(proposal: str) -> str:
    """The key of the "Check with the ledger" button of the card of ``proposal``."""
    return f"assistant_check_{proposal}"


def save_key(proposal: str) -> str:
    """The key of the demo save button of ``proposal``."""
    return f"assistant_demo_save_{proposal}"


def reject_key(proposal: str) -> str:
    """The key of the demo reject button of ``proposal``."""
    return f"assistant_demo_reject_{proposal}"


def draw(parts: Parts, cards: Sequence[Card]) -> None:
    """Show a card for each proposal of this chat, newest first, and Refresh on the demo."""
    page = parts.ledger_kind is LedgerKind.PAGE
    with st.container(key=CARDS_KEY):
        st.subheader("Proposals sent")
        if not page:
            st.button(
                "Refresh",
                key=REFRESH_KEY,
                help="Asks the ledger again where each proposal stands.",
            )
        if not cards:
            st.caption("None yet in this chat.")
            return
        if page:
            st.caption(SENT_TO_PAGE)
            for card in reversed(cards):
                _page_card(card)
            return
        demo = parts.ledger_kind is LedgerKind.DEMO
        if demo:
            st.caption(
                "Demo only: the two buttons below work on the demo ledger alone. With your "
                "real ledger, you confirm a proposal on the ledger's own page."
            )
        for card in reversed(cards):
            _card(parts, card, demo=demo)


def _card(parts: Parts, card: Card, *, demo: bool) -> None:
    """One card for one thing sent; each of its proposals with its own status and buttons.

    With one proposal, the card is as it always was; with more, one line
    for each, numbered in the order the trades were said and taken.
    """
    ledger = parts.ledger
    content = card.content
    with st.container(key=card_key(card.proposal), border=True):
        st.text(card_title(content, card.exchange))
        if ledger is None:
            st.text("Status: no ledger is connected")
            return
        for number, proposal in enumerate(content.proposals, start=1):
            _proposal(ledger, proposal, demo=demo, label=proposal_label(content, number, proposal))


def _page_card(card: Card) -> None:
    """One card on the ledger page: each proposal as last checked, and the button to check."""
    content = card.content
    checked = assistant_session.checked()
    with st.container(key=card_key(card.proposal), border=True):
        st.text(card_title(content, card.exchange))
        for number, proposal in enumerate(content.proposals, start=1):
            label = proposal_label(content, number, proposal)
            st.text(label + page_status(checked.get(proposal), content.kind))
        st.button(
            "Check with the ledger",
            key=check_key(card.proposal),
            on_click=assistant_turns.check_with_ledger,
            args=(content.proposals,),
            help="Asks your ledger page where each proposal of this card stands now.",
        )


def _proposal(ledger: LedgerPort, proposal: str, *, demo: bool, label: str) -> None:
    now = standing(ledger, proposal)
    st.text(label + status_text(now))
    if not demo or now.status is not ProposalStatus.PENDING:
        return
    with st.container(horizontal=True):
        st.button(
            "Save in the demo ledger",
            key=save_key(proposal),
            on_click=assistant_turns.save_in_demo,
            args=(proposal,),
            help="Saves it in the demo ledger only, as you would on the ledger's own page.",
        )
        st.button(
            "Reject in the demo ledger",
            key=reject_key(proposal),
            on_click=assistant_turns.reject_in_demo,
            args=(proposal,),
            help="Rejects it in the demo ledger only, as you would on the ledger's own page.",
        )
