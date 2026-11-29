"""这个文件管助手页在两次重跑之间留下的东西：聊天、聊过的每一轮、提议牌。

助手页的东西存在自己的键下，和记账页分开，互相看不见。
这些只活到浏览器标签页关掉，从不写到磁盘上（助手记录由 ``assistant_turns`` 另外写）。

- 聊天（``conversation.AssistantChat``）：下次给模型看什么，有什么在等人回答。
- 每一轮（``Exchange``）：人说了什么、结果是什么、有没有存进助手记录，或页面自己说的话。
- 提议牌（``Card``）：哪一轮发的、什么种类、有哪些提议。
  演示账本上的状态不存，每次画页面现问。
  账本页只在人点 "Check with the ledger" 时问，答案存在 ``checked``。
- 这个标签页连哪本账本（``ledger_choice``）。控件自己的值切页会丢，所以另存。
- 令牌现在显不显示（``token_shown``）和上次启动失败的原因；令牌本身从不存。

``new_chat`` 把聊天、每一轮、牌和查到的状态都忘掉。助手页的截图由 ``session`` 存。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

import streamlit as st

from ledger_hand.flows.assistant_record import Kept, NotKept
from ledger_hand.flows.conversation import AssistantChat, Said
from ledger_hand.flows.standing import Standing
from ledger_hand.ledger.link_failures import LedgerLinkError
from ledger_hand.settings import AssistantLedger
from ledger_hand.ui.assistant_card_words import CardContent

_CHAT_KEY = "ledger_hand.assistant.chat"
_EXCHANGES_KEY = "ledger_hand.assistant.exchanges"
_CARDS_KEY = "ledger_hand.assistant.cards"
_CHECKED_KEY = "ledger_hand.assistant.checked"
_CHOICE_KEY = "ledger_hand.assistant.ledger_choice"
_TOKEN_SHOWN_KEY = "ledger_hand.assistant.token_shown"
_START_FAILURE_KEY = "ledger_hand.assistant.start_failure"


class NoteTone(enum.Enum):
    """这个枚举是页面自己说的一句话怎么显示：当消息，还是当失败。"""

    NEWS = "news"
    FAILED = "failed"


@dataclass(frozen=True, kw_only=True)
class Exchange:
    """这个数据类是聊天里的一轮，从 1 编号：人说了什么、结果是什么。

    ``words`` 是人说的话；页面自己说的话它是 ``None``。
    ``said`` 是交给流程后流程交回来的；没交给流程时用 ``note``，是页面自己的话。
    ``kept`` 说结果有没有存进助手记录，没存就说为什么。
    """

    number: int
    words: str | None = None
    said: Said | None = None
    note: str | None = None
    tone: NoteTone = NoteTone.NEWS
    kept: Kept | NotKept | None = None


@dataclass(frozen=True, kw_only=True)
class Card:
    """这个数据类是这段聊天里发出去的一件事：哪一轮发的、里面是什么。

    ``content`` 说它的种类、按说出来的先后排的提议、和用话说的内容。
    牌和牌之间只靠种类区分。``proposal`` 是第一个提议，牌上的控件用它当键。
    """

    exchange: int
    content: CardContent

    @property
    def proposal(self) -> str:
        """这个方法给出牌的第一个提议；一次只记一笔时就是唯一的那个。"""
        return self.content.proposals[0]


def chat() -> AssistantChat:
    """这个函数给出流程上次交回来的聊天；一开始是空的。"""
    kept = st.session_state.get(_CHAT_KEY)
    return kept if isinstance(kept, AssistantChat) else AssistantChat()


def keep_chat(state: AssistantChat) -> None:
    """这个函数把 ``state`` 存下来，下次交给流程。"""
    st.session_state[_CHAT_KEY] = state


def exchanges() -> tuple[Exchange, ...]:
    """这个函数给出到现在的每一轮，旧的在前。"""
    return tuple(st.session_state.get(_EXCHANGES_KEY, ()))


def add_exchange(
    *,
    words: str | None = None,
    said: Said | None = None,
    note: str | None = None,
    tone: NoteTone = NoteTone.NEWS,
    kept: Kept | NotKept | None = None,
) -> Exchange:
    """这个函数加一轮，编号接在最后一轮后面，并把它交回来。"""
    added = Exchange(
        number=len(exchanges()) + 1, words=words, said=said, note=note, tone=tone, kept=kept
    )
    st.session_state[_EXCHANGES_KEY] = (*exchanges(), added)
    return added


def cards() -> tuple[Card, ...]:
    """这个函数给出这段聊天里发出去的每张牌，旧的在前。"""
    return tuple(st.session_state.get(_CARDS_KEY, ()))


def add_card(card: Card) -> None:
    """这个函数加一张牌。"""
    st.session_state[_CARDS_KEY] = (*cards(), card)


def checked() -> dict[str, Standing]:
    """这个函数给出每个提议上次向账本页查到的状态，按提议标识查。"""
    kept = st.session_state.get(_CHECKED_KEY)
    return dict(kept) if isinstance(kept, dict) else {}


def keep_checked(now: Standing) -> None:
    """这个函数把 ``now`` 存下来，当作它那个提议上次查到的状态。"""
    st.session_state[_CHECKED_KEY] = {**checked(), now.proposal: now}


def ledger_choice(first: AssistantLedger) -> AssistantLedger:
    """这个函数给出这个标签页连的账本；人选之前就是 ``first``。"""
    kept = st.session_state.get(_CHOICE_KEY)
    return kept if isinstance(kept, AssistantLedger) else first


def keep_ledger_choice(choice: AssistantLedger) -> None:
    """这个函数把 ``choice`` 存下来，当作这个标签页连的账本。"""
    st.session_state[_CHOICE_KEY] = choice


def token_shown() -> bool:
    """这个函数问这个标签页现在是不是在显示链接的令牌。"""
    return st.session_state.get(_TOKEN_SHOWN_KEY) is True


def show_token() -> None:
    """这个函数让这个标签页从现在起显示令牌；存下的只是「在显示」这件事。"""
    st.session_state[_TOKEN_SHOWN_KEY] = True


def hide_token() -> None:
    """这个函数让这个标签页不再显示令牌。"""
    st.session_state[_TOKEN_SHOWN_KEY] = False


def start_failure() -> LedgerLinkError | None:
    """这个函数给出这个标签页里链接上次启动失败的原因，没有就是 ``None``。"""
    kept = st.session_state.get(_START_FAILURE_KEY)
    return kept if isinstance(kept, LedgerLinkError) else None


def keep_start_failure(failure: LedgerLinkError | None) -> None:
    """这个函数把 ``failure`` 存成上次启动失败的原因；传 ``None`` 就忘掉。"""
    st.session_state[_START_FAILURE_KEY] = failure


def value(key: str) -> object:
    """这个函数给出 ``key`` 下存的东西：控件的值，或测试放进去的；没有就是 ``None``。"""
    return st.session_state.get(key)


def offer_value(key: str, given: object) -> None:
    """这个函数给 ``key`` 下的控件设成 ``given``；它已经有值就不动。"""
    if key not in st.session_state:
        st.session_state[key] = given


def new_chat() -> None:
    """这个函数忘掉聊天、每一轮、牌和查到的状态。"""
    st.session_state[_CHAT_KEY] = AssistantChat()
    st.session_state[_EXCHANGES_KEY] = ()
    st.session_state[_CARDS_KEY] = ()
    st.session_state[_CHECKED_KEY] = {}
