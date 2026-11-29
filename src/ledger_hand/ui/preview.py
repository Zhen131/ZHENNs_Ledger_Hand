"""这个文件管记账页右边那张「将要记录什么」的表，和表下面的按钮。

``rows`` 把 ``Progress`` 变成表里的格子，一笔买卖一行，按这段话里出现的先后排。
一行里有：这笔买卖到哪一步、时间、币、买卖方向、数量、成交价、成交金额。
后面是手续费和它的币、平台、备注。成交价和成交金额并排放，写错栏一眼就看得出。
完整的买卖显示记录，其余的显示草稿现在的样子，还不知道的留空。
程序用另外两个数算出来的那个数标星号。星号从记录里读，所以通过检查才有。
手续费用第三种币付、账本不算进成本的，手续费币后面标 "(not in cost)"，表下面有一句说明。
数字按账本的写法，从精确小数写出来。
时间写成日期，或日期加钟点，用这笔买卖自己的时区，后面跟时区名。
``draw`` 画表，表不能改，要改一个值得靠回答追问。
表下面是每笔一个 Don't save，再加 Save 和 Discard all，流程允许了才能点。

这个文件不管能不能保存、哪笔能留空，那是流程的 ``Progress`` 说了算。
没有特别的决定。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import streamlit as st

from ledger_hand.core.fee_cost import fee_left_out_of_cost
from ledger_hand.core.numbers import write_number
from ledger_hand.core.trade import Amount, OccurredTime, TimePrecision
from ledger_hand.flows.progress import Progress, TradeState, TradeStatus
from ledger_hand.ui import sayings, turns

TABLE_KEY = "preview_table"
SAVE_KEY = "save_button"
DISCARD_KEY = "discard_all_button"
DONT_SAVE_KEY = "dont_save_trade_{number}"

# 「Status」放在最前面，窗口再窄也看得见这笔买卖到哪一步。
COLUMNS = (
    "#",
    "Status",
    "Time",
    "Coin",
    "Side",
    "Quantity",
    "Price",
    "Total",
    "Fee",
    "Fee coin",
    "Platform",
    "Note",
)
CALCULATED_MARK = " *"
# 加在手续费币后面：这笔买卖完整，且账本不把手续费算进成本。
FEE_LEFT_OUT_MARK = " (not in cost)"
# 星号在句子里单独站着，说明文字就不会把它当 Markdown。
_LEGEND = "An amount marked * was worked out by the program from the other two."
# 宽到放得下日期、钟点和时区名，也放得下带原因的状态。
_WIDTHS = {"#": 40, "Status": 140, "Time": 220}
_AMOUNT_COLUMNS = {Amount.QUANTITY: "Quantity", Amount.PRICE: "Price", Amount.TOTAL: "Total"}
_STATUS = {
    TradeStatus.OPEN: "asking",
    TradeStatus.RECORDED: "complete",
    TradeStatus.SKIPPED: "left out",
    TradeStatus.CANNOT_RECORD: "cannot record",
}


def rows(progress: Progress | None) -> list[dict[str, str]]:
    """这个函数给每笔买卖一行格子，按这段话里出现的先后；没有在记录的买卖就是空表。

    举例：花 30 USDT 买 ADA、成交价 0.31，数量是程序算的 → 数量那格是 "96.77419355 *"。
    举例：买 0.004 个 BTC、成交价 63250，成交金额是程序算的 → 成交金额那格是 "253 *"。
    """
    if progress is None:
        return []
    return [_row(number, trade) for number, trade in enumerate(progress.trades, start=1)]


def draw(progress: Progress | None) -> None:
    """这个函数画表，和表下面流程现在允许的那些按钮。"""
    found = rows(progress)
    # 键放在外面的容器上，因为这张表不能选中，自己带不了键。
    with st.container(key=TABLE_KEY):
        st.dataframe(
            {column: [row[column] for row in found] for column in COLUMNS},
            hide_index=True,
            column_config={
                name: st.column_config.TextColumn(width=width) for name, width in _WIDTHS.items()
            },
        )
    st.caption(_LEGEND)
    for reminder in sayings.fees_left_out(progress):
        st.caption(reminder)
    if progress is not None and progress.trades:
        with st.container(horizontal=True):
            for number in range(1, len(progress.trades) + 1):
                st.button(
                    f"Don't save #{number}",
                    key=DONT_SAVE_KEY.format(number=number),
                    disabled=number not in progress.removable,
                    on_click=turns.drop_trade,
                    args=(number,),
                )
    with st.container(horizontal=True):
        st.button(
            "Save",
            key=SAVE_KEY,
            type="primary",
            disabled=progress is None or not progress.can_save,
            on_click=turns.save_passage,
        )
        st.button(
            "Discard all",
            key=DISCARD_KEY,
            disabled=progress is None or not progress.can_cancel,
            on_click=turns.discard_passage,
        )
    st.caption(sayings.save_hint(progress))


def _row(number: int, trade: TradeState) -> dict[str, str]:
    record = trade.record
    if trade.status is TradeStatus.RECORDED and record is not None:
        cells = {
            "Time": _time(record.occurred),
            "Coin": record.coin,
            "Side": record.side.value,
            "Quantity": _number(record.quantity),
            "Price": _number(record.price),
            "Total": _number(record.total),
            "Fee": _number(record.fee),
            "Fee coin": record.fee_coin,
            "Platform": record.platform or "",
            "Note": record.note or "",
        }
        if record.derived is not None:
            cells[_AMOUNT_COLUMNS[record.derived]] += CALCULATED_MARK
        if fee_left_out_of_cost(record):
            cells["Fee coin"] += FEE_LEFT_OUT_MARK
    else:
        draft = trade.draft
        cells = {
            "Time": _time(draft.occurred),
            "Coin": draft.coin or "",
            "Side": draft.side.value if draft.side is not None else "",
            "Quantity": _number(draft.quantity),
            "Price": _number(draft.price),
            "Total": _number(draft.total),
            "Fee": _number(draft.fee),
            "Fee coin": draft.fee_coin or "",
            "Platform": draft.platform or "",
            "Note": draft.note or "",
        }
    return {"#": str(number), "Status": _status(trade), **cells}


def _status(trade: TradeState) -> str:
    words = _STATUS[trade.status]
    if trade.status is TradeStatus.CANNOT_RECORD and trade.reason is not None:
        return f"{words}: {trade.reason.value}"
    return words


def _number(value: Decimal | None) -> str:
    if value is None:
        return ""
    try:
        return write_number(value)
    except ValueError:
        # 草稿里可能有账本存不下的值，照它原来的精确小数显示。
        return format(value, "f")


def _time(occurred: OccurredTime | None) -> str:
    if occurred is None:
        return ""
    value = occurred.value
    if isinstance(value, datetime):
        # 显示这笔买卖自己时区的钟点，后面接时区名。
        spec = "seconds" if occurred.precision is TimePrecision.SECOND else "minutes"
        shown = value.replace(tzinfo=None).isoformat(sep=" ", timespec=spec)
    else:
        shown = value.isoformat()
    return f"{shown} ({occurred.time_zone})"
