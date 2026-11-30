"""这个文件测 Record 页那张表的每一格：从记账进度里读出来，数字照精确的小数写。

完整的一笔显示它的记录，程序自己算出来的那个数带星号；其他状态的买卖显示草稿，空着的格子留空，没有星号。
数字用精确的小数写出来，不经过浮点数。时间显示这笔买卖自己时区的钟点和时区名。
它存在是为了防表里的数字被改写、星号标错，或时间错成别的时区。买卖都是编的。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.trade import (
    Amount,
    OccurredTime,
    Side,
    TimePrecision,
    TradeDraft,
    TradeRecord,
)
from ledger_hand.core.validation import Violation
from ledger_hand.flows.progress import Progress, Setting, Stage, TradeState, TradeStatus
from ledger_hand.ui.preview import CALCULATED_MARK, COLUMNS, rows

ZONE = "Europe/Budapest"
NOW = datetime(2026, 10, 7, 21, 0, tzinfo=ZoneInfo(ZONE))
DAY = OccurredTime(date(2026, 10, 6), TimePrecision.DAY, ZONE)


def progress(*trades: TradeState) -> Progress:
    """这个函数造一份记账进度：处在检查表的阶段，带着给出的这几笔买卖。"""
    return Progress(Stage.REVIEWING, "invented", Setting(NOW, ZONE, BUILT_IN_ASSETS), trades=trades)


def record(*, derived: Amount | None, occurred: OccurredTime = DAY) -> TradeRecord:
    """这个函数造一笔完整的买卖记录。

    买 0.02 BTC，成交价 94900，成交金额 1898 USDT，手续费 0.1 USDT；`derived` 是程序算出来的那个数。
    """
    return TradeRecord(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        total=Decimal("1898"),
        quote="USDT",
        derived=derived,
        fee=Decimal("0.1"),
        fee_coin="USDT",
        occurred=occurred,
        raw_text="买了 0.02 个比特币",
        platform="OKX",
        note="我觉得要涨",
    )


def complete(trade: TradeRecord) -> TradeState:
    """这个函数把一笔记录包成「已记好」的状态，供 `rows` 去读。"""
    draft = TradeDraft(coin="比特币", quantity=Decimal("0.02"), raw_text=trade.raw_text)
    return TradeState(draft, TradeStatus.RECORDED, trade)


def test_nothing_being_recorded_is_no_row() -> None:
    """没有正在记的一段话（进度是空的）时，表里一行都没有。"""
    assert rows(None) == []


def test_a_row_has_every_column_and_numbers_its_trade() -> None:
    """一笔完整的买入（0.02 BTC，成交价 94900）出一行，列顺序和表头一致，编号是 1。

    时间只到天时显示「2026-10-06 (Europe/Budapest)」，状态是「complete」。
    """
    (only,) = rows(progress(complete(record(derived=None))))

    assert tuple(only) == COLUMNS
    assert only == {
        "#": "1",
        "Time": "2026-10-06 (Europe/Budapest)",
        "Coin": "BTC",
        "Side": "buy",
        "Quantity": "0.02",
        "Price": "94900",
        "Total": "1898",
        "Fee": "0.1",
        "Fee coin": "USDT",
        "Platform": "OKX",
        "Note": "我觉得要涨",
        "Status": "complete",
    }


@pytest.mark.parametrize(
    ("derived", "column"),
    [(Amount.QUANTITY, "Quantity"), (Amount.PRICE, "Price"), (Amount.TOTAL, "Total")],
)
def test_only_the_amount_the_record_says_was_worked_out_is_marked(
    derived: Amount, column: str
) -> None:
    """记录说程序算的是数量、成交价或成交金额之一（三组各一次），表里只有那一列带星号。"""
    (only,) = rows(progress(complete(record(derived=derived))))

    marked = [name for name, cell in only.items() if cell.endswith(CALCULATED_MARK)]
    assert marked == [column]


def test_a_draft_is_shown_as_it_stands_with_blanks_and_no_mark() -> None:
    """还在追问的一笔（草稿：卖 1.5 个以太坊，成交价 3180，成交金额 4770）照草稿原样显示。

    时间、手续费、手续费币、平台留空，状态是「asking」，成交金额 4770 后面没有星号。
    """
    draft = TradeDraft(
        side=Side.SELL,
        coin="以太坊",
        quantity=Decimal("1.5"),
        price=Decimal("3180"),
        total=Decimal("4770"),
        derived=frozenset({Amount.TOTAL}),
    )

    (only,) = rows(progress(TradeState(draft, TradeStatus.OPEN)))

    assert only["Coin"] == "以太坊"
    assert (only["Quantity"], only["Price"], only["Total"]) == ("1.5", "3180", "4770")
    assert (only["Time"], only["Fee"], only["Fee coin"], only["Platform"]) == ("", "", "", "")
    assert only["Status"] == "asking"


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (Decimal("0.1"), "0.1"),
        (Decimal("1E-7"), "0.0000001"),
        (Decimal("2.50"), "2.50"),
        (Decimal("94900"), "94900"),
    ],
)
def test_numbers_are_written_from_exact_decimals(value: Decimal, shown: str) -> None:
    """成交价 0.1、1E-7、2.50、94900 四组：表里分别写成 0.1、0.0000001、2.50、94900。

    不用科学计数法，也不改小数位数。
    """
    (only,) = rows(progress(TradeState(TradeDraft(price=value), TradeStatus.OPEN)))

    assert only["Price"] == shown


@pytest.mark.parametrize(
    ("value", "shown"),
    [(Decimal("-5"), "-5"), (Decimal("1" * 40), "1" * 40)],
)
def test_a_draft_value_the_ledger_cannot_hold_is_still_shown_exactly(
    value: Decimal, shown: str
) -> None:
    """草稿里的数量是 -5，或是一个 40 位的数（四十个 1），表里照原样写，一位不差。"""
    (only,) = rows(progress(TradeState(TradeDraft(quantity=value), TradeStatus.OPEN)))

    assert only["Quantity"] == shown


@pytest.mark.parametrize(
    ("precision", "moment", "shown"),
    [
        (TimePrecision.MINUTE, datetime(2026, 10, 6, 21, 40), "2026-10-06 21:40"),
        (TimePrecision.SECOND, datetime(2026, 10, 6, 21, 40, 30), "2026-10-06 21:40:30"),
    ],
)
def test_a_time_shows_the_wall_clock_of_its_own_zone(
    precision: TimePrecision, moment: datetime, shown: str
) -> None:
    """时间精确到分（21:40）或到秒（21:40:30），在布达佩斯和上海两个时区各看一遍。

    表里写的是那个时区自己的钟点，后面带括号的时区名。
    """
    for zone in ("Europe/Budapest", "Asia/Shanghai"):
        occurred = OccurredTime(moment.replace(tzinfo=ZoneInfo(zone)), precision, zone)

        (only,) = rows(progress(complete(record(derived=None, occurred=occurred))))

        assert only["Time"] == f"{shown} ({zone})"


def test_each_status_is_named_and_a_trade_that_cannot_be_recorded_says_why() -> None:
    """四笔买卖的状态依次是「asking」「complete」「left out」，和「cannot record: 」加原因。

    原因是不用 USDT 计价（`UNSUPPORTED_QUOTE`）；四行的编号是 1 到 4。
    """
    draft = TradeDraft(coin="ETH")
    shown = rows(
        progress(
            TradeState(draft, TradeStatus.OPEN),
            complete(record(derived=None)),
            TradeState(draft, TradeStatus.SKIPPED),
            TradeState(draft, TradeStatus.CANNOT_RECORD, reason=Violation.UNSUPPORTED_QUOTE),
        )
    )

    assert [row["Status"] for row in shown] == [
        "asking",
        "complete",
        "left out",
        f"cannot record: {Violation.UNSUPPORTED_QUOTE.value}",
    ]
    assert [row["#"] for row in shown] == ["1", "2", "3", "4"]
