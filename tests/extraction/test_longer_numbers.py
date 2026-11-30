"""这个文件测「抄出的数是不是一个更长的数的一部分」，由核心读数的那段来判。
「9万 4900」中间隔着空隙，读成 94900；只抄「4900」就是切开了它，这一格要留空。
它存在是为了防模型只抄半截数，把 94900 的成交价当成 4900 记下来。
也测值不变的写法不能误判，以及读数次数用完、文本很长时仍然很快。
所有话都是编的。
"""

from __future__ import annotations

import random
import time

import pytest

from ledger_hand.extraction import longer_numbers
from ledger_hand.extraction.longer_numbers import WIDEST, LongerNumbers
from ledger_hand.extraction.passage import Passage, Piece, PieceMiss


def judged(passage: str, phrase: str, allowed: tuple[str, ...] = ()) -> Piece | PieceMiss:
    """这个函数在 `passage` 里找作为数用的片段 `phrase`，交回找到的片段，或没找到的原因。"""
    return Passage(passage).find_number(phrase, allowed)


GAPS = [" ", "\t", "\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}", "  \n "]


@pytest.mark.parametrize("gap", GAPS)
@pytest.mark.parametrize(
    ("before", "phrase", "after"),
    [
        ("BTC 9万", "4900", "一个，买了 0.1 个"),
        ("ETH 两千", "5", "一个，买了 2 个"),
        ("买了 2 个 BTC，1万", "5000", "一个"),
        ("BTC 9万", "4900", "，买了 0.1 个"),
        ("1千零", "5", " 个"),
        ("十", "5", "一个"),
    ],
)
def test_the_part_after_a_gap_in_a_number_is_cut(
    gap: str, before: str, phrase: str, after: str
) -> None:
    """一个数中间隔着空隙，空隙后面那一截单独抄出来，算切开了数。
    六种写法（如「9万 4900」「两千 5」）乘五种空隙（空格、制表符、全角空格等），都是切开。
    普通的找片段拦不住它，要靠读数的那段才拦得住。
    """
    passage = before + gap + phrase + after

    assert judged(passage, phrase) is PieceMiss.CUTS_A_NUMBER
    # 只按数字串的规矩拦不住它，要靠读数的那段才拦得住。
    assert isinstance(Passage(passage).find(phrase), Piece)


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("1.2k", "1.2"),
        ("100 万", "100"),
        ("8.5万", "8.5"),
        ("2 千 个", "2"),
        ("5 十", "5"),
        ("1千零5", "5"),
        ("94900", "9490"),
        ("3万5", "3万"),
    ],
)
def test_a_number_the_reader_reads_as_a_longer_one_of_another_value_is_cut(
    passage: str, phrase: str
) -> None:
    """抄出的数连着旁边的字，读数的那段会读成值不同的更长的数，这样的抄法算切开。
    例如「1.2k」是 1200，「100 万」是一百万，「3万5」是 35000，「1千零5」是 1005。
    「9490」则是「94900」同一串数字的一截。
    """
    assert judged(passage, phrase) is PieceMiss.CUTS_A_NUMBER


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("3000 个", "3000"),
        ("3000u", "3000"),
        ("0.02 个 BTC", "0.02"),
        ("2 USDT", "2"),
        ("$ 3000", "3000"),
        ("3000一个", "3000"),
        ("13.2一个", "13.2"),
        ("150一枚", "150"),
        ("94900一个BTC", "94900"),
        ("0.42 一个", "0.42"),
        ("3000 一个", "3000"),
        ("BTC 9万 4900一个", "9万 4900"),
        ("BTC 9万 4900", "9万 4900"),
        ("BTC 0.02 94900", "0.02"),
        ("BTC 0.02 94900", "94900"),
        ("价格 94,900，数量 0.02", "94,900"),
        ("10 月 2 号买了 3 个", "3 个"),
    ],
)
def test_a_wider_stretch_of_the_same_value_or_no_number_at_all_is_no_cut(
    passage: str, phrase: str
) -> None:
    """往外加宽后值不变（只多了单位、量词、空隙），或根本不成更长的数，就不算切开。
    例如「3000 个」「3000一个」「$ 3000」「BTC 9万 4900」整个抄，都找得到，原样返回。
    """
    found = judged(passage, phrase)

    assert isinstance(found, Piece), found
    assert found.text == phrase


def test_two_numbers_with_only_a_gap_between_are_two_numbers_to_the_reader() -> None:
    """「BTC 0.02 94900」中间只隔着空隙，读数的那段读它不准，不当成一个数。
    所以单抄「0.02」或「94900」都找得到。
    """
    assert isinstance(judged("BTC 0.02 94900", "0.02"), Piece)
    assert isinstance(judged("BTC 0.02 94900", "94900"), Piece)


def test_a_gap_the_reader_does_not_read_across_is_not_judged() -> None:
    """读数的那段把「3 w」「1.2 k」当成带不认识单位的数，不读成 30000 或 1200。
    所以单抄「3」或「1.2」，都找得到。
    """
    assert isinstance(judged("3 w", "3"), Piece)
    assert isinstance(judged("1.2 k", "1.2"), Piece)


def test_a_phrase_the_reader_cannot_read_is_left_to_the_conversion() -> None:
    """「9 点多」读数的那段读不出是数，这里不判，照样找得到，留给后面的转换去说它哪里不对。"""
    assert isinstance(judged("大概 9 点多", "9 点多"), Piece)


def test_the_unit_words_allowed_are_the_readers_too() -> None:
    """「买了 500 BONK」里抄「500」，不管给不给单位词 `BONK`，都找得到。"""
    passage = "买了 500 BONK"

    assert isinstance(judged(passage, "500", ("BONK",)), Piece)
    assert isinstance(judged(passage, "500"), Piece)


def test_the_same_phrase_with_other_unit_words_is_judged_again() -> None:
    """「9万 4900」里抄「4900」：不带单位词查两次得到同一个结果。
    换成带单位词 `BTC` 查，仍判为切开了数；普通的找片段则找得到。
    """
    passage = Passage("9万 4900")

    assert passage.find_number("4900", ()) is passage.find_number("4900", ())
    assert passage.find_number("4900", ("BTC",)) is PieceMiss.CUTS_A_NUMBER
    assert isinstance(passage.find("4900"), Piece)


def test_a_later_place_that_passes_is_taken() -> None:
    """「9万 4900，又一笔 4900」里抄「4900」，第一处是切开的，就取后面那一处不切开的。"""
    found = judged("9万 4900，又一笔 4900", "4900")

    assert isinstance(found, Piece)
    assert found.start == len("9万 4900，又一笔 ")


def test_a_piece_says_where_it_stands_in_the_passage() -> None:
    """话是「买了 ０.５  ＥＴＨ」（全角字符、两个空格），抄「0.5 ETH」，起止位置照原话数。"""
    found = judged("买了 ０.５  ＥＴＨ", "0.5 ETH")

    assert isinstance(found, Piece)
    assert (found.start, found.end) == (3, 3 + len("０.５  ＥＴＨ"))


def test_widening_stops_at_the_widest_and_at_characters_of_no_number() -> None:
    """文本是 100 个 1 加「 5 个 BTC」。向左最多加宽 `WIDEST`（40）个字符，向右遇到「个」就停。"""
    tidy = "1" * 100 + " 5 个 BTC"
    judge = LongerNumbers(tidy)
    phrase_start = tidy.index("5")

    starts = judge._starts(phrase_start)
    ends = judge._ends(phrase_start + 1)

    assert min(starts) == phrase_start - WIDEST
    assert ends == [phrase_start + 1]


def test_once_the_readings_are_used_up_every_question_is_answered_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """把读数次数上限改成 2：「1 2 3 4 5」里抄「3」，读数次数用完，一律判为切开。"""
    monkeypatch.setattr(longer_numbers, "MAX_READINGS", 2)

    passage = Passage("1 2 3 4 5")

    assert passage.find_number("3") is PieceMiss.CUTS_A_NUMBER


def test_a_long_passage_of_nothing_but_numbers_and_gaps_is_judged_quickly() -> None:
    """用种子 67 造 16,000 个字符的话，全是用空格隔开的小数。
    对其中最多 1,000 种不同的写法各查一遍（单位词 `BTC`），结果是找到或没找到，总共不超过 5 秒。
    """
    draw = random.Random(67)
    text = " ".join(f"{draw.randint(0, 9999)}.{draw.randint(0, 99)}" for _ in range(3000))[:16_000]
    phrases = sorted(set(text.split()))[:1000]
    passage = Passage(text)
    started = time.monotonic()

    found = [passage.find_number(phrase, ("BTC",)) for phrase in phrases]

    assert time.monotonic() - started < 5.0
    assert all(isinstance(result, Piece | PieceMiss) for result in found)


def test_one_number_in_parts_repeated_through_a_long_passage_is_judged_quickly() -> None:
    """把「9万 4900 买了；」重复写满 16,000 个字符。
    抄「4900」判为切开了数，抄全「9万 4900」找得到，总共不超过 5 秒。
    """
    passage = Passage(("9万 4900 买了；" * 2000)[:16_000])
    started = time.monotonic()

    assert passage.find_number("4900") is PieceMiss.CUTS_A_NUMBER
    assert isinstance(passage.find_number("9万 4900"), Piece)
    assert time.monotonic() - started < 5.0
