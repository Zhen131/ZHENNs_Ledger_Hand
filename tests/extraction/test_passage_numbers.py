"""这个文件测「认出一段文字里写的每个数」这一步。
它存在是为了防两种错：把一个数认成两个，或把两个数认成一个。
认数的规矩宁可多认：任何可能是数的一串字符都算一个数。
这样抄出的片段才不会把数从中间切开。文字都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction.passage_numbers import number_runs, number_spans


def numbers_in(text: str) -> list[str]:
    """这个函数交回 `text` 里每个数的原文，按先后放。"""
    return [text[start:end] for start, end in number_spans(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("bought 0.02 BTC at 94,900", ["0.02", "94,900"]),
        ("1.2k", ["1.2k"]),
        ("3w", ["3w"]),
        ("5K and 2W", ["5K", "2W"]),
        ("8万刀", ["8万"]),
        ("两万三", ["两万三"]),
        ("九万四千九", ["九万四千九"]),
        ("9万4900", ["9万4900"]),
        ("1亿5000万", ["1亿5000万"]),
        ("零点五", ["零点五"]),
        ("9点40", ["9点40"]),
        ("三点五", ["三点五"]),
        ("壹万贰仟", ["壹万贰仟"]),
        ("兩萬", ["兩萬"]),
        ("二〇二六年", ["二〇二六"]),
        ("94.900", ["94.900"]),
        ("1,5", ["1,5"]),
        ("1,234,567.89", ["1,234,567.89"]),
    ],
)
def test_one_number_is_one_run(text: str, expected: list[str]) -> None:
    """一个数写成一串时，认成一个数，十八组都是。
    例如「94,900」「1.2k」「8万刀」里的「8万」「两万三」「9点40」「1,234,567.89」。
    """
    assert numbers_in(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("9:40", ["9", "40"]),
        ("2026-10-03", ["2026", "10", "03"]),
        ("10/2", ["10", "2"]),
        ("94, 900", ["94", "900"]),
        ("price 94900.", ["94900"]),
        ("94,900,", ["94,900"]),
        ("9 点 40", ["9", "40"]),
        ("10 月 2 号", ["10", "2"]),
        ("0.5 BTC 和 2 ETH", ["0.5", "2"]),
        ("65000 一共", ["65000", "一"]),
        ("一共6000", ["一", "6000"]),
        ("再买一个 65000", ["一", "65000"]),
        ("2 USDT一笔", ["2", "一"]),
    ],
)
def test_separate_numbers_are_separate_runs(text: str, expected: list[str]) -> None:
    """中间隔着别的字符的数，认成几个数，十三组都是。
    例如「9:40」「2026-10-03」认成几段，「9 点 40」认成 9 和 40。
    「65000 一共」里的「一」也算一个数。
    """
    assert numbers_in(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5ku", ["5"]),
        ("50u", ["50"]),
        ("5kBONK", ["5"]),
        ("5k个", ["5k"]),
        ("5k,", ["5k"]),
        ("k5", ["5"]),
    ],
)
def test_a_k_or_w_belongs_to_the_number_only_when_no_letter_follows(
    text: str, expected: list[str]
) -> None:
    """数后面的 k 或 w，只在它后面没有英文字母时才算这个数的一部分。
    「5k个」「5k,」认成 5k，「5ku」「50u」「5kBONK」只认 5 或 50。
    """
    assert numbers_in(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("一下", ["一"]),
        ("十分", ["十"]),
        ("万一", ["一"]),
        ("一点", ["一"]),
        ("两笔", ["两"]),
        ("二饼", ["二"]),
    ],
)
def test_chinese_number_characters_count_even_inside_other_words(
    text: str, expected: list[str]
) -> None:
    """中文数字出现在别的词里，也被认成数。
    例如「一下」里的「一」，「十分」里的「十」，「两笔」里的「两」。
    「万一」里只认「一」，单独的「万」不算数。
    """
    assert numbers_in(text) == expected


def test_digits_of_other_scripts_count() -> None:
    """别的文字的数字也算数：两个阿拉伯-印度数字写的「35」认成一个数。"""
    assert numbers_in("\N{ARABIC-INDIC DIGIT THREE}\N{ARABIC-INDIC DIGIT FIVE} coins") == [
        "\N{ARABIC-INDIC DIGIT THREE}\N{ARABIC-INDIC DIGIT FIVE}"
    ]


def test_a_place_word_alone_does_not_begin_a_number() -> None:
    """单独的「万」「千」这种位，前面没有数字时，不算数的开头。
    「百分之 万 千」里认不出数。
    """
    assert numbers_in("百分之 万 千") == []


def test_a_text_without_numbers_has_none() -> None:
    """文字是空的，或者里面没有数时，认不出任何数。"""
    assert numbers_in("") == []
    assert numbers_in("今天行情好无聊 nothing traded") == []


def test_a_long_text_is_read_in_one_pass() -> None:
    """文字很长时也认得出来：「买了 0.1 BTC，」重复 2000 遍，认出 2000 个数。
    10 万个 `9` 连着写，认成一个数。（测试里没有设时间上限。）
    """
    text = "买了 0.1 BTC，" * 2000

    assert len(numbers_in(text)) == 2000
    assert numbers_in("9" * 100_000) == ["9" * 100_000]


# --- 数字后面「一个」「一股」「一共」里的「一」：要切开 ----------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3000一个", ["3000", "一"]),
        ("13.2一个", ["13.2", "一"]),
        ("150一枚", ["150", "一"]),
        ("94900一个BTC", ["94900", "一"]),
        ("0.42一个", ["0.42", "一"]),
        ("3点5一个", ["3点5", "一"]),
        ("1,234一个", ["1,234", "一"]),
        ("1千零5一个", ["1千零5", "一"]),
        ("3000一颗", ["3000", "一"]),
        ("3000一個", ["3000", "一"]),
        ("65000一共", ["65000", "一"]),
        ("65000一共6500", ["65000", "一", "6500"]),
        ("70一股", ["70", "一"]),
        ("1.5一股", ["1.5", "一"]),
    ],
)
def test_a_number_ending_in_a_digit_then_one_and_a_word_it_begins_is_cut_before_the_one(
    text: str, expected: list[str]
) -> None:
    """阿拉伯数字后面紧跟「一」，「一」后面又是量词、「股」或「共」时，在「一」前面切开。
    量词是个、個、枚、颗、顆，十四组，例如「一个」「一枚」「一颗」「一股」「一共」。
    例如「3000一个」认成 3000 和一，「65000一共6500」认成三个数。
    """
    assert numbers_in(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1千零5", ["1千零5"]),
        ("2万零3百", ["2万零3百"]),
        ("1亿零5万", ["1亿零5万"]),
        ("3万零5", ["3万零5"]),
        ("1,234两个", ["1,234两"]),
        ("3零5", ["3零5"]),
        ("两万三0", ["两万三0"]),
        ("第一3000", ["一3000"]),
        ("3000壹", ["3000壹"]),
        ("3000一", ["3000一"]),
        ("3000一千", ["3000一千"]),
        ("3000一万个", ["3000一万"]),
        ("30万一个", ["30万一"]),
        ("2三千", ["2三千"]),
        ("3四十个", ["3四十"]),
        ("两3千", ["两3千"]),
        ("3000壹个", ["3000壹"]),
        ("65000一直没动", ["65000一"]),
        ("65000一下", ["65000一"]),
        ("70一手", ["70一"]),
        ("65000一 共", ["65000一"]),
        ("六万五一共", ["六万五一"]),
        ("十一个", ["十一"]),
        ("70每股", ["70"]),
    ],
)
def test_every_other_mixture_of_the_two_writings_stays_one_run(
    text: str, expected: list[str]
) -> None:
    """别的混着写的仍认成一个数，二十四组，例如「1千零5」「3000一」。
    「65000一直没动」认成「65000一」：「一直」「一下」「一手」的「一」后不是量词、「股」或「共」。
    「十一个」「六万五一共」的「一」前不是阿拉伯数字，不切。「70每股」只认 70。
    """
    assert numbers_in(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "9万4",
        "30万一",
        "5十",
        "3十5",
        "3点五",
        "三点5",
        "1亿5000万",
        "3万五",
        "9千9",
        "12万3",
        "2拾",
    ],
)
def test_the_two_writings_still_join_through_a_place_or_a_point(text: str) -> None:
    """阿拉伯数字和中文数字通过「万、千」这类位或「点」连着写时，认成一个数。
    十一组，例如「9万4」「30万一」「3点五」「1亿5000万」。
    """
    assert numbers_in(text) == [text]


@pytest.mark.parametrize(
    "text", ["两三千", "一亿五千", "三四十", "九万四千九", "零点五", "二〇二六", "一万", "一万五"]
)
def test_a_run_of_chinese_number_characters_alone_stays_one_number(text: str) -> None:
    """只由中文数字连成的一串，认成一个数，八组。
    例如「两三千」「一亿五千」「二〇二六」「一万五」。
    """
    assert numbers_in(text) == [text]


@pytest.mark.parametrize(
    "text", ["94900", "94,900", "1.25", "1,234", "1,5", "94.900", "1.2k", "65001"]
)
def test_a_run_of_decimal_digits_alone_stays_one_number(text: str) -> None:
    """只由阿拉伯数字（可带点、逗号或 k）连成的一串，认成一个数，八组。
    例如「94,900」「1.25」「1,5」「1.2k」。
    """
    assert numbers_in(text) == [text]


def test_the_runs_are_the_numbers_before_anything_is_cut_off() -> None:
    """「3000一个」在切开之前是一整串，起点 0、终点 5（从 0 数）。
    切开之后是 3000（起点 0、终点 4）和一（起点 4、终点 5）两个数。
    """
    assert number_runs("3000一个") == [(0, 5)]
    assert number_spans("3000一个") == [(0, 4), (4, 5)]
