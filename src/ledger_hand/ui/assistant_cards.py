"""这个文件管助手页上的提议牌：这段聊天里每个提议一张，和演示用的按钮。

每张牌说提议的标识、是哪条消息发的、里面是什么、现在到哪一步。
一条消息记了好几笔买卖，账本收下几笔就有几个提议，但牌还是一张，一笔一行。
演示账本上，每行有自己的状态和按钮。

演示账本：每次画页面都问账本提议到哪了（``standing.standing``），Refresh 就是再问一次。
账本答不上来，就照实说答不上来，不拿上次看到的状态顶替。
账本页：牌上说提议已发到待确认清单，等人在账本页点 Save。
只有点 "Check with the ledger" 才去问账本页，问这张牌的每个提议。
答案存在这个标签页（``assistant_session.checked``）。
画页面本身什么都不问，因为留在后台的账本页可能要将近一分钟才答。

演示按钮只在账本是演示账本、提议还在等时画。别的账本要在它自己的页面上确认。
牌上的话都在 ``assistant_card_words`` 里算好，这个文件只负责摆放和按钮。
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
    """这个函数给出 ``proposal`` 那张牌的键。"""
    return f"assistant_card_{proposal}"


def check_key(proposal: str) -> str:
    """这个函数给出 ``proposal`` 那张牌上 "Check with the ledger" 按钮的键。"""
    return f"assistant_check_{proposal}"


def save_key(proposal: str) -> str:
    """这个函数给出 ``proposal`` 的演示保存按钮的键。"""
    return f"assistant_demo_save_{proposal}"


def reject_key(proposal: str) -> str:
    """这个函数给出 ``proposal`` 的演示拒绝按钮的键。"""
    return f"assistant_demo_reject_{proposal}"


def draw(parts: Parts, cards: Sequence[Card]) -> None:
    """这个函数给这段聊天的每个提议画一张牌，新的在上；演示账本上再画 Refresh。"""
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
    """这个函数给发出去的一件事画一张牌，里面每个提议有自己的状态和按钮。

    只有一个提议时一行；有几个就一笔一行，编号按买卖说出来、被收下的顺序。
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
    """这个函数画账本页上的一张牌：每个提议上次查到的状态，和去查的按钮。"""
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
