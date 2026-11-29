"""这个文件测怎么分辨一种情况。模型抄的时间，是照用户原话抄的，还是从更长的时间里切出来的。

比如用户说「9月13号」，模型只抄「9月」，查询就比用户要的宽，会找到别的买卖。
它存在是为了防改或删时，因为时间被切短而动到不该动的买卖。
"""

from __future__ import annotations

import pytest

from ledger_hand.assistant.judging import MisstepKind
from ledger_hand.assistant.period_cuts import cut_misstep, is_cut
from ledger_hand.ledger.invented_book import INVENTED_NOW, INVENTED_ZONE


def cut(words: str, *said: str) -> bool:
    """这个函数问抄的时间 `words` 在用户说的话 `said` 里是不是切出来的，用虚构账本的「现在」。"""
    return is_cut(words, said, INVENTED_NOW, INVENTED_ZONE)


@pytest.mark.parametrize(
    ("words", "said"),
    [
        ("9月", "把9月13号那笔BTC的时间改成9月13号上午10点15分"),
        ("9月", "把9月30号那笔BTC删掉"),
        ("11月", "把11月4号那笔ADA删掉"),
        ("10月1号", "10月1号到10月15号我买了什么"),
        ("10月15号", "10月1号到10月15号我买了什么"),
        ("October 1", "What did I buy from October 1 to October 15?"),
        ("12月", "2025年12月我买了什么"),
        ("10月", "10月6号那天我都做了什么交易"),
    ],
)
def test_words_cut_out_of_a_longer_time_are_cut(words: str, said: str) -> None:
    """抄的是更长时间的一截，就算切出来的。

    例如「9月」是「9月13号」的一截；「10月1号」是「10月1号到10月15号」的一端；「12月」缺了前面的年份。
    """
    assert cut(words, said)


@pytest.mark.parametrize(
    ("words", "said"),
    [
        ("10月", "10月份我买了什么"),
        ("10月", "今年10月我买了什么"),
        ("9月25号", "把9月25号那笔ADA删掉"),
        ("October 6", "Delete the trade from October 6"),
        ("上个月", "上个月我卖了什么"),
        ("this year", "How much ETH did I buy this year?"),
    ],
)
def test_a_whole_time_is_not_cut(words: str, said: str) -> None:
    """抄的是完整的一个时间，不算切出来的。
    例如「10月」前后加字（「10月份」「今年10月」）后，读出的日子不变。
    「9月25号」「October 6」「上个月」本身就是整个时间。
    """
    assert not cut(words, said)


def test_words_found_once_on_their_own_are_a_fair_copy() -> None:
    """用户一句话里，「9月」有一处是单独说的，另一处在「9月13号」里，就不算切出来的。"""
    assert not cut("9月", "9月13号那笔和9月的那些都看看")


def test_only_the_sentence_just_said_counts_when_the_words_are_in_it() -> None:
    """用户刚说的话里有这个词，只看这一句：刚说的是「9月13号」，早先单独说过「9月」也算切出来的。"""
    assert cut("9月", "9月我都买了什么", "把9月13号那笔BTC删掉")
    assert cut("11月", "11月我买了什么", "把11月4号那笔ADA删掉")


def test_words_said_only_before_on_their_own_are_a_fair_copy() -> None:
    """刚说的话里没有这个词，才看更早的话：更早单独说过「9月」，就不算切出来的。"""
    assert not cut("9月", "9月我都买了什么", "把那笔BTC删掉")


@pytest.mark.parametrize(
    ("words", "said"),
    [("October", "What did I buy in October 2026?"), ("Oct", "What did I buy in Oct 2026?")],
)
def test_a_stretch_never_ends_inside_a_number_or_a_word(words: str, said: str) -> None:
    """向两头伸长时不会停在数字或单词中间：「October 2026」不会被读成「October 2」。

    「October」「Oct」两种写法都不算切出来的。
    """
    assert not cut(words, said)


def test_a_month_before_its_day_in_english_is_still_cut() -> None:
    """英文只抄了月份「October」，原话是「October 21」，仍算切出来的。"""
    assert cut("October", "Delete the BTC sell from October 21")


def test_words_found_nowhere_are_left_to_the_copy_check() -> None:
    """抄的「2023-09-25」在原话里找不到，这里不算切出来的，留给「有没有抄原话」那道检查。"""
    assert not cut("2023-09-25", "把9月25号那笔ADA删掉")


def test_the_wrong_step_is_worded_as_a_period_not_copied() -> None:
    """切出来的时间算「没抄原话」这一种错步，说明以「'period' is '9月'」开头。"""
    misstep = cut_misstep("9月")
    assert misstep.kind is MisstepKind.NOT_COPIED
    assert misstep.detail.startswith("'period' is '9月'")
