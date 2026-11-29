"""这个文件测草稿有毛病时，下一步该追问什么。
每种毛病在固定的顺序里恰好有一个位置，通向一个去处。
去处有四种：问某一格、确认一个币、几格里选一个、这笔记不了。
它存在是为了防止追问的顺序受毛病被发现先后的影响。数字都是编的。
"""

from __future__ import annotations

import dataclasses
import itertools
from collections import Counter
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.followup import (
    AMOUNT_CELLS,
    FOLLOW_UP_ORDER,
    AskCell,
    AskWhichCell,
    CannotRecord,
    Cell,
    ConfirmCoin,
    Destination,
    FollowUp,
    next_follow_up,
    value_of,
    with_value,
)
from ledger_hand.core.trade import OccurredTime, Side, TimePrecision, TradeDraft, TradeRecord
from ledger_hand.core.validation import DraftProblems, Missing, Violation, check_draft

BUDAPEST = "Europe/Budapest"
NOW = datetime(2026, 10, 7, 21, 0, tzinfo=ZoneInfo(BUDAPEST))
EVENING = OccurredTime(
    datetime(2026, 10, 7, 20, 15, tzinfo=ZoneInfo(BUDAPEST)), TimePrecision.MINUTE, BUDAPEST
)
EVERY_PROBLEM: list[Missing | Violation] = [*Missing, *Violation]


def complete(**changes: object) -> TradeDraft:
    draft = TradeDraft(
        side=Side.BUY,
        coin="BTC",
        quantity=Decimal("0.02"),
        price=Decimal("94900"),
        fee=Decimal("1.5"),
        fee_coin="USDT",
        occurred=EVENING,
        raw_text="买了 0.02 BTC，94900，手续费 1.5 USDT",
    )
    return dataclasses.replace(draft, **changes)  # type: ignore[arg-type]


def only(problem: Missing | Violation) -> DraftProblems:
    if isinstance(problem, Missing):
        return DraftProblems(missing=(problem,), violations=())
    return DraftProblems(missing=(), violations=(problem,))


def check(draft: TradeDraft) -> TradeRecord | DraftProblems:
    return check_draft(draft, BUILT_IN_ASSETS, NOW)


# --- 每种毛病有一个位置，而且只有一个 ---


def test_every_missing_and_every_violation_has_exactly_one_place_in_the_order() -> None:
    """每一种缺的东西、每一种毛病，在追问顺序表里都恰好有一个位置。"""
    placed = Counter(problem for problem, _ in FOLLOW_UP_ORDER)

    assert set(placed) == set(EVERY_PROBLEM)
    assert all(count == 1 for count in placed.values())


def test_the_order_and_its_destinations_are_as_written() -> None:
    """追问顺序表和写定的一模一样。先是九种记不了的毛病。
    再问方向、币、确认币、计价的钱、数量、成交价、总数、空着的数、对不上的数。
    最后问手续费、手续费的币、确认手续费的币、手续费和数量哪个错、时间、平台、备注。
    """
    assert [(problem.name, destination.name) for problem, destination in FOLLOW_UP_ORDER] == [
        ("RAW_TEXT_EMPTY", "CANNOT_RECORD"),
        ("RAW_TEXT_TOO_LONG", "CANNOT_RECORD"),
        ("RAW_TEXT", "CANNOT_RECORD"),
        ("COIN_IS_USDT", "CANNOT_RECORD"),
        ("UNSUPPORTED_QUOTE", "CANNOT_RECORD"),
        ("COIN_IS_PRICING_MONEY", "CANNOT_RECORD"),
        ("QUOTE_CANNOT_PRICE", "CANNOT_RECORD"),
        ("ASSET_NOT_IN_LEDGER", "CANNOT_RECORD"),
        ("FEE_ASSET_NOT_IN_LEDGER", "CANNOT_RECORD"),
        ("SIDE", "ASK_SIDE"),
        ("COIN", "ASK_COIN"),
        ("COIN_NOT_A_SYMBOL", "ASK_COIN"),
        ("COIN_CONFIRMATION", "CONFIRM_COIN"),
        ("QUOTE", "ASK_QUOTE"),
        ("QUANTITY_NOT_POSITIVE", "ASK_QUANTITY"),
        ("QUANTITY_TOO_MANY_DIGITS", "ASK_QUANTITY"),
        ("PRICE_NOT_POSITIVE", "ASK_PRICE"),
        ("PRICE_TOO_MANY_DIGITS", "ASK_PRICE"),
        ("TOTAL_NOT_POSITIVE", "ASK_TOTAL"),
        ("TOTAL_TOO_MANY_DIGITS", "ASK_TOTAL"),
        ("TWO_OF_QUANTITY_PRICE_TOTAL", "ASK_A_BLANK_AMOUNT"),
        ("ONE_MORE_OF_QUANTITY_PRICE_TOTAL", "ASK_A_BLANK_AMOUNT"),
        ("AMOUNTS_DISAGREE", "ASK_WHICH_AMOUNT_IS_WRONG"),
        ("FEE", "ASK_FEE"),
        ("FEE_NEGATIVE", "ASK_FEE"),
        ("FEE_TOO_MANY_DIGITS", "ASK_FEE"),
        ("FEE_COIN", "ASK_FEE_COIN"),
        ("FEE_COIN_NOT_A_SYMBOL", "ASK_FEE_COIN"),
        ("FEE_COIN_CONFIRMATION", "CONFIRM_FEE_COIN"),
        ("FEE_NOT_BELOW_QUANTITY", "ASK_WHICH_OF_FEE_AND_QUANTITY_IS_WRONG"),
        ("OCCURRED", "ASK_TIME"),
        ("IN_THE_FUTURE", "ASK_TIME"),
        ("OFFSET_HAS_SECONDS", "ASK_TIME"),
        ("PLATFORM_TOO_LONG", "ASK_PLATFORM"),
        ("NOTE_TOO_LONG", "ASK_NOTE"),
    ]


EXPECTED: dict[Missing | Violation, FollowUp] = {
    Violation.RAW_TEXT_EMPTY: CannotRecord(Violation.RAW_TEXT_EMPTY),
    Violation.RAW_TEXT_TOO_LONG: CannotRecord(Violation.RAW_TEXT_TOO_LONG),
    Missing.RAW_TEXT: CannotRecord(Missing.RAW_TEXT),
    Violation.COIN_IS_USDT: CannotRecord(Violation.COIN_IS_USDT),
    Violation.UNSUPPORTED_QUOTE: CannotRecord(Violation.UNSUPPORTED_QUOTE),
    Violation.COIN_IS_PRICING_MONEY: CannotRecord(Violation.COIN_IS_PRICING_MONEY),
    Violation.QUOTE_CANNOT_PRICE: CannotRecord(Violation.QUOTE_CANNOT_PRICE),
    Violation.ASSET_NOT_IN_LEDGER: CannotRecord(Violation.ASSET_NOT_IN_LEDGER),
    Violation.FEE_ASSET_NOT_IN_LEDGER: CannotRecord(Violation.FEE_ASSET_NOT_IN_LEDGER),
    Missing.SIDE: AskCell(Cell.SIDE, Missing.SIDE),
    Missing.COIN: AskCell(Cell.COIN, Missing.COIN),
    Violation.COIN_NOT_A_SYMBOL: AskCell(Cell.COIN, Violation.COIN_NOT_A_SYMBOL),
    Missing.COIN_CONFIRMATION: ConfirmCoin(Cell.COIN, Missing.COIN_CONFIRMATION),
    Missing.QUOTE: AskCell(Cell.QUOTE, Missing.QUOTE),
    Violation.QUANTITY_NOT_POSITIVE: AskCell(Cell.QUANTITY, Violation.QUANTITY_NOT_POSITIVE),
    Violation.QUANTITY_TOO_MANY_DIGITS: AskCell(Cell.QUANTITY, Violation.QUANTITY_TOO_MANY_DIGITS),
    Violation.PRICE_NOT_POSITIVE: AskCell(Cell.PRICE, Violation.PRICE_NOT_POSITIVE),
    Violation.PRICE_TOO_MANY_DIGITS: AskCell(Cell.PRICE, Violation.PRICE_TOO_MANY_DIGITS),
    Violation.TOTAL_NOT_POSITIVE: AskCell(Cell.TOTAL, Violation.TOTAL_NOT_POSITIVE),
    Violation.TOTAL_TOO_MANY_DIGITS: AskCell(Cell.TOTAL, Violation.TOTAL_TOO_MANY_DIGITS),
    # 下面单测每种毛病时草稿只空着总数，所以这两项问总数；几格空着的另有测试。
    Missing.TWO_OF_QUANTITY_PRICE_TOTAL: AskCell(Cell.TOTAL, Missing.TWO_OF_QUANTITY_PRICE_TOTAL),
    Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL: AskCell(
        Cell.TOTAL, Missing.ONE_MORE_OF_QUANTITY_PRICE_TOTAL
    ),
    Violation.AMOUNTS_DISAGREE: AskWhichCell(AMOUNT_CELLS, Violation.AMOUNTS_DISAGREE),
    Missing.FEE: AskCell(Cell.FEE, Missing.FEE),
    Violation.FEE_NEGATIVE: AskCell(Cell.FEE, Violation.FEE_NEGATIVE),
    Violation.FEE_TOO_MANY_DIGITS: AskCell(Cell.FEE, Violation.FEE_TOO_MANY_DIGITS),
    Missing.FEE_COIN: AskCell(Cell.FEE_COIN, Missing.FEE_COIN),
    Violation.FEE_COIN_NOT_A_SYMBOL: AskCell(Cell.FEE_COIN, Violation.FEE_COIN_NOT_A_SYMBOL),
    Missing.FEE_COIN_CONFIRMATION: ConfirmCoin(Cell.FEE_COIN, Missing.FEE_COIN_CONFIRMATION),
    Violation.FEE_NOT_BELOW_QUANTITY: AskWhichCell(
        (Cell.FEE, Cell.QUANTITY), Violation.FEE_NOT_BELOW_QUANTITY
    ),
    Missing.OCCURRED: AskCell(Cell.OCCURRED, Missing.OCCURRED),
    Violation.IN_THE_FUTURE: AskCell(Cell.OCCURRED, Violation.IN_THE_FUTURE),
    Violation.OFFSET_HAS_SECONDS: AskCell(Cell.OCCURRED, Violation.OFFSET_HAS_SECONDS),
    Violation.PLATFORM_TOO_LONG: AskCell(Cell.PLATFORM, Violation.PLATFORM_TOO_LONG),
    Violation.NOTE_TOO_LONG: AskCell(Cell.NOTE, Violation.NOTE_TOO_LONG),
}


def test_the_expectations_below_cover_every_problem() -> None:
    """上面的期望表覆盖了所有毛病，一个不漏。"""
    assert set(EXPECTED) == set(EVERY_PROBLEM)


@pytest.mark.parametrize("problem", EVERY_PROBLEM, ids=lambda problem: problem.name)
def test_each_problem_alone_leads_where_the_order_says(problem: Missing | Violation) -> None:
    """草稿只有一种毛病时，追问就去顺序表写的那个地方。
    例如手续费是负数，就问手续费这一格。
    """
    draft = complete(total=None)

    assert next_follow_up(draft, only(problem)) == EXPECTED[problem]


@pytest.mark.parametrize(
    ("blanks", "asked"),
    [
        (("quantity", "price", "total"), Cell.QUANTITY),
        (("price", "total"), Cell.PRICE),
        (("quantity", "total"), Cell.QUANTITY),
        (("quantity", "price"), Cell.QUANTITY),
    ],
)
def test_a_blank_amount_is_asked_quantity_first_then_price_then_total(
    blanks: tuple[str, ...], asked: Cell
) -> None:
    """数量、成交价、总数空着不止一个时，按数量、成交价、总数的先后问。
    例：三个都空，先问数量；只有成交价和总数空，先问成交价。
    """
    draft = complete(**dict.fromkeys(blanks))
    problems = check(draft)
    assert isinstance(problems, DraftProblems)

    follow_up = next_follow_up(draft, problems)

    assert isinstance(follow_up, AskCell)
    assert follow_up.cell is asked


# --- 毛病是以什么顺序找到的，不影响问什么 ---

SEVERAL: list[Missing | Violation] = [
    Missing.FEE,
    Violation.IN_THE_FUTURE,
    Missing.SIDE,
    Violation.NOTE_TOO_LONG,
    Missing.COIN_CONFIRMATION,
    Violation.AMOUNTS_DISAGREE,
]


def test_the_same_problems_in_any_order_give_the_same_question() -> None:
    """同样的几个毛病，不管排成什么顺序，第一个问的都是买卖方向。"""
    draft = complete()
    answers = set()
    for order in itertools.permutations(SEVERAL):
        problems = DraftProblems(
            missing=tuple(item for item in order if isinstance(item, Missing)),
            violations=tuple(item for item in order if isinstance(item, Violation)),
        )
        answers.add(next_follow_up(draft, problems))

    assert answers == {AskCell(Cell.SIDE, Missing.SIDE)}


def test_one_question_at_a_time_walks_the_order() -> None:
    """问一件、解决一件，追问就照顺序表往下走。
    依次是方向、确认币、三个数对不上、手续费、时间、备注。
    """
    draft = complete()
    asked: list[FollowUp] = []
    left = list(SEVERAL)
    while left:
        problems = DraftProblems(
            missing=tuple(item for item in left if isinstance(item, Missing)),
            violations=tuple(item for item in left if isinstance(item, Violation)),
        )
        follow_up = next_follow_up(draft, problems)
        asked.append(follow_up)
        left.remove(follow_up.because)

    assert [follow_up.because for follow_up in asked] == [
        Missing.SIDE,
        Missing.COIN_CONFIRMATION,
        Violation.AMOUNTS_DISAGREE,
        Missing.FEE,
        Violation.IN_THE_FUTURE,
        Violation.NOTE_TOO_LONG,
    ]


def test_a_draft_without_problems_has_nothing_to_ask() -> None:
    """草稿没有任何毛病时，没有可追问的，会报错。"""
    with pytest.raises(ValueError, match="nothing to ask"):
        next_follow_up(complete(), DraftProblems(missing=(), violations=()))


def test_an_empty_draft_is_asked_its_side_first() -> None:
    """只有一句「记一笔」、别的都没有的草稿，先问买卖方向。"""
    draft = TradeDraft(raw_text="记一笔")
    problems = check(draft)
    assert isinstance(problems, DraftProblems)

    assert next_follow_up(draft, problems) == AskCell(Cell.SIDE, Missing.SIDE)


# --- 把总数抄进成交价：一个对的回答就能解决 ---

TOTAL_AS_PRICE = complete(
    quantity=Decimal("0.02"), price=Decimal("1898"), total=Decimal("1898"), fee=Decimal("0")
)


def test_a_total_copied_into_the_price_asks_which_amount_is_wrong() -> None:
    """数量 0.02、成交价 1898、总数 1898，总数被抄进了成交价。
    追问哪一个数错了，并带上这三个数。
    """
    problems = check(TOTAL_AS_PRICE)
    assert problems == DraftProblems(missing=(), violations=(Violation.AMOUNTS_DISAGREE,))

    follow_up = next_follow_up(TOTAL_AS_PRICE, problems)

    assert follow_up == AskWhichCell(AMOUNT_CELLS, Violation.AMOUNTS_DISAGREE)
    assert [value_of(TOTAL_AS_PRICE, cell) for cell in follow_up.cells] == [
        Decimal("0.02"),
        Decimal("1898"),
        Decimal("1898"),
    ]


@pytest.mark.parametrize("right_price", [Decimal("94900"), None], ids=["the price", "not said"])
def test_one_right_answer_about_the_price_settles_it(right_price: Decimal | None) -> None:
    """把成交价改成对的 94900，或者清空，都能解决。
    得到数量 0.02、成交价 94900、总数 1898 的记录。
    """
    fixed = with_value(TOTAL_AS_PRICE, Cell.PRICE, right_price)

    record = check(fixed)

    assert isinstance(record, TradeRecord)
    assert (record.quantity, record.price, record.total) == (
        Decimal("0.02"),
        Decimal("94900"),
        Decimal("1898"),
    )


# --- 读一个格子、换一个格子的值 ---


@pytest.mark.parametrize("cell", list(Cell), ids=lambda cell: cell.name)
def test_a_cell_can_be_read_emptied_and_filled_again(cell: Cell) -> None:
    """每个格子都能读出值、清空、再填回去。
    填回去后，和原来的草稿完全一样。
    """
    draft = complete(total=Decimal("1898"), platform="OKX", note="fine")
    draft = dataclasses.replace(draft, quote="USDT")
    value = value_of(draft, cell)
    assert value is not None

    emptied = with_value(draft, cell, None)

    assert value_of(emptied, cell) is None
    assert with_value(emptied, cell, value) == draft


def test_a_value_of_the_wrong_type_is_a_mistake_of_the_caller() -> None:
    """给格子填错类型的值（成交价填成文字、方向填成文字），
    是调用方的错，会报错。
    """
    with pytest.raises(TypeError, match="price"):
        with_value(complete(), Cell.PRICE, "94900")
    with pytest.raises(TypeError, match="side"):
        with_value(complete(), Cell.SIDE, "buy")


def test_every_destination_is_used() -> None:
    """每一种去处，顺序表里至少用到一次。"""
    assert {destination for _, destination in FOLLOW_UP_ORDER} == set(Destination)
