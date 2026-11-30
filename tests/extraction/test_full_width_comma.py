"""这个文件测两个数之间夹着一个全角逗号「，」时，怎么断数。
中文里「，」常是分句的逗号，「63,000，1.5」是两个数：一个成交价，加下一笔的数量。
也有人拿它分千位，「94，900」是一个数。由核心读数的那段定：对两边合起来有把握，才算一个数。
所以当小数点用的「1，5」读成两个数。半角逗号不受影响。
它存在是为了防相邻两笔的数被连成一个，抄成成交价时被判成切开了数。
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal

import pytest

from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.extraction import passage as passage_module
from ledger_hand.extraction.extractor import Extracted
from ledger_hand.extraction.issues import Issue, IssueKind
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss
from ledger_hand.extraction.passage_numbers import number_runs, number_spans
from ledger_hand.extraction.reply_table import Field
from tests.extraction.scripted_runs import row, run, table

TWO_TRADES = "0.1 BTC @ 63,000，1.5 ETH @ 2,410"
TWO_ROWS = (
    row(side="sell", coin="BTC", quantity="0.1 BTC", price="63,000"),
    row(side="sell", coin="ETH", quantity="1.5 ETH", price="2,410"),
)
PRICE_THEN_COUNT = "价格 3000，2 个"
PRICE_THEN_COUNT_ROW = row(side="buy", coin="ETH", quantity="2 个", price="3000")
HALF_WIDTH = "价格 3000,2 个"


def extracted(passage: str, *rows: dict[str, str]) -> Extracted:
    """这个函数用给定的几行当假模型的回复来抽取，交回抽取成功的结果。"""
    result, _ = run(passage, table(*rows))
    assert isinstance(result, Extracted), result
    return result


def kinds(result: Extracted) -> list[IssueKind]:
    """这个函数列出结果里每条问题的种类。"""
    return [issue.kind for issue in result.issues]


def numbers(text: str, commas: set[int]) -> list[str]:
    """这个函数列出 `text` 里读出的每个数；`commas` 是全角逗号所在的位置。"""
    return [text[start:end] for start, end in number_spans(text, commas)]


@contextmanager
def without_full_width_places() -> Iterator[None]:
    """这个函数把查找换回旧的做法：不告诉它哪里是全角逗号。"""
    with pytest.MonkeyPatch.context() as patch:
        for name, function in (("number_spans", number_spans), ("number_runs", number_runs)):
            patch.setattr(passage_module, name, _ignoring_commas(function))
        yield


def _ignoring_commas(
    function: Callable[[str], list[tuple[int, int]]],
) -> Callable[..., list[tuple[int, int]]]:
    """这个函数把找数的函数包一层，让它忽略全角逗号的位置。"""
    return lambda text, _commas=(): function(text)


# --- 数在哪里结束 --------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "commas", "expected"),
    [
        ("94,900", {2}, ["94,900"]),
        ("63,000,1.5", {6}, ["63,000", "1.5"]),
        ("3000,2", {4}, ["3000", "2"]),
        ("1,5", {1}, ["1", "5"]),
        ("1,234,567", {1, 5}, ["1,234,567"]),
        ("12,345,6", {2, 6}, ["12,345", "6"]),
        ("1,5,000", {1, 3}, ["1", "5,000"]),
        ("63,000,1.5", set(), ["63,000,1.5"]),
        ("3000,2", set(), ["3000,2"]),
    ],
)
def test_a_full_width_comma_ends_a_number_unless_the_reader_is_sure_of_both_sides(
    text: str, commas: set[int], expected: list[str]
) -> None:
    """全角逗号两边合起来读，读数的那段有把握，才算一个数；没把握就在逗号处断开成两个数。
    例：「94，900」「1，234，567」是一个数，「63,000，1.5」「3000，2」「1，5」断成两个。
    半角逗号（没标全角位置）不受影响，「3000,2」仍是一个数。
    """
    assert numbers(text, commas) == expected


def test_the_passage_finds_where_the_full_width_commas_stood() -> None:
    """`Passage(TWO_TRADES)` 里找出四个数：0.1、63,000、1.5、2,410。「价格 94，900」是一个数。
    半角逗号的「价格 3000,2 个」也是一个数「3000,2」。
    """
    assert Passage(TWO_TRADES).numbers == (
        ("0.1", "0.1"),
        ("63,000", "63,000"),
        ("1.5", "1.5"),
        ("2,410", "2,410"),
    )
    assert Passage("价格 94，900").numbers == (("94，900", "94,900"),)
    assert Passage(HALF_WIDTH).numbers == (("3000,2", "3000,2"),)


# --- 模型抄对了片段时的抽取 ----------------------------------------------


def test_a_price_and_the_next_quantity_are_no_longer_taken_for_one_number() -> None:
    """「0.1 BTC @ 63,000，1.5 ETH @ 2,410」两笔，模型抄成交价「63,000」，没有「切开了数」的问题。
    也没有「有数没用上」的问题，两份草稿是（数量 0.1，成交价 63000）和（数量 1.5，成交价 2410）。
    """
    result = extracted(TWO_TRADES, *TWO_ROWS)

    assert IssueKind.CUTS_A_NUMBER not in kinds(result)
    assert IssueKind.NUMBERS_LEFT_OVER not in kinds(result)
    assert [(draft.quantity, draft.price) for draft in result.drafts] == [
        (Decimal("0.1"), Decimal("63000")),
        (Decimal("1.5"), Decimal("2410")),
    ]


def test_before_the_rule_the_same_reply_cut_numbers() -> None:
    """查找换回旧做法后，同样的回复会出问题：成交价「63,000」被判成切开了数。
    还多一条「有数没用上」，数是「63,000，1.5」。这证明新规矩是必要的。
    """
    with without_full_width_places():
        result = extracted(TWO_TRADES, *TWO_ROWS)

    assert (
        Issue(kind=IssueKind.CUTS_A_NUMBER, draft=0, field=Field.PRICE, phrase="63,000")
        in result.issues
    )
    assert Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("63,000，1.5",)) in result.issues


def test_a_price_and_then_a_count_are_two_numbers() -> None:
    """「价格 3000，2 个」里，3000 和 2 是两个数：成交价 3000，数量 2，没有这两种问题。"""
    result = extracted(PRICE_THEN_COUNT, PRICE_THEN_COUNT_ROW)

    assert IssueKind.CUTS_A_NUMBER not in kinds(result)
    assert IssueKind.NUMBERS_LEFT_OVER not in kinds(result)
    assert (result.drafts[0].price, result.drafts[0].quantity) == (Decimal("3000"), Decimal("2"))


@pytest.mark.parametrize("copied", ["94，900", "94,900"])
def test_a_full_width_comma_grouping_thousands_still_makes_one_number(copied: str) -> None:
    """「价格 94，900」是一个数。抄成「94，900」或「94,900」，成交价都读成 94900。
    没有「有数没用上」的问题；抄「900」仍判成切开了这个数。
    """
    result = extracted("价格 94，900", row(side="buy", coin="BTC", price=copied))

    assert result.drafts[0].price == Decimal("94900")
    assert IssueKind.NUMBERS_LEFT_OVER not in kinds(result)
    assert Passage("价格 94，900").find_number("900") is PieceMiss.CUTS_A_NUMBER


def test_a_half_width_comma_gives_what_it_gave_before() -> None:
    """「价格 3000,2 个」写的是半角逗号：现在的结果和旧做法一模一样，都带一条「切开了数」的问题。"""
    now = extracted(HALF_WIDTH, PRICE_THEN_COUNT_ROW)
    with without_full_width_places():
        before = extracted(HALF_WIDTH, PRICE_THEN_COUNT_ROW)

    assert now == before
    assert IssueKind.CUTS_A_NUMBER in kinds(now)


def test_a_full_width_comma_as_a_decimal_mark_gives_two_numbers() -> None:
    """「价格 1，5」里的「，」当小数点用，读成两个数 1 和 5，两个都找得到。
    成交价抄「1，5」读不准，成交价留空；抄「1」，成交价是 1，还多一条「5 没用上」。
    """
    passage = Passage("价格 1，5")

    assert passage.numbers == (("1", "1"), ("5", "5"))
    assert isinstance(passage.find_number("1"), Piece)
    assert isinstance(passage.find_number("5"), Piece)

    whole = extracted("价格 1，5", row(side="buy", coin="BTC", price="1，5"))
    assert whole.drafts[0].price is None
    assert IssueKind.NUMBER_UNSURE in kinds(whole)

    first = extracted("价格 1，5", row(side="buy", coin="BTC", price="1"))
    assert first.drafts[0].price == Decimal("1")
    assert Issue(kind=IssueKind.NUMBERS_LEFT_OVER, numbers=("5",)) in first.issues


# --- 每一种短文本 ----------------------------------------------------------

ALPHABET = ("1", "0", "5", ".", ",", "，")
LONGEST = 6


def every_text() -> Iterator[str]:
    """这个函数按字符表 1、0、5、点、逗号、全角逗号，列出长度 1 到 6 的每一种组合。"""
    for length in range(1, LONGEST + 1):
        for characters in itertools.product(ALPHABET, repeat=length):
            yield "".join(characters)


def test_a_number_spans_a_full_width_comma_only_when_the_reader_is_sure_of_it() -> None:
    """对每一种短文本，凡是读出的数里带着全角逗号的，读数的那段都读得成数。"""
    wrong: list[tuple[str, str]] = []
    for text in every_text():
        for written, _ in Passage(text).numbers:
            if "，" in written and not isinstance(read_number(written), Recognised):
                wrong.append((text, written))

    assert wrong == []


def test_the_full_width_rule_only_ever_cuts_a_run_and_never_joins_one() -> None:
    """对每一种短文本，全角逗号的规矩只会把一串数字断开，不会把两串连起来。"""
    wrong: list[str] = []
    for text in every_text():
        tidy = text.replace("，", ",")
        commas = {place for place, character in enumerate(text) if character == "，"}
        old_runs = number_runs(tidy)
        for start, end in number_runs(tidy, commas):
            if not any(old_start <= start and end <= old_end for old_start, old_end in old_runs):
                wrong.append(text)

    assert wrong == []
