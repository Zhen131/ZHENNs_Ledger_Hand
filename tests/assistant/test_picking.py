"""这个文件测怎么读用户的回答：用户选了列出来的哪一笔买卖，和哪个数跟着变。

回答由固定的规则来读，从不交给模型。
它存在是为了防读错编号：读错了，改或删就会落到用户没选的那笔买卖上。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.picking import (
    NotPicked,
    Picked,
    is_cancel,
    read_follower,
    read_pick,
)
from ledger_hand.core.trade import Amount


@pytest.mark.parametrize(
    "answer",
    [
        "2",
        "#2",
        "No. 2",
        "第二笔",
        "第2个",
        "第二",
        "选第二个",
        "第 2 笔",
        "second",
        "the second one",
        "the 2nd",
        "2nd",
        "the second trade",
        "２",
        "第二笔。",
    ],
)
def test_ways_of_saying_the_second(answer: str) -> None:
    """列了 3 笔时，15 种说「第二笔」的写法，都读成第 2 笔。

    例如「2」「第二笔」「选第二个」「second」「2nd」，还有全角的「２」。
    """
    assert read_pick(answer, 3) == Picked(number=2)


@pytest.mark.parametrize("answer", ["最后一笔", "最后那笔", "the last one", "Last", "最后"])
def test_ways_of_saying_the_last(answer: str) -> None:
    """列了 4 笔时，「最后一笔」「the last one」「Last」等 5 种写法，都读成第 4 笔。"""
    assert read_pick(answer, 4) == Picked(number=4)


@pytest.mark.parametrize("answer", ["3", "第三笔", "third", "0", "第十笔"])
def test_a_number_outside_the_list_is_not_taken(answer: str) -> None:
    """只列了 2 笔时，说第 3 笔、第十笔或 0，都不收，说明里写「从 1 到 2」。"""
    picked = read_pick(answer, 2)
    assert isinstance(picked, NotPicked)
    assert "runs from 1 to 2" in picked.why


@pytest.mark.parametrize(
    "answer",
    ["BTC那笔", "早上那笔", "两笔都删", "2笔", "第二笔和第一笔", "", "the second and first"],
)
def test_anything_else_is_not_read(answer: str) -> None:
    """说不出编号的回答，例如「BTC那笔」「两笔都删」「2笔」、同时说两个编号、空字符串，都读不出。

    说明里写「could not read」。
    """
    picked = read_pick(answer, 3)
    assert isinstance(picked, NotPicked)
    assert "could not read" in picked.why


OFFERED = (Amount.TOTAL, Amount.PRICE)


@pytest.mark.parametrize(
    ("answer", "follows"),
    [
        ("1", Amount.TOTAL),
        ("第一种", Amount.TOTAL),
        ("the first one", Amount.TOTAL),
        ("总额", Amount.TOTAL),
        ("总额跟着变", Amount.TOTAL),
        ("让总额跟着变", Amount.TOTAL),
        ("total", Amount.TOTAL),
        ("2", Amount.PRICE),
        ("第二种", Amount.PRICE),
        ("成交价", Amount.PRICE),
        ("price", Amount.PRICE),
        ("单价跟着变", Amount.PRICE),
    ],
)
def test_which_amount_follows(answer: str, follows: Amount) -> None:
    """问「成交金额还是成交价跟着变」时，说「1」「总额」「total」等读成成交金额。

    说「2」「成交价」「price」「单价跟着变」等读成成交价。
    """
    assert read_follower(answer, OFFERED) is follows


@pytest.mark.parametrize("answer", ["3", "数量", "quantity", "随便", "都行", ""])
def test_an_amount_not_offered_or_no_amount_is_not_taken(answer: str) -> None:
    """回答选了没提供的数（3、数量、quantity），或没选（「随便」「都行」、空），都读不出。"""
    assert read_follower(answer, OFFERED) is None


def test_cancel_takes_the_recording_flows_words() -> None:
    """「cancel」「取消」读成取消，和记账流程用的词一样；「算了吧」不算取消。"""
    assert is_cancel("cancel")
    assert is_cancel("取消")
    assert not is_cancel("算了吧")
