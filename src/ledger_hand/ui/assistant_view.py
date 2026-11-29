"""这个文件管助手页的聊天区：到现在每一轮，和每条回答下面的表和按钮。

人说的话原样显示。整理改过它时，同一个气泡里有一行小字说程序把它读成了什么（"Read as: ..."）。
然后是程序的回答，按纯文本。回答下面依次是：
- 谁写的回答，和回答背后的每个失败，失败用错误框各说一句人话。
- 程序摆出来的表（``assistant_tables``）：现金余额、查询工具查到的持仓或汇总。
  还有发出去的买卖、改前改后或要删的那笔、程序问「哪一笔」时找到的买卖。
- 最新一条回答下面，流程等着答案时，每个可选答案一个按钮。点了当打了这个答案。
- 发到账本的那一行话，和点开才看到的 "How this was done"。
- 回答容器后面、同一个气泡里，每笔发出去的买卖一张牌（``assistant_trade_cards``），只读。
- 回答没存进助手记录时说为什么。没有数据文件夹是普通一行字，别的原因是警告框。
  这里不用错误框，因为说过的事照样做了。
页面自己说的话（念了截图、丢了截图、演示按钮没做成）单独显示，失败用错误框。
"""

from __future__ import annotations

from collections.abc import Sequence

import streamlit as st

from ledger_hand.assistant.lookups import header_lines
from ledger_hand.assistant.tools import ToolName
from ledger_hand.flows.assistant_record import NotKept, RecordProblem
from ledger_hand.flows.conversation import Said
from ledger_hand.flows.editing import Choosing, Picking
from ledger_hand.ui import assistant_session, assistant_trade_cards, assistant_turns
from ledger_hand.ui.assistant_failure_words import failure_lines
from ledger_hand.ui.assistant_how import how_lines, sent_line, words_by_line
from ledger_hand.ui.assistant_record_words import not_kept_words
from ledger_hand.ui.assistant_session import Exchange, NoteTone
from ledger_hand.ui.assistant_tables import (
    FEES_INSIDE,
    NO_CASH,
    NO_CASH_ASKABLE,
    cash_rows,
    change_rows,
    listed_rows,
    lookup_rows,
    proposed_rows,
)
from ledger_hand.wiring import Parts

# 有钱但从不含现金的表：每张表下面都加一行 ``NO_CASH``。
_WITHOUT_CASH = frozenset({ToolName.GET_POSITIONS, ToolName.GET_PERIOD_SUMMARY})


def exchange_key(number: int) -> str:
    """这个函数给出装第 ``number`` 轮回答的容器的键。"""
    return f"assistant_exchange_{number}"


def table_key(number: int, kind: str, index: int = 0) -> str:
    """这个函数给出第 ``number`` 轮下面一张表的键。

    ``kind`` 是 lookup、proposed、change 或 listed 之一；``index`` 给一条回答里的查询从 0 数。
    """
    return f"assistant_table_{number}_{kind}_{index}"


def choice_key(number: int, index: int) -> str:
    """这个函数给出第 ``number`` 轮下面第 ``index`` 个（从 0 数）答案按钮的键。"""
    return f"assistant_choice_{number}_{index}"


def how_key(number: int) -> str:
    """这个函数给出装第 ``number`` 轮「怎么做的」的容器的键。"""
    return f"assistant_how_{number}"


def record_key(number: int) -> str:
    """这个函数给出说第 ``number`` 轮没存进助手记录的容器的键。"""
    return f"assistant_record_{number}"


def read_as_key(number: int) -> str:
    """这个函数给出说第 ``number`` 轮的话被读成什么的容器的键。"""
    return f"assistant_read_as_{number}"


# 那一行话的开头：说程序把人说的话读成了什么。
READ_AS = "Read as: "


def draw(parts: Parts, exchanges: Sequence[Exchange]) -> None:
    """这个函数画每一轮，旧的在前；答案按钮只画在最新一轮下面。"""
    for exchange in exchanges:
        latest = exchange is exchanges[-1]
        if exchange.words is not None:
            with st.chat_message("user"):
                st.text(exchange.words)
                _read_as(exchange)
        with st.chat_message("assistant"):
            with st.container(key=exchange_key(exchange.number)):
                _reply(parts, exchange, latest=latest)
            said = exchange.said
            assistant_trade_cards.draw(said.recorded if said is not None else None, exchange.number)


def _read_as(exchange: Exchange) -> None:
    """这个函数只在整理改过人说的话时，才画整理后的样子。"""
    said = exchange.said
    if said is None or said.read_as is None or not said.read_as.changed:
        return
    with st.container(key=read_as_key(exchange.number)):
        st.caption(READ_AS + said.read_as.text)


def _reply(parts: Parts, exchange: Exchange, *, latest: bool) -> None:
    said = exchange.said
    if said is None:
        if exchange.tone is NoteTone.FAILED:
            st.error(exchange.note or "")
        else:
            st.text(exchange.note or "")
        return
    number = exchange.number
    st.caption(words_by_line(said))
    if said.reply:
        st.text(said.reply)
    for line in failure_lines(said, parts.settings, parts.assistant_steps):
        st.error(line)
    _tables(said, number)
    if latest:
        _choices(exchange)
    st.caption(sent_line(said))
    with st.expander("How this was done"), st.container(key=how_key(number)):
        for line in how_lines(said, parts.assistant_steps):
            st.text(line)
    _not_kept(exchange)


def _not_kept(exchange: Exchange) -> None:
    kept = exchange.kept
    if not isinstance(kept, NotKept):
        return
    with st.container(key=record_key(exchange.number)):
        if kept.problem is RecordProblem.NO_DATA_FOLDER:
            st.caption(not_kept_words(kept))
        else:
            st.warning(not_kept_words(kept))


def _table(rows: list[dict[str, str]], key: str, header: Sequence[str] = ()) -> None:
    with st.container(key=key):
        if header:
            st.text("\n".join(header))
        if rows:
            st.dataframe(rows, hide_index=True)
        else:
            st.text("Nothing in the ledger matches.")


def _tables(said: Said, number: int) -> None:
    seen = said.cash_seen
    if seen is not None and seen.shown and seen.balances is not None:
        _table(cash_rows(seen.balances), table_key(number, "cash"))
    no_cash = NO_CASH_ASKABLE if seen is not None and seen.tool is True else NO_CASH
    if said.turn is not None:
        for index, lookup in enumerate(said.turn.lookups):
            _table(lookup_rows(lookup), table_key(number, "lookup", index), header_lines(lookup))
            if lookup.summary is not None and lookup.summary.by_currency:
                st.caption(FEES_INSIDE)
            if lookup.tool in _WITHOUT_CASH:
                st.caption(no_cash)
    recorded = said.recorded
    if recorded is not None and recorded.trades:
        st.caption("The trades in the proposal:")
        rows = proposed_rows(recorded.numbers, recorded.trades, recorded.checks)
        _table(rows, table_key(number, "proposed"))
    edited = said.edited
    if edited is not None and edited.before is not None and edited.sent is not None:
        caption = "Before and after:" if edited.after is not None else "The trade to delete:"
        st.caption(caption)
        _table(change_rows(edited.before, edited.after), table_key(number, "change"))
    if edited is not None and edited.listed:
        _table(listed_rows(edited.listed), table_key(number, "listed"))


def _choices(exchange: Exchange) -> None:
    """这个函数在流程等着答案时，给每个可选答案画一个按钮。"""
    said = exchange.said
    if said is None:
        return
    state = assistant_session.chat()
    answers: list[tuple[str, str]] = []
    question = said.recorded.question if said.recorded is not None else None
    if state.recording is not None and question is not None:
        answers = [(choice, choice) for choice in question.choices]
    waiting = said.edited.waiting if said.edited is not None else None
    if state.editing is not None and isinstance(waiting, Picking):
        answers = [(f"Trade {n}", str(n)) for n in range(1, len(waiting.trades) + 1)]
    if state.editing is not None and isinstance(waiting, Choosing):
        answers = [
            (f"{n}: the {amount.value} follows", str(n))
            for n, amount in enumerate(waiting.offered, start=1)
        ]
    if not answers:
        return
    with st.container(horizontal=True):
        for index, (label, answer) in enumerate(answers):
            st.button(
                label,
                key=choice_key(exchange.number, index),
                on_click=assistant_turns.take_text,
                args=(answer,),
                help="Answers with this, as if you typed it.",
            )
