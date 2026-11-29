"""这个文件管助手页上每笔发出去的买卖那张牌：格子一行一个，每格带标记，只读。

发了买卖的回答下面，每笔画一张带边框的牌（``draw``）。
格子一行一个，依次是资产、方向、数量、成交价、成交金额、用的钱、手续费、日期、钟点。
有平台和备注再加上。格子里没东西写 ``none``。
格子旁边是它的标记（``core/marks.py``）：程序算的、程序假设的，或红色的「SUSPICIOUS:」加原因。
标记都写成文字，色盲的人也看得见。成交价没和市场价比过时，牌下面一行说为什么。
原因按纯文本画（``st.text``），不当 Markdown，里面是什么就显示什么。
牌上没有输入框和按钮，改不了买卖；演示账本的保存和拒绝在提议牌上（``assistant_cards``）。
用的钱不是资产自己的钱时，手续费后多一格汇率。
牌下另有一行说你说的成交价（``SAID_PRICE``，2026-11-26 定）。
带空格发出去的牌，牌下说账本页上要先填哪几格（``TO_FILL_IN``）。
账本收下但成交金额不等于数量乘成交价的牌，牌下说要先改对（``FIX_FIGURES``）。
这些牌放在回答气泡里、回答自己的容器后面（2026-11-25 定）。
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from types import MappingProxyType

import streamlit as st

from ledger_hand.core.cost_rate import RateNote
from ledger_hand.core.marks import Field, FieldMark, MarkKind, TradeMarks
from ledger_hand.core.trade_card import TradeCard, card_of
from ledger_hand.flows.cell_words import EMPTY_CELL, cell_names, with_money
from ledger_hand.flows.record_words import MISMATCH_CODE, not_checked_words
from ledger_hand.flows.recorded import Recorded
from ledger_hand.ui.assistant_numbers import shown

# 有标记的格子旁边的那几个词，是固定的，所以可以用 Markdown。
TAGS = MappingProxyType(
    {
        MarkKind.COMPUTED: ":blue[worked out by the program]",
        MarkKind.INFERRED: ":orange[assumed by the program]",
        MarkKind.SUSPICIOUS: ":red[**SUSPICIOUS:**]",
    }
)
# 牌下面那行话的开头：成交价没和市场价比过。
NOT_CHECKED = "price not checked: "
# 牌下面那行话的开头：发出去时留了空格。
TO_FILL_IN = "to fill in on the ledger's page before saving: "
# 账本收下、但成交金额不等于数量乘成交价的牌，牌下面那行话。
# 只凭账本给的代码来选这句（2026-11-27）。
FIX_FIGURES = (
    "to put right on the ledger's page before saving: quantity × price does not match the total"
)
# 牌下面那行话的开头：这笔用的不是资产自己的钱。
SAID_PRICE = "price you said in the asset's own money: "

type _Cell = tuple[str, str, tuple[Field, ...]]


def card_key(exchange: int, number: int) -> str:
    """这个函数给出第 ``exchange`` 轮对话下第 ``number`` 笔买卖那张牌的键。"""
    return f"assistant_trade_card_{exchange}_{number}"


def cell_key(exchange: int, number: int, label: str) -> str:
    """这个函数给出那张牌上名叫 ``label``（比如 "Price"）的格子的键。"""
    return f"{card_key(exchange, number)}_{label.lower().replace(' ', '_')}"


def draw(recorded: Recorded | None, exchange: int) -> None:
    """这个函数给 ``recorded`` 发出的每笔买卖画一张带标记的牌；没发买卖就什么都不画。"""
    if recorded is None or not recorded.trades or len(recorded.marked) != len(recorded.trades):
        return
    checks = recorded.checks if len(recorded.checks) == len(recorded.trades) else None
    for place, (number, sent, marked) in enumerate(
        zip(recorded.numbers, recorded.trades, recorded.marked, strict=True)
    ):
        # 整笔买卖直接交进来的（旧调用方），先转成它的牌再画。
        facts = sent if isinstance(sent, TradeCard) else card_of(sent)
        with st.container(border=True, key=card_key(exchange, number)):
            st.markdown(f"**Trade {number}**")
            for label, value, fields in _cells(facts, marked.marks, marked.rate):
                _cell(exchange, number, label, value, _marks_on(marked.marks, fields))
            if marked.rate is not None:
                said = marked.rate.said
                st.text(f"{SAID_PRICE}{shown(said.amount)} {said.money} {marked.rate.each}")
            reason = not_checked_words(marked.price)
            if reason is not None:
                st.text(NOT_CHECKED + reason)
            if not facts.complete:
                st.text(TO_FILL_IN + cell_names(facts.missing))
            problem = checks[place].problem if checks is not None else None
            if problem is not None and problem.code == MISMATCH_CODE:
                st.text(FIX_FIGURES)


def _shown(value: Decimal | None) -> str | None:
    return shown(value) if value is not None else None


def _cells(facts: TradeCard, marks: TradeMarks, rate: RateNote | None = None) -> list[_Cell]:
    """这个函数列出牌上每一格：名字、显示的值、它对应账本里的哪些格。

    空格写成 ``EMPTY_CELL``，数和它的钱由 ``with_money`` 一起写。
    只有用别的钱付的买卖才有「汇率」这一格（``rate``）。
    """
    quote = facts.quote or EMPTY_CELL
    moment = facts.occurred
    cells: list[_Cell] = [
        ("Asset", facts.asset, (Field.ASSET_ID,)),
        ("Side", facts.side.value, (Field.TYPE,)),
        ("Quantity", _shown(facts.quantity) or EMPTY_CELL, (Field.QUANTITY,)),
        ("Price", with_money(_shown(facts.price), facts.quote), (Field.PRICE,)),
        ("Total", with_money(_shown(facts.total), facts.quote), (Field.TOTAL_VALUE,)),
        ("Money used", quote, (Field.QUOTE_ASSET_ID,)),
        (
            "Fee",
            with_money(_shown(facts.fee), facts.fee_asset),
            (Field.FEE, Field.FEE_ASSET_ID),
        ),
        *(
            [
                (
                    "Rate",
                    f"{_shown(facts.cost_rate) or EMPTY_CELL} {rate.said.money} for 1 {quote}",
                    (Field.COST_RATE,),
                )
            ]
            if rate is not None
            else []
        ),
        (
            "Day",
            moment.date().isoformat() if moment is not None else EMPTY_CELL,
            (Field.OCCURRED_DATE,),
        ),
        (
            "Time of day",
            EMPTY_CELL if moment is None or facts.date_only else moment.strftime("%H:%M"),
            (Field.OCCURRED_TIME, Field.OCCURRED_TIME_ZONE),
        ),
    ]
    if facts.platform or marks.on(Field.PLATFORM) is not None:
        cells.append(("Platform", facts.platform or EMPTY_CELL, (Field.PLATFORM,)))
    if facts.note or marks.on(Field.NOTE) is not None:
        cells.append(("Note", facts.note or EMPTY_CELL, (Field.NOTE,)))
    return cells


def _marks_on(marks: TradeMarks, fields: Sequence[Field]) -> list[FieldMark]:
    return [mark for mark in (marks.on(field) for field in fields) if mark is not None]


def _cell(exchange: int, number: int, label: str, value: str, marks: list[FieldMark]) -> None:
    """这个函数画一格：先是它的值，再是上面每个标记和标记的原因，都按纯文本。"""
    with st.container(key=cell_key(exchange, number, label)):
        st.text(f"{label}: {value}")
        for mark in marks:
            st.markdown(TAGS[mark.kind])
            if mark.reason is not None:
                st.text(mark.reason)
