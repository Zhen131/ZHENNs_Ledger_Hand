"""这个文件管助手页提议牌上说的话：一张牌里有什么、现在到哪一步。

牌本身由 ``assistant_cards`` 画，牌上每句话都在这里用不画东西的普通函数算好。
这样测试不用开页面就能读到话，页面换样子也不用改话。

- ``card_contents``：一条回答发了什么，每一种发一个 ``CardContent``。
  里面有种类（记录买卖，或改、删一笔）、提议、用话说的内容。
- ``status_text``：演示账本上一个提议到哪一步，或者账本没法问。
- ``page_status``：账本页上一个提议上次查到的状态，或者还没查、断开作废了、没法问。
- ``SENT_TO_PAGE``：账本页上牌上面那一行话。

这个文件不问账本任何事，提议到哪一步由调用方交进来。
为什么搬到这里：牌上的话原来写在画页面的代码旁边，一张牌里有什么还说两遍。
2026-11-28 搬过来，让种类只认一次、话只说一次。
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
    """这个枚举是不属于改和删的那一种牌：记录买卖。"""

    RECORD = "record"


# 一张牌里装的是哪一种：记录买卖，或者改、删一笔买卖（流程自己的 ``EditKind``）。
type CardKind = Recording | EditKind


@dataclass(frozen=True, kw_only=True)
class CardContent:
    """这个数据类是一句话发出去的一种东西：种类、提议、用话说的内容。

    举例：一次记了两笔买卖 → ``Recording.RECORD``、两个提议、"2 trades to record"。
    举例：删一笔 → ``EditKind.DELETE``、一个提议、"delete of trade t-03"。
    """

    kind: CardKind
    proposals: tuple[str, ...]
    holds: str


def card_contents(said: Said) -> tuple[CardContent, ...]:
    """这个函数给出 ``said`` 发给账本的东西：先是记录买卖，再是改或删；什么都没发就是空。"""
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
    """这个函数用标识列出 ``content`` 的提议，比如 "proposal-1, proposal-2"。"""
    return ", ".join(content.proposals)


def card_title(content: CardContent, exchange: int) -> str:
    """这个函数给出牌的第一行：它的提议、里面是什么、是哪条消息发的。

    举例：两笔买卖 → 答 "proposal-1, proposal-2: 2 trades to record, sent by message 1"。
    """
    return f"{named(content)}: {content.holds}, sent by message {exchange}"


def proposal_label(content: CardContent, number: int, proposal: str) -> str:
    """这个函数给出一个提议的状态行开头；牌上只有一个提议就什么都不加。

    举例：记了两笔买卖，第二笔 → 答 "Trade 2 (proposal-2). "。
    """
    return f"Trade {number} ({proposal}). " if len(content.proposals) > 1 else ""


# 提议在演示账本上到哪一步，每次画页面都问：每种状态一句（``status_text`` 在前面加 "Status: "）。
STATUS_WORDS: Mapping[ProposalStatus, str] = MappingProxyType(
    {
        ProposalStatus.PENDING: "waiting for you to confirm on the ledger's own page",
        ProposalStatus.SAVED: "saved",
        ProposalStatus.REJECTED: "rejected",
        ProposalStatus.VOID: "void: the ledger changed after it was sent, so it cannot be saved",
    }
)

# 提议在账本页上到哪一步，照上次查到的：每种状态一句。
# ``page_status`` 在前面加 "Status: "，保存后再按牌的种类接上那笔买卖。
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
# 账本说出是哪笔买卖时，接在 "saved in your ledger" 后面的话，按牌的种类选（2026-11-28）。
_SAVED_AS: Mapping[CardKind, str] = MappingProxyType(
    {
        Recording.RECORD: ", as trade {trade}",
        EditKind.CHANGE: ": trade {trade} was changed",
        EditKind.DELETE: ": trade {trade} was deleted",
    }
)
NOT_CHECKED = "Status: sent, waiting for you to press Save on your ledger page (not checked yet)"
# 账本页和助手断开、账本因此作废一个提议时给的代码。
# 这种单独说（``DISCONNECTED_VOID``），因为不是人拒绝的，而且能再发一次。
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
    """这个函数给出演示账本上的牌对一个提议说的话，是刚问来的结果。

    举例：提议已保存 → 答 "Status: saved"。
    账本答不上来 → 答 "Status: could not be asked. ..."，后面用话说账本出了什么事。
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
    """这个函数给出账本页上 ``kind`` 这种牌对一个提议说的话，照上次查到的；没查过就说没查。

    举例：记录买卖，保存后 → 答 "saved in your ledger, as trade t-12"。
    举例：删一笔，保存后 → 答 "saved in your ledger: trade t-03 was deleted"。
    别的状态，每种牌说得一样。

    为什么：账本把被删的那笔也当成保存的那笔报回来。
    写成 "as trade t-03" 会被读成存了一笔新买卖（2026-11-27 产品负责人走查时发现）。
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
