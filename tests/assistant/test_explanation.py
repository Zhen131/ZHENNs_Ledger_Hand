"""这个文件测模型写在表旁边的话，和没查账本时的回答，能不能给用户看。

话里每个阿拉伯数字，都得在交给模型的表里，或在用户刚说的话里。对不上，就不用这句话。
它存在是为了防模型编出账本里没有的数，让用户把它当成真的金额。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.explanation import (
    LONGEST_EXPLANATION,
    check_explanation,
    check_plain_answer,
    numbers_in,
)

HEADER = ("Time: 2026-10-01 to 2026-10-31", "Asset: all assets", "Trades in this time: 2")
RESULT = '{"by_currency":[{"currency":"USDT","spent_on_buys":"61940"}]}'
SAID = "我10月一共买了多少钱的币"
AGAINST = (*HEADER, RESULT, SAID)


def test_only_arabic_digits_count_with_their_point_and_thousands_commas() -> None:
    """只认阿拉伯数字，连着小数点和千位逗号一起取，全角数字当普通数字读。

    例如「61,940」和「0.0081」各算一个数，「一共两笔」里没有数。
    """
    assert numbers_in("你10月一共买入了两笔，共 61,940 USDT，0.0081 个") == (
        "10",
        "61,940",
        "0.0081",
    )
    assert numbers_in("2026-10-06") == ("2026", "10", "06")
    assert numbers_in("共２笔") == ("2",)
    assert numbers_in("一共两笔") == ()


def test_a_comma_between_two_numbers_is_not_a_thousands_comma() -> None:
    """逗号后面不是正好三位数字时，不当千位逗号，前后拆成两个数：「2,61940」「1,2」。"""
    assert numbers_in("2,61940") == ("2", "61940")
    assert numbers_in("1,2") == ("1", "2")


def test_words_whose_every_number_is_in_the_table_pass() -> None:
    """话里的 10 在表头和用户的话里，61,940 在表里（写作 61940），就放行。"""
    assert check_explanation("你10月一共买入了两笔，共 61,940 USDT", AGAINST) is None


def test_one_number_not_in_the_table_withholds_the_words() -> None:
    """话里写 61,950，而表里只有 61,940，就不用这句话，原因里写明 61,950 对不上。"""
    withheld = check_explanation("你10月一共买入了两笔，共 61,950 USDT", AGAINST)

    assert withheld is not None
    assert withheld.reason == "61,950 is not in what the ledger returned"


def test_numbers_are_compared_by_value() -> None:
    """数按大小比，不按写法：表里是 1000.5，话里写 1000.50、1,000.5、1000.5000 都放行。"""
    against = ('{"total":"1000.5"}',)

    assert check_explanation("1000.50", against) is None
    assert check_explanation("1,000.5", against) is None
    assert check_explanation("1000.5000", against) is None


def test_a_number_rounded_is_not_the_number() -> None:
    """表里是 281.394，话里写成四舍五入的 281.39，算对不上，不放行。"""
    withheld = check_explanation("about 281.39", ('{"total":"281.394"}',))

    assert withheld is not None


def test_a_date_counts_as_its_parts() -> None:
    """表头写「2026-10-06」，话里的「10/6」和「10月6号」放行，「10月7号」不放行。"""
    against = ("Time: 2026-10-06",)

    assert check_explanation("On 10/6 there were trades", against) is None
    assert check_explanation("10月6号", against) is None
    assert check_explanation("10月7号", against) is not None


def test_numbers_the_user_said_may_be_said_back() -> None:
    """用户说「最近7天」，话里复述「7天」，这个 7 来自用户的话，放行。"""
    assert check_explanation("最近7天没有交易", ("Trades: 0", "最近7天我买了什么")) is None


def test_words_too_long_are_withheld() -> None:
    """话比长度上限多一个字，就不用，原因里写「longer than」。"""
    withheld = check_explanation("好" * (LONGEST_EXPLANATION + 1), AGAINST)

    assert withheld is not None
    assert "longer than" in withheld.reason


@pytest.mark.parametrize(
    "words",
    ["比特币明天大概 61000", "可能涨到 65,000", "现在价格 0.5", "2026年会涨"],
)
def test_an_answer_with_no_lookup_holds_no_amount(words: str) -> None:
    """没查账本的回答里，有三位以上的数字，或带小数点的数，就算像金额，不能用。

    四种：61000；65,000；0.5；2026。
    """
    withheld = check_plain_answer(words)

    assert withheld is not None
    assert "looks like an amount" in withheld.reason


@pytest.mark.parametrize(
    "words",
    ["你可以问我 10 月的交易", "我能答四样：交易、汇总、持仓、资产", "I can't tell you that."],
)
def test_an_answer_with_no_lookup_and_no_amount_passes(words: str) -> None:
    """没查账本的回答里，只有两位的 10，或没有阿拉伯数字，就放行。"""
    assert check_plain_answer(words) is None
