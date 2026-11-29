"""这个文件测 `read_number` 和 `write_number`：一段文字怎么读成精确的数，一个数怎么写成账本的文字。
每一种写法或说法有自己的一节。
有普通写法、逗号和小数点、全角、单位、汉字说的数、范围和大概等。
它存在是为了防读数出错。
该读准的读歪了，或不该读的被当成数，或替用户挑了一个读法，都算出错。
读出的数会变成买卖的数量、成交价和手续费，读错就记错账。所有数额都是编的。
"""

from __future__ import annotations

import decimal
import itertools
import random
import re
import sys
import time
import unicodedata
from decimal import Decimal

import pytest

from ledger_hand.core.coins import BUILT_IN_COINS, USDT_WORDS
from ledger_hand.core.numbers import (
    Caution,
    Doubt,
    NotANumber,
    Reading,
    Recognised,
    Unsure,
    read_number,
    write_number,
)


def recognised(text: str) -> Recognised:
    """这个函数读 `text`，要求读准；没读准就让断言失败，读准了就返回读出的结果。"""
    reading = read_number(text)
    assert isinstance(reading, Recognised), f"{text!r} was read as {reading!r}"
    return reading


def written(text: str) -> str:
    """这个函数把 `text` 读出的值写成完整的数字文字，不用指数。"""
    return format(recognised(text).value, "f")


def in_another_form(text: str, capital_a: str, small_a: str) -> str:
    """这个函数把 `text` 里的普通英文字母，换成另一种字母表里对应的字母。
    `capital_a` 和 `small_a` 是那个字母表里的大写 A 和小写 a，其余字母按顺序排在后面。
    """
    return "".join(
        chr(ord(capital_a) + ord(letter) - ord("A"))
        if "A" <= letter <= "Z"
        else chr(ord(small_a) + ord(letter) - ord("a"))
        if "a" <= letter <= "z"
        else letter
        for letter in text
    )


def in_bold(text: str) -> str:
    """这个函数把 `text` 里的英文字母换成数学用的粗体字母。"""
    return in_another_form(text, "\N{MATHEMATICAL BOLD CAPITAL A}", "\N{MATHEMATICAL BOLD SMALL A}")


def in_sans_serif(text: str) -> str:
    """这个函数把 `text` 里的英文字母换成数学用的无衬线字母。"""
    return in_another_form(
        text, "\N{MATHEMATICAL SANS-SERIF CAPITAL A}", "\N{MATHEMATICAL SANS-SERIF SMALL A}"
    )


def in_monospace(text: str) -> str:
    """这个函数把 `text` 里的英文字母换成数学用的等宽字母。"""
    return in_another_form(
        text, "\N{MATHEMATICAL MONOSPACE CAPITAL A}", "\N{MATHEMATICAL MONOSPACE SMALL A}"
    )


# 把 USDT 四个字母都写成上标的小字母。
USDT_IN_SUPERSCRIPT = (
    "\N{MODIFIER LETTER CAPITAL U}\N{MODIFIER LETTER SMALL S}"
    "\N{MODIFIER LETTER CAPITAL D}\N{MODIFIER LETTER CAPITAL T}"
)


# --- 普通写法 ---


@pytest.mark.parametrize(
    "text",
    [
        "0.02",
        "94900",
        "0",
        "7",
        "0.0",
        "1898.50",
        "0.020",
        "100000000",
        "0.000000033",
        "123456789.000000001",
    ],
)
def test_ordinary_number_is_read_exactly_as_written(text: str) -> None:
    """普通写的数，读出的值和原文一样，连小数末尾的 0 也留着（`0.020` 还是 `0.020`）。
    读出的结果没有单位，也没有提醒。"""
    reading = recognised(text)

    assert format(reading.value, "f") == text
    assert reading.unit is None
    assert reading.cautions == ()


@pytest.mark.parametrize(
    "text",
    [
        " 94900",
        "94900 ",
        "\t94900\n",
        "\N{NO-BREAK SPACE}94900\N{NO-BREAK SPACE}",
        "\N{IDEOGRAPHIC SPACE}94900",
    ],
)
def test_whitespace_around_a_number_is_ignored(text: str) -> None:
    """数两头的空格、制表符、换行、不换行空格、全角空格，都不影响，读出 94900。"""
    assert written(text) == "94900"


# --- 每三位数字一组的逗号 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("94,900", "94900"),
        ("1,234,567.89", "1234567.89"),
        ("1,000", "1000"),
        ("12,345", "12345"),
        ("999,999", "999999"),
        ("1,000,000,000", "1000000000"),
        ("1,234.5", "1234.5"),
        ("1,234.567", "1234.567"),
        ("100,000.00", "100000.00"),
    ],
)
def test_commas_between_groups_of_three_digits_are_dropped(text: str, value: str) -> None:
    """每三位一组的逗号（`94,900`、`1,234,567.89`）去掉后读成普通数，没有提醒。
    小数点前面有逗号分组、后面是三位小数的 `1,234.567`，读成 1234.567。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.cautions == ()


# --- 有不止一种读法的分隔符 ---


@pytest.mark.parametrize(
    "text",
    [
        "1,5",
        "1.234.567",
        "94.900,50",
        "0,5",
        "0,500",
        "1,23",
        "1,2345",
        "1234,567",
        "12,34,567",
        "1,234,56",
        "1.234,567",
        "1,,234",
        "1,234.567.8",
        "94 900",
        "1 234 567",
        "94\N{NARROW NO-BREAK SPACE}900",
        "94, 900",
        "0.5 0.6",
        "5.万",
        "8,万",
        "1.,5",
    ],
)
def test_separators_with_more_than_one_reading_are_not_guessed(text: str) -> None:
    """逗号、小数点或空格有不止一种读法时，不替用户挑，一律定不下。
    原因都是分隔符有歧义。
    例如 `1,5`、`1.234.567`、`94 900`、`0.5 0.6`。"""
    assert read_number(text) == Unsure(Doubt.AMBIGUOUS_SEPARATOR)


# --- 小数点可能其实是千分位 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("94.900", "94.900"),
        ("1.234", "1.234"),
        ("999.999", "999.999"),
        ("100.000", "100.000"),
        ("1.500", "1.500"),
    ],
)
def test_point_before_exactly_three_digits_is_read_as_decimal_with_a_caution(
    text: str, value: str
) -> None:
    """小数点后正好三位（`94.900`、`1.500`）时，读成小数，值和原文一样。
    结果带一条提醒：这个点可能其实是千分位。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.cautions == (Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR,)


def test_the_decimal_reading_of_such_a_point_is_the_smaller_number() -> None:
    """`94.900` 读成小数 94.9，不读成九万四千九百。"""
    assert recognised("94.900").value == Decimal("94.9")


@pytest.mark.parametrize(
    "text", ["0.900", "0.123", "1234.567", "94.90", "94.9000", "94900.123", "1,234.567"]
)
def test_point_that_cannot_be_grouping_thousands_carries_no_caution(text: str) -> None:
    """小数点不可能是千分位时，没有提醒，原因各不相同。
    例如整数部分是 0 的 `0.900`，小数不是三位的 `94.90`，整数部分超过三位的 `94900.123`。"""
    assert recognised(text).cautions == ()


# --- 全角字符 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("９４９００", "94900"),
        ("０．０２", "0.02"),
        ("９４，９００", "94900"),
        ("9４900", "94900"),
        ("１，２３４，５６７．８９", "1234567.89"),
        ("\N{IDEOGRAPHIC SPACE}９４９００\N{IDEOGRAPHIC SPACE}", "94900"),
    ],
)
def test_full_width_characters_are_read_as_their_ordinary_forms(text: str, value: str) -> None:
    """全角写的数（`９４９００`、`０．０２`、`９４，９００`）读成普通数。
    全角数字和半角数字混着写的 `9４900`，两头是全角空格的，也一样。"""
    assert written(text) == value


def test_full_width_separators_are_judged_like_ordinary_ones() -> None:
    """全角写的分隔符，和普通写法一样判断。
    全角的 `１，５` 和用全角空格隔开的 `９４　９００` 定不下。
    全角的 `９４．９００` 读准，带千分位的提醒。"""
    assert read_number("１，５") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)
    assert read_number("９４\N{IDEOGRAPHIC SPACE}９００") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)
    assert recognised("９４．９００").cautions == (Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR,)


@pytest.mark.parametrize("text", ["－５", "１ｅ５", "１＿０００", "ＮａＮ", "０。５", "００７"])
def test_full_width_spelling_does_not_let_a_refused_form_through(text: str) -> None:
    """被拒的写法换成全角，也还是不是数，不会因为写成全角就放过。
    这六条是全角的负号、指数、下划线、NaN，和中文句号的 `０。５`、前面带 0 的 `００７`。"""
    assert read_number(text) == NotANumber()


# --- 单位和货币词 ---


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("50美金", "50", "美金"),
        ("0.5个", "0.5", "个"),
        ("2 USDT", "2", "USDT"),
        ("$50", "50", "$"),
        ("50u", "50", "u"),
        ("50U", "50", "U"),
        ("0.02BTC", "0.02", "BTC"),
        ("0.02 btc", "0.02", "btc"),
        ("100 dollars", "100", "dollars"),
        ("94,900刀", "94900", "刀"),
        ("0.02 个 BTC", "0.02", "个 BTC"),
        ("3个 比特币", "3", "个 比特币"),
        ("两万三 个 USDT", "23000", "个 USDT"),
        ("50$", "50", "$"),
        ("$ 50", "50", "$"),
        (" 2  USDT ", "2", "USDT"),
        ("50\N{IDEOGRAPHIC SPACE}美金", "50", "美金"),
    ],
)
def test_unit_or_currency_word_is_split_off_and_handed_back(
    text: str, value: str, unit: str
) -> None:
    """数旁边的货币符号或单位词，被分出来原样还给调用方，值只是那个数。
    例如 `0.02 个 BTC` 读出 0.02、单位「个 BTC」，`50$` 读出 50、单位 `$`。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    ("text", "unit"),
    [("＄５０", "＄"), ("５０Ｕ", "Ｕ"), ("５０ｕｓｄｔ", "ｕｓｄｔ")],
)
def test_unit_is_handed_back_exactly_as_it_was_written(text: str, unit: str) -> None:
    """单位原样还回，全角的 `＄`、`Ｕ`、`ｕｓｄｔ` 不改成普通写法。"""
    assert recognised(text).unit == unit


def test_caution_survives_next_to_a_unit() -> None:
    """`94.900刀` 读准，单位是「刀」，千分位的提醒还在。"""
    reading = recognised("94.900刀")

    assert reading.unit == "刀"
    assert reading.cautions == (Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR,)


def test_doubt_about_the_number_is_reported_whatever_its_unit() -> None:
    """数本身有疑问时，旁边是「个」、`$` 或币名，都报分隔符有歧义。
    例如 `1,5个`，和 `50 1INCH`（50 和 1 之间的空格像分组）。"""
    assert read_number("1,5个") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)
    assert read_number("$1.234.567") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)
    assert read_number("50 1INCH") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)


@pytest.mark.parametrize(
    "text",
    [
        "$",
        "USDT",
        "个",
        "$50u",
        "$50 USDT",
        "$$50",
        "50$$",
        "50 US dollars cash",
        "0.02 个 BTC 现货",
        "5 " + "X" * 16 + " " + "X" * 16,
        "50$\N{YEN SIGN}",
        "50 $ u",
        "50u5",
        "50#",
        "50_",
        "50-",
        "u50",
        "美金50",
        "5" + "X" * 33,
    ],
)
def test_anything_beyond_one_number_and_one_unit_is_not_a_number(text: str) -> None:
    """不是「一个数加一个单位」的话，都不是数，原因各不相同。
    例如没有数的 `$`，符号和单位同时有的 `$50u`。
    还有三个词的 `50 US dollars cash`，单位在数前面的 `u50`。"""
    assert read_number(text) == NotANumber()


@pytest.mark.parametrize("text", ["3个亿", "0.5个二饼", "3仟", "5块3", "2佰", "3萬", "5点", "2俩"])
def test_word_holding_a_number_word_is_never_taken_for_a_unit(text: str) -> None:
    """数后面的词含表示数的字（亿、二、仟、佰、萬、俩），或后面跟着数（`5块3`），不当成单位，不是数。
    `5点` 的「点」被当成数的一部分，凑不成数，定不下。
    这一条只断言它们都不读准。"""
    # 要是把「个亿」当成单位，三亿就会被读成三。
    assert not isinstance(read_number(text), Recognised)


# --- 只有程序认得的单位才会还给调用方 ---

ONE_WORD_NAMES_OF_COINS = sorted(
    form
    for coin in BUILT_IN_COINS
    for form in (coin.symbol, coin.name, *coin.aliases)
    # 两个词的名字算两块，要另外测。「二饼」以表示数的字开头，也要另外测。
    if " " not in form and form != "二饼"
)

NAMES_OF_SEVERAL_WORDS = sorted(
    form
    for coin in BUILT_IN_COINS
    for form in (coin.symbol, coin.name, *coin.aliases)
    if " " in form
)

COUNTERS = ["个", "個", "枚", "颗", "顆", "coin", "coins", "token", "tokens"]


@pytest.mark.parametrize("word", sorted(USDT_WORDS))
def test_every_word_for_usdt_is_a_unit_this_program_knows(word: str) -> None:
    """USDT 的每一种叫法，原样、小写、首字母大写写在 5 后面，都读准。
    读出的值是 5，单位按写的样子还回。"""
    for written_as in (word, word.lower(), word.capitalize()):
        reading = recognised(f"5 {written_as}")

        assert reading.value == 5
        assert reading.unit == written_as


@pytest.mark.parametrize("name", ONE_WORD_NAMES_OF_COINS)
def test_every_one_word_name_of_a_built_in_coin_is_a_unit_this_program_knows(name: str) -> None:
    """内置币表里每个只有一个词的名字（符号、全名、别名，不含「二饼」），都是认得的单位。
    原样、小写、大写写在 5 后面，都读出 5，单位按写的样子还回。"""
    for written_as in (name, name.lower(), name.upper()):
        reading = recognised(f"5 {written_as}")

        assert reading.value == 5
        assert reading.unit == written_as


def test_the_built_in_table_has_names_of_several_words() -> None:
    """内置币表里有 `Bitcoin Cash` 这样由几个词组成的名字，至少五个。
    这条防止下面逐个测的那组测试是空的。"""
    assert "Bitcoin Cash" in NAMES_OF_SEVERAL_WORDS
    assert len(NAMES_OF_SEVERAL_WORDS) >= 5


@pytest.mark.parametrize("name", NAMES_OF_SEVERAL_WORDS)
def test_every_name_of_several_words_of_a_built_in_coin_is_a_unit_as_a_whole(name: str) -> None:
    """内置币表里每个由几个词组成的名字，整个算一个单位。
    原样、小写、大写写在 5 后面，都读出 5，单位按写的样子还回。"""
    for written_as in (name, name.lower(), name.upper()):
        reading = recognised(f"5 {written_as}")

        assert reading.value == 5
        assert reading.unit == written_as


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("5 Bitcoin Cash", "5", "Bitcoin Cash"),
        ("0.02 Ethereum Classic", "0.02", "Ethereum Classic"),
        ("5 NEAR Protocol", "5", "NEAR Protocol"),
        ("两万三 Shiba Inu", "23000", "Shiba Inu"),
        ("1.2k Bitcoin Cash", "1200", "Bitcoin Cash"),
        ("5Bitcoin Cash", "5", "Bitcoin Cash"),
        ("5 Bitcoin  Cash", "5", "Bitcoin  Cash"),
        (
            "5 Ｂｉｔｃｏｉｎ\N{IDEOGRAPHIC SPACE}Ｃａｓｈ",
            "5",
            "Ｂｉｔｃｏｉｎ\N{IDEOGRAPHIC SPACE}Ｃａｓｈ",
        ),
    ],
)
def test_name_of_several_words_is_handed_back_whole_and_as_written(
    text: str, value: str, unit: str
) -> None:
    """几个词的币名（`Bitcoin Cash`、`Shiba Inu`）整个当单位，原样还回。
    词中间的两个空格、全角空格也留着。
    例如 `1.2k Bitcoin Cash` 读出 1200，单位 `Bitcoin Cash`。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    "text",
    [
        # 只写了名字的一部分，或名字后面多了东西。
        "5 Cash",
        "5 Inu",
        "5 Classic",
        "5 Protocol",
        "5 Cash Bitcoin",
        "5 Bitcoin Cashs",
        "5 Bitcoin Cashk",
        "5 kBitcoin Cash",
        "5 Shiba Inus",
        "5 Ethereum Classics",
        "5 BitcoinCash",
        "0.5个Bitcoin Cash",
        "5 Bitcoin Cash个",
        # 一个认得的词，加一个不认得的词。
        "5 Bitcoin Gold",
        "5 Bitcoin SV",
        "5 Ethereum PoW",
        "5 Bitcoin Foo",
    ],
)
def test_part_of_a_name_or_a_known_word_with_an_unknown_one_is_not_a_known_unit(
    text: str,
) -> None:
    """币名只写了一部分、前后多了东西，或认得的词加不认得的词，单位都不认得。
    例如 `5 Cash`、`5 Bitcoin Cashs`、`0.5个Bitcoin Cash`、`5 Bitcoin Gold`。"""
    assert read_number(text) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize("text", ["5 Bitcoin Cash coins", "5 个 Bitcoin Cash", "5 Shiba Inu USDT"])
def test_name_of_several_words_with_a_further_word_is_not_a_number(text: str) -> None:
    """币名外面还有别的词，单位超过两个词而合起来又不是一个已知名字，整段不是数。
    例如 `5 Bitcoin Cash coins`、`5 个 Bitcoin Cash`。"""
    assert read_number(text) == NotANumber()


@pytest.mark.parametrize("counter", COUNTERS)
def test_every_counter_is_a_unit_this_program_knows(counter: str) -> None:
    """每个量词（个、個、枚、颗、顆、coin、coins、token、tokens）都是认得的单位。
    `5 个` 的单位是「个」，`0.5个` 的值是 0.5。"""
    assert recognised(f"5 {counter}").unit == counter
    assert recognised(f"0.5{counter}").value == Decimal("0.5")


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("0.02 个 BTC", "0.02", "个 BTC"),
        ("0.02个BTC", "0.02", "个BTC"),
        ("3个 比特币", "3", "个 比特币"),
        ("3枚ETH", "3", "枚ETH"),
        ("2个u", "2", "个u"),
        ("两万三 个 USDT", "23000", "个 USDT"),
        ("5 BTC USDT", "5", "BTC USDT"),
        ("5 tokens BTC", "5", "tokens BTC"),
        ("８万\N{IDEOGRAPHIC SPACE}刀", "80000", "刀"),
        ("5 ＢＴＣ", "5", "ＢＴＣ"),
        # 两个认得的名字挨着写，仍是两块，不会拼在一起去找乘数。
        # 拼起来的话，BNB 里有「bn」，SHIB 里有「shi」。
        ("5 USDT BNB", "5", "USDT BNB"),
        ("5 BNB u", "5", "BNB u"),
        ("5 SHIB BTC", "5", "SHIB BTC"),
        ("两万三 Aave SHIB", "23000", "Aave SHIB"),
    ],
)
def test_unit_made_of_known_blocks_is_handed_back_as_written(
    text: str, value: str, unit: str
) -> None:
    """单位由几块认得的词拼成时，整个原样还回。
    例如 `两万三 个 USDT` 读出 23000，单位 `个 USDT`，`5 USDT BNB` 单位是 `USDT BNB`。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    "text",
    [
        # 不在内置币表里的币和代币。
        "500 BONK",
        "5 WIF",
        "5 kas",
        "50matic",
        "5 mSOL",
        "5 wstETH",
        "5 bbSOL",
        "5 BTCB",
        # 认得的词和别的东西连写，或写成复数。
        "5 BTCUSDT",
        "5 BTCs",
        "5 USDTs",
        "5 kBONK",
        "5个币",
        "5 个 BONK",
        # 别的钱，和根本不是钱的词。
        "50 €",
        "¥700",
        "£5",
        "￥７００",
        "100块",
        "100元",
        "5块钱",
        "2 US dollars",
        "5 bucks",
        "5 units",
        "1手",
        "3张",
        "三天",
        "3号",
        "2026年",
        "两万吧",
        "两万都不止",
        "一下",
        "8万成交",
        "3个成交",
        "8万 成交",
        "5" + "X" * 32,
        # 名字里看不出有乘数的东西。
        "5 wif",
        "5 wld",
        "5 ksm",
        "5 waves",
        "5 kava",
        "5 wax",
        "5 milk",
        "5 gigachad",
        "5 millennium",
        "5 bittensor",
        "5 centrifuge",
        "3 gas",
        "3 kg",
        "3 bitcoins",
        "3 btcs",
        "3个币",
        "五块",
        "三千块",
        "5 mETH",
        "5 tBTC",
        "5 bETH",
        "5mSOL",
        "5 SOLm",
        "5 ggAVAX",
        "5 UST",
        "5 GBP",
        "5 MNT",
        "5 GMT",
    ],
)
def test_unit_with_a_block_this_program_does_not_know_is_not_handed_back(text: str) -> None:
    """单位里有一块程序不认得，就定不下，原因是单位不认得。
    有币表外的币（`5 WIF`）、连写或复数（`5 BTCUSDT`、`5 BTCs`）。
    还有别的钱（`50 €`、`100块`）和不是钱的词（`三天`、`3 kg`）。"""
    assert read_number(text) == Unsure(Doubt.UNKNOWN_UNIT)


# --- 中间没有空隙的汉字 ---


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("3个比特币", "3", "个比特币"),
        ("0.5个以太坊", "0.5", "个以太坊"),
        ("100个狗狗币", "100", "个狗狗币"),
        ("两万三枚比特币", "23000", "枚比特币"),
        ("3千个比特币", "3000", "个比特币"),
        ("3 个比特币", "3", "个比特币"),
        ("5个刀", "5", "个刀"),
        ("5个美金", "5", "个美金"),
        # 「以太」也是名字，「比特币」也是：较长的名字照样找得到。
        ("3个以太币", "3", "个以太币"),
        ("0.5个比特币现金", "0.5", "个比特币现金"),
        ("0.5个比特现金", "0.5", "个比特现金"),
        ("2颗大饼", "2", "颗大饼"),
        ("0.5個以太坊", "0.5", "個以太坊"),
        ("0.5个以太坊ETH", "0.5", "个以太坊ETH"),
        ("2 BTC个比特币", "2", "BTC个比特币"),
    ],
)
def test_run_of_chinese_characters_made_of_known_words_is_a_known_unit(
    text: str, value: str, unit: str
) -> None:
    """挨着写的一串汉字，能一个不剩地切成认得的词，就是认得的单位。
    例如 `3个比特币` 的单位是「个比特币」，`0.5个比特币现金` 的单位是「个比特币现金」。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    "text",
    [
        # 末尾、开头或中间剩下了一个字。
        "3个比特",
        "3个比特币们",
        "3个比特币的",
        "3们个比特币",
        "3个的比特币",
        "5个比特币现",
        "3个以太坊币",
        "3个币",
        "3个比特币币",
        # 认得的词旁边，有一个会改变数的词。
        "5个聪",
        "5个毛",
        "3个打比特币",
        "3个比特币对",
        "3双比特币",
        "5个比特币手",
        # 用字母写的认得的词，不这样拼在一起。
        "5 BTCUSDT",
        "5 个btcusdt",
    ],
)
def test_run_of_chinese_characters_with_a_character_left_over_is_not_a_known_unit(
    text: str,
) -> None:
    """汉字串切完还剩一个字，单位不认得。
    例如 `3个比特币们`（末尾多一个字）、`3们个比特币`（开头多一个字）。
    还有 `5个聪`，和用字母写的 `5 BTCUSDT`。"""
    assert read_number(text) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    "text",
    [
        "3个亿",
        "3个万",
        "3个千比特币",
        "3个比特币万",
        "3个兆比特币",
        "3个比特币京",
        "3个萬比特币",
        "3个比特币两",
        "3个比特币仨",
        "0.5个二饼",
    ],
)
def test_run_of_chinese_characters_holding_a_number_character_is_never_cut(text: str) -> None:
    """汉字串里有表示数的字（亿、万、千、兆、京、萬、两、仨、二），不切开，整段不是数。
    例如 `3个亿`、`3个千比特币`、`0.5个二饼`。"""
    assert read_number(text) == NotANumber()


def test_word_the_caller_allows_counts_in_a_run_of_chinese_characters() -> None:
    """调用方许可的词，在汉字串里也算认得的块。
    没许可时 `500个邦克` 单位不认得。许可「邦克」后读准，单位「个邦克」，`500枚邦克比特币` 也一样。
    多了一个「们」，或只写了「邦」，仍然不认得。"""
    assert read_number("500个邦克") == Unsure(Doubt.UNKNOWN_UNIT)
    assert recognised_with("500个邦克", "邦克") == Recognised(Decimal("500"), "个邦克")
    assert recognised_with("500枚邦克比特币", "邦克").unit == "枚邦克比特币"
    assert read_number("500个邦克们", extra_units=["邦克"]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("500个邦", extra_units=["邦克"]) == Unsure(Doubt.UNKNOWN_UNIT)


def test_long_run_of_one_known_word_after_another_is_read_without_delay() -> None:
    """32 个「个」连着写，读准，单位是 32 个「个」。
    31 个「个」后面多一个「们」，即使许可了「个个」，单位也不认得。
    测试名要求不慢，但这条没有断言用时。"""
    assert recognised("5" + "个" * 32).unit == "个" * 32
    assert read_number("5" + "个" * 31 + "们", extra_units=["个个"]) == Unsure(Doubt.UNKNOWN_UNIT)


# --- 不是汉字的字母，不管长得像什么 ---

LETTERS_WRITTEN_TOGETHER_IN_A_FORM_OF_THEIR_OWN = [
    "5 " + in_bold("BTCUSDT"),
    "5 " + in_sans_serif("BTCETH"),
    "5 " + in_monospace("BTCUSDT"),
    "5 BTC" + USDT_IN_SUPERSCRIPT,
    "5 " + in_bold("UU"),
    "5 " + in_bold("TOKENU"),
    "5 OP\N{MODIFIER LETTER SMALL U}",
    "5coin" + in_bold("U"),
    "5 " + in_bold("BTC") + "USDT",
    "5 " + in_bold("u") + "u",
    "5 u" + in_bold("u"),
    "5 " + in_bold("BTC") + in_sans_serif("ETH"),
    "5 个" + in_bold("BTCUSDT"),
    "5 " + in_bold("Bitcoin") + "Cash",
    "5 BTC\N{FULLWIDTH LATIN CAPITAL LETTER U}",
    "5 u\N{LATIN SUBSCRIPT SMALL LETTER U}",
    "5 u\N{FEMININE ORDINAL INDICATOR}da",
]


@pytest.mark.parametrize("text", LETTERS_WRITTEN_TOGETHER_IN_A_FORM_OF_THEIR_OWN)
def test_known_words_run_together_are_no_unit_in_whatever_form_the_letters_are(text: str) -> None:
    """认得的词连着写，字母写成粗体、等宽、上标、全角或下标等，表里每一条都不认得。
    例如粗体的 `BTCUSDT`。换成普通字母的同一段话，也一样不认得。"""
    assert read_number(text) == Unsure(Doubt.UNKNOWN_UNIT)
    # 把字母换回普通写法，也因为同样的原因被拒。
    assert read_number(in_ordinary_characters(text)) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("5 " + in_bold("BTC"), "5"),
        ("5 " + in_sans_serif("usdt"), "5"),
        ("5 " + USDT_IN_SUPERSCRIPT, "5"),
        ("5 \N{MODIFIER LETTER SMALL U}", "5"),
        ("5 个" + in_bold("BTC"), "5"),
        ("5 " + in_bold("BTC") + "个", "5"),
        ("5 " + in_bold("BTC") + " " + in_monospace("usdt"), "5"),
        ("5 " + in_bold("Bitcoin Cash"), "5"),
        ("5k " + in_bold("u"), "5000"),
        ("3w刀" + in_bold("u"), "30000"),
    ],
)
def test_known_word_in_a_form_of_its_own_is_read_like_the_ordinary_word(
    text: str, value: str
) -> None:
    """认得的词写成粗体、无衬线、上标等别的字母形式，读法和普通写法一样。
    值相同，单位原样还回。例如 `5` 加粗体的 BTC 读出 5，`5k` 加粗体的 u 读出 5000。"""
    reading = recognised(text)
    ordinary = recognised(in_ordinary_characters(text))

    assert format(reading.value, "f") == value == format(ordinary.value, "f")
    assert reading.unit == text.split(None, 1)[1] if " " in text else True
    assert in_ordinary_characters(reading.unit or "") == ordinary.unit


@pytest.mark.parametrize(
    "text",
    [
        "5k" + in_bold("u"),
        "5K" + in_bold("usdt"),
        "5w" + in_bold("BTC"),
        "5k" + USDT_IN_SUPERSCRIPT,
        "5k\N{MODIFIER LETTER SMALL U}个",
        "5w\N{FULLWIDTH LATIN SMALL LETTER U}",
    ],
)
def test_multiplier_letter_with_a_known_word_right_behind_it_in_another_form_is_a_doubt(
    text: str,
) -> None:
    """`5k`、`5w` 后面紧跟写成粗体、上标或全角的认得的词（u、usdt、BTC），乘数不明确。
    换成普通字母的同一段话，也是乘数不明确。"""
    assert read_number(text) == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert read_number(in_ordinary_characters(text)) == Unsure(Doubt.UNCLEAR_MULTIPLIER)


@pytest.mark.parametrize(
    "text",
    [
        "5" + in_bold("k"),
        "5" + in_bold("w"),
        "5" + in_bold("K") + " USDT",
        "5\N{MODIFIER LETTER SMALL K}",
        "5\N{MODIFIER LETTER SMALL K}BTC",
        "5\N{KELVIN SIGN}",
        "5 " + in_bold("k"),
        "5 " + in_bold("k") + "BTC",
        "5 " + in_bold("BTC") + in_bold("k"),
        "5 " + in_bold("ks") + "BTC",
        "5 " + in_bold("m") + "BTC",
        "5 BTC\N{MODIFIER LETTER SMALL K}",
        "5 \N{CYRILLIC SMALL LETTER KA}BTC",
        "5 \N{GREEK SMALL LETTER KAPPA}BTC",
        "5\N{CYRILLIC SMALL LETTER KA}",
        "5k\N{CYRILLIC SMALL LETTER KA}",
        "5 个\N{CYRILLIC SMALL LETTER KA}",
    ],
)
def test_multiplier_letter_in_a_form_of_its_own_is_neither_applied_nor_a_unit(text: str) -> None:
    """k、w 写成粗体、上标、开尔文符号，或换成像 k 的西里尔、希腊字母，不当乘数，也不当单位。
    粗体的 m 也一样。结果是定不下。这条只断言定不下，不看是哪种原因。"""
    assert isinstance(read_number(text), Unsure)


RAISED_B_AND_T = "\N{MODIFIER LETTER CAPITAL B}\N{MODIFIER LETTER CAPITAL T}"


@pytest.mark.parametrize(
    "text",
    [
        f"5 u {RAISED_B_AND_T}C",
        f"5 {RAISED_B_AND_T}C u",
        f"5 个{RAISED_B_AND_T}C",
        f"5 {RAISED_B_AND_T}C个",
        "5 BT" + in_bold("C") + " u",
        "5 个" + in_bold("B") + "TC",
        "5 个" + in_bold("us") + "dt",
        "5 个\N{FEMININE ORDINAL INDICATOR}DA",
        "5 USDT \N{FEMININE ORDINAL INDICATOR}DA",
        # 整个单位就是这样的一块。
        f"5 {RAISED_B_AND_T}C",
        f"5{RAISED_B_AND_T}C",
        "5 \N{FEMININE ORDINAL INDICATOR}DA",
        "5 BT" + in_bold("C"),
        "5 \N{DOUBLE-STRUCK CAPITAL C}OIN",
        "5 Bitcoin " + in_bold("C") + "ash",
    ],
)
def test_block_that_mixes_letters_with_and_without_capitals_is_no_known_word(text: str) -> None:
    """一块字母里，有大小写的和没有大小写的（上标字母、数学体字母）混着写，不是认得的词。
    例如上标的 BT 加普通的 C，单位不认得。"""
    assert read_number(text) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    "text",
    [
        "5 u " + in_bold("BTC"),
        "5 个" + in_bold("BTC"),
        "5 个\N{FULLWIDTH LATIN CAPITAL LETTER B}TC",
        "5 u \N{FULLWIDTH LATIN CAPITAL LETTER B}tc",
        "5 个" + USDT_IN_SUPERSCRIPT,
    ],
)
def test_block_in_one_kind_of_letters_is_read_like_the_ordinary_word(text: str) -> None:
    """一块字母全是同一类（全是粗体、全是上标、全是全角）时，读法和普通写法一样。
    值是 5，单位换回普通字母后和普通写法的单位相同。"""
    reading = recognised(text)
    ordinary = recognised(in_ordinary_characters(text))

    assert reading.value == ordinary.value == 5
    assert in_ordinary_characters(reading.unit or "") == ordinary.unit


def test_only_chinese_characters_are_cut_into_known_words_not_other_writing_without_gaps() -> None:
    """只有汉字能在认得的词之间切开，片假名、韩文、西里尔字母连写时不切。
    许可片假名「ドル」后，`5個ドル` 读准，但连写两个（`ドルドル`）或接在 BTC 后不认得。
    许可汉字的「邦克」后，「邦克邦克」能切开，读准。"""
    doru = "\N{KATAKANA LETTER DO}\N{KATAKANA LETTER RU}"
    won = "\N{HANGUL SYLLABLE WEON}"
    ka = "\N{CYRILLIC SMALL LETTER KA}"

    # 调用方许可的词，挨着汉字时算一块……
    assert recognised_with(f"5個{doru}", doru) == Recognised(Decimal("5"), f"個{doru}")
    assert recognised_with(f"5 {won}个", won).unit == f"{won}个"
    # ……但连写的几个这样的词，不像汉字那样切开。
    assert read_number(f"5 {doru}{doru}", extra_units=[doru]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number(f"5 {won}{won}", extra_units=[won]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number(f"5 {ka}{ka}", extra_units=[ka]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number(f"5 BTC{doru}", extra_units=[doru]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("5 " + in_bold("uu"), extra_units=["u"]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert recognised_with("5 邦克邦克", "邦克").unit == "邦克邦克"


def test_letters_in_another_alphabet_after_a_multiplier_letter_carry_on_the_word() -> None:
    """`5köre` 里的 ö 不是普通英文字母，但它接着前面的 k 算进同一个词。
    只许可 `öre`，或 `öre` 和 `köre` 都许可时，`5köre` 是乘数不明确。
    只许可 `köre` 读成 5 个 köre。`5k öre` 中间有空格，读成 5000 个 öre。"""
    ore = "\N{LATIN SMALL LETTER O WITH DIAERESIS}re"

    assert read_number(f"5k{ore}", extra_units=[ore]) == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert read_number(f"5k{ore}", extra_units=[ore, f"k{ore}"]) == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert recognised_with(f"5k{ore}", f"k{ore}") == Recognised(Decimal("5"), f"k{ore}")
    assert recognised_with(f"5k {ore}", ore) == Recognised(Decimal("5000"), ore)


@pytest.mark.parametrize(
    "character",
    [
        # 下面四个依次是兩、零、陸、參的副本。
        "\N{CJK COMPATIBILITY IDEOGRAPH-F978}",
        "\N{CJK COMPATIBILITY IDEOGRAPH-F9B2}",
        "\N{CJK COMPATIBILITY IDEOGRAPH-F9D3}",
        "\N{CJK COMPATIBILITY IDEOGRAPH-F96B}",
    ],
)
def test_copy_of_a_number_character_is_a_number_character(character: str) -> None:
    """兼容区的汉字是兩、零、陸、參的副本，也算表示数的字。
    放在数后面的各处（紧贴、隔开、接在「个」或 BTC 后面），整段都不是数。
    调用方许可它也不行。"""
    assert in_ordinary_characters(character) != character
    for text in (f"5 {character}", f"5{character}", f"3个{character}", f"5 BTC{character}"):
        assert read_number(text) == NotANumber()
        assert read_number(text, extra_units=[character]) == NotANumber()


def every_character_that_is_not_ordinary(*, letters: bool) -> list[str]:
    """这个函数列出 ASCII 以外、Unicode 收了的字符。`letters` 为真只要字母，为假只要不是字母的。
    汉字、空白、没有自己意思的码位（私用区、残缺字符、没分配的）都不列。
    """
    return [
        character
        for character in map(chr, range(0x80, sys.maxunicode + 1))
        if character.isalpha() == letters
        and not character.isspace()
        and not is_an_ideograph(character)
        and unicodedata.category(character) not in {"Co", "Cs", "Cn"}
    ]


def is_read_like_the_same_text_in_ordinary_characters(text: str, reading: Reading) -> bool:
    """这个函数回答：`text` 是不是没读准，或者读得和换成普通字符的同一段话一样。
    读准了的单位，还必须全由认得的词组成，认不认得按这个文件自己的规矩判。
    """
    if not isinstance(reading, Recognised):
        return True
    ordinary = read_number(in_ordinary_characters(text))
    return (
        isinstance(ordinary, Recognised)
        and ordinary.value == reading.value
        and in_ordinary_characters(reading.unit or "") == (ordinary.unit or "")
        and (reading.unit is None or blocks_outside(reading.unit, frozenset()) == [])
    )


PLACES_FOR_A_LETTER_OF_ANY_WRITING = [
    "5 {}",
    "5{}",
    "5 BTC{}",
    "5 {}BTC",
    "5 个{}",
    "5 BTC {}",
    "5k{}",
    "5 {0}{0}",
]


def test_no_letter_of_any_writing_gets_a_unit_recognised_that_ordinary_letters_would_not() -> None:
    """把 ASCII 以外的每个字母（三万多个）放进几个位置（如 `5 {}`、`5 BTC{}`、`5k{}`）。
    没有一个能让程序读出单位，而换成普通字符后读不出同样的单位。
    粗体、上标、全角的写法读得准，这样读准的要超过 100 条。"""
    letters = every_character_that_is_not_ordinary(letters=True)
    wrong = []
    recognised_at_all = 0
    for letter in letters:
        # 本来就是普通写法的字母，只能拼出表里没有的词。
        # 它放三个位置就够了。
        is_a_form_of_another = in_ordinary_characters(letter) != letter
        places = (
            PLACES_FOR_A_LETTER_OF_ANY_WRITING
            if is_a_form_of_another
            else ["5 {}", "5 BTC{}", "5k{}"]
        )
        for place in places:
            text = place.format(letter)
            reading = read_number(text)
            recognised_at_all += isinstance(reading, Recognised)
            if not is_read_like_the_same_text_in_ordinary_characters(text, reading):
                wrong.append(text)

    assert wrong == []
    # u、U 这类字母的数学体、上标和全角写法，是读得准的。
    assert recognised_at_all > 100
    assert len(letters) > 30_000


def test_no_mark_sign_or_unseen_character_gets_a_unit_recognised() -> None:
    """把每个不是字母的字符（标点、符号、组合符、零宽空格等一万多个）放进六个位置。
    没有一个能让程序读出单位，而换成普通字符后读不出同样的单位。"""
    others = every_character_that_is_not_ordinary(letters=False)
    wrong = []
    for character in others:
        for place in ("5 BTC{}", "5 {}BTC", "5 个{}", "5 u {}", "5 B{}TC", "5k{}"):
            text = place.format(character)
            if not is_read_like_the_same_text_in_ordinary_characters(text, read_number(text)):
                wrong.append(text)

    assert wrong == []
    assert "\N{ZERO WIDTH SPACE}" in others
    assert "\N{COMBINING ACUTE ACCENT}" in others
    assert "\N{CIRCLED LATIN SMALL LETTER K}" in others
    assert "\N{SMALL ROMAN NUMERAL ONE THOUSAND}" in others
    assert len(others) > 10_000


def test_only_a_chinese_character_is_cut_from_its_neighbour_when_the_caller_allows_it() -> None:
    """调用方许可某个字符后，把它连写两遍（`5 xx`）。
    只有常用汉字块里的汉字会被切成两个词、读准。别的文字的字母（三万多个）连写两遍，单位仍不认得。
    汉字里没读准的，只能因为它表示数或让数含糊。汉字块中间的字只抽十六分之一来测。"""
    # 许可一个字符当词后，连写两遍只在写法能切开的地方是两个认得的词。
    # 那就是汉字。
    cut = []
    chinese_left_whole = []
    others_left_whole = 0
    for character in map(chr, range(0x80, sys.maxunicode + 1)):
        if not character.isalpha():
            continue
        # 汉字只测十六分之一，但常用汉字块边缘的每一个都测。
        if (
            is_an_ideograph(character)
            and ord(character) % 16
            and all(is_a_chinese_character(chr(ord(character) + step)) for step in (-1, 1))
        ):
            continue
        reading = read_number(f"5 {character}{character}", extra_units=[character])
        if isinstance(reading, Recognised):
            cut.append(character)
        elif is_a_chinese_character(character):
            chinese_left_whole.append((character, reading))
        else:
            others_left_whole += 1

    # 只有常用汉字块里的汉字会被切开。
    assert [character for character in cut if not is_a_chinese_character(character)] == []
    # 汉字都会被切开，除非它表示数，或让数量变得含糊。
    assert [
        character
        for character, reading in chinese_left_whole
        if reading == Unsure(Doubt.UNKNOWN_UNIT)
    ] == []
    assert len(cut) > 1_000
    assert others_left_whole > 30_000


RARE_AND_COMPATIBILITY_IDEOGRAPHS = [
    "\N{CJK UNIFIED IDEOGRAPH-3400}",
    "\N{CJK UNIFIED IDEOGRAPH-4DBF}",
    "\N{CJK UNIFIED IDEOGRAPH-20000}",
    "\N{CJK UNIFIED IDEOGRAPH-2A6DF}",
    "\N{CJK UNIFIED IDEOGRAPH-2B740}",
    "\N{CJK UNIFIED IDEOGRAPH-30000}",
    "\N{CJK UNIFIED IDEOGRAPH-323AF}",
    # 下一个是「金」的副本。
    "\N{CJK COMPATIBILITY IDEOGRAPH-F90A}",
    "\N{CJK COMPATIBILITY IDEOGRAPH-FA0E}",
    "\N{CJK COMPATIBILITY IDEOGRAPH-2F800}",
]


@pytest.mark.parametrize("character", RARE_AND_COMPATIBILITY_IDEOGRAPHS)
def test_rare_chinese_character_is_known_only_as_a_whole_unit(character: str) -> None:
    """调用方许可了一个生僻汉字（扩展区的字或兼容区的副本）后，单位整个就是它才读准。
    它和「个」、BTC 写在一起或连写两遍，仍不认得；把它加「个」整个许可，才读准。"""
    assert is_an_ideograph(character)
    assert not is_a_chinese_character(character)

    # 调用方许可它之后，整个单位就是它时，它算单位……
    assert recognised_with(f"5 {character}", character) == Recognised(Decimal("5"), character)
    assert recognised_with(f"5 {character}个", f"{character}个").unit == f"{character}个"
    # ……但它挨着别的块，或在一串汉字里当一个词时，不算。
    for text in (
        f"5 个{character}",
        f"5 {character}个",
        f"5 {character}{character}",
        f"5 {character} BTC",
        f"5 BTC {character}",
        f"5 BTC{character}",
        f"5 个{character}个",
    ):
        assert read_number(text, extra_units=[character]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number(f"5k{character}", extra_units=[character]) != Recognised(
        Decimal("5"), f"k{character}"
    )


# --- 调用方这一次许可的单位 ---


def test_coin_outside_the_table_is_read_only_when_the_caller_allows_its_name() -> None:
    """币表外的币，调用方不许可时，`500 BONK` 和 `5 kBONK` 的单位都不认得。
    许可「BONK」后 `500 BONK` 读准，`5 kBONK` 仍不认得。"""
    assert read_number("500 BONK") == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("5 kBONK") == Unsure(Doubt.UNKNOWN_UNIT)

    allowed = read_number("500 BONK", extra_units=("BONK",))

    assert allowed == Recognised(Decimal("500"), "BONK")
    assert read_number("5 kBONK", extra_units=("BONK",)) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    ("text", "extra"),
    [
        ("500 BONK", "bonk"),
        ("500 bonk", "BONK"),
        ("500 Bonk", " bonk "),
        ("500 ＢＯＮＫ", "BONK"),
        ("500 BONK", "ＢＯＮＫ"),
        ("500BONK", "BONK"),
        ("500 个 BONK", "BONK"),
        ("500个BONK", "BONK"),
        ("500 BONK USDT", "BONK"),
        ("三天", "天"),
    ],
)
def test_allowed_unit_is_matched_whatever_its_capitals_and_width(text: str, extra: str) -> None:
    """调用方许可的单位，不分大小写、全角半角，许可的名字两头有空格也行。
    例如许可 `bonk` 后，`500 BONK` 和 `500 ＢＯＮＫ` 都读准。许可「天」后，`三天` 读出 3。"""
    reading = read_number(text, extra_units=[extra])

    assert isinstance(reading, Recognised)
    assert reading.value in (500, 3)


@pytest.mark.parametrize(
    "text",
    ["500 BONKS", "500 BONKk", "500 xBONK", "500 BON", "500 BONK币", "5 kBONK", "5 BONKUSDT"],
)
def test_allowed_unit_must_match_a_block_exactly(text: str) -> None:
    """许可了 BONK 后，名字多一个字母（`BONKS`）、少一个字母（`BON`）都不认得。
    前后连着别的东西（`xBONK`、`BONK币`、`BONKUSDT`）也不认得，原因都是单位不认得。"""
    assert read_number(text, extra_units=("BONK",)) == Unsure(Doubt.UNKNOWN_UNIT)


def test_unit_allowed_for_one_call_is_not_remembered_for_the_next() -> None:
    """许可只管那一次读数。下一次不许可时，`500 BONK` 又是单位不认得。"""
    read_number("500 BONK", extra_units=("BONK",))

    assert read_number("500 BONK") == Unsure(Doubt.UNKNOWN_UNIT)


def test_allowed_name_of_several_words_is_a_unit_as_a_whole() -> None:
    """调用方许可 `Baby Doge` 这样几个词的名字后，整个名字算一个单位。
    不许可时单位不认得。许可后读准，大小写、词间空格照原样还回，`5k Baby Doge` 读出 5000。
    三个词的 `Book of Meme` 许可后也读准。"""
    assert read_number("500 Baby Doge") == Unsure(Doubt.UNKNOWN_UNIT)

    assert recognised_with("500 Baby Doge", "Baby Doge") == Recognised(Decimal("500"), "Baby Doge")
    assert recognised_with("500 baby  doge", "BABY DOGE").unit == "baby  doge"
    assert recognised_with("500Baby Doge", "Baby Doge").unit == "Baby Doge"
    assert recognised_with("5k Baby Doge", "Baby Doge").value == 5000
    assert recognised_with("500 Book of Meme", "Book of Meme").unit == "Book of Meme"
    assert recognised_with("500 BONK币", "BONK币").unit == "BONK币"


@pytest.mark.parametrize(
    "text",
    [
        "500 Baby",
        "500 Doge Baby",
        "500 Baby Doges",
        "500 kBaby Doge",
        "500 BabyDoge",
        "500 个Baby Doge",
        "500 Book of",
        "500 of Meme",
    ],
)
def test_part_of_an_allowed_name_of_several_words_is_not_a_unit(text: str) -> None:
    """许可了 `Baby Doge` 和 `Book of Meme` 后，名字只写一部分或多了、少了字，单位不认得。
    例如 `500 Baby`、`500 Doge Baby`（词序反了）。
    还有 `500 BabyDoge`（少一个空格）、`500 Baby Doges`、`500 个Baby Doge`。"""
    extra_units = ["Baby Doge", "Book of Meme"]

    assert read_number(text, extra_units=extra_units) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    "text",
    ["500 Baby Doge coins", "500 个 Baby Doge", "500 Book of Memes", "500 Book of Meme coin"],
)
def test_more_than_two_words_that_are_not_one_allowed_name_are_not_a_number(text: str) -> None:
    """许可了 `Baby Doge` 和 `Book of Meme` 后，单位超过两个词而合起来又不是许可的名字，整段不是数。
    例如 `500 Baby Doge coins`、`500 个 Baby Doge`。"""
    extra_units = ["Baby Doge", "Book of Meme"]

    assert read_number(text, extra_units=extra_units) == NotANumber()


def test_allowed_name_that_starts_like_a_multiplier_is_read_when_nothing_else_fits() -> None:
    """`5Wrapped Bitcoin` 不许可时，开头的 W 可能是乘数，说不清。
    许可 `Wrapped Bitcoin` 后读准，读出 5。再许可 `rapped Bitcoin`，W 又可能是乘数，又说不清。"""
    assert read_number("5Wrapped Bitcoin") == Unsure(Doubt.UNCLEAR_MULTIPLIER)

    allowed = recognised_with("5Wrapped Bitcoin", "Wrapped Bitcoin")

    assert allowed == Recognised(Decimal("5"), "Wrapped Bitcoin")
    # 要是连「rapped Bitcoin」也许可，w 就可能是乘数。
    assert read_number(
        "5Wrapped Bitcoin", extra_units=["Wrapped Bitcoin", "rapped Bitcoin"]
    ) == Unsure(Doubt.UNCLEAR_MULTIPLIER)


@pytest.mark.parametrize(
    ("text", "extra"),
    [
        ("3兆", "兆"),
        ("3 京", "京"),
        ("3萬", "萬"),
        ("3个亿", "个亿"),
        ("3个 亿", "亿"),
        ("5 仨", "仨"),
        ("5块五", "块五"),
        ("0.5个 二饼", "二饼"),
        ("5 Baby 兆", "Baby 兆"),
        ("5 two 萬 coins", "two 萬 coins"),
    ],
)
def test_word_holding_a_number_character_is_no_unit_even_when_the_caller_allows_it(
    text: str, extra: str
) -> None:
    """单位词里含表示数的字（兆、京、萬、亿、仨、五、二）时，调用方许可它也不行。
    整段不是数。例如许可「兆」后 `3兆` 仍不是数。"""
    assert read_number(text, extra_units=[extra]) == NotANumber()


MULTIPLIERS_OF_THIS_PROGRAM_AS_A_CALLER_MIGHT_PASS_THEM = [
    "k",
    "K",
    "w",
    "W",
    " k ",
    "\N{FULLWIDTH LATIN SMALL LETTER K}",
    "\N{KELVIN SIGN}",
    "\N{MODIFIER LETTER SMALL K}",
    in_bold("k"),
    in_bold("W"),
    "k BONK",
    "BONK k",
    "个k",
    "w个",
    "千",
    "万",
    "十万",
    "亿",
    "个亿",
    "兩",
    "\N{CJK COMPATIBILITY IDEOGRAPH-F978}",
]


@pytest.mark.parametrize("word", MULTIPLIERS_OF_THIS_PROGRAM_AS_A_CALLER_MIGHT_PASS_THEM)
def test_multiplier_of_this_program_is_not_taken_from_a_caller_as_a_unit(word: str) -> None:
    """调用方许可的词是 k、w、万、千这类乘数，或含乘数、含「兩」时，等于没传。
    列出的每一段话，许可前后读出的结果都一样，另外再许可 BONK 时也一样。"""
    plain = " ".join(in_ordinary_characters(word).split())
    texts = [
        f"5 {plain}",
        f"5{plain}",
        f"5 {word}",
        f"5 {plain} BTC",
        f"5 BTC {plain}",
        f"5 个{plain}",
        "5 k",
        "5 w",
        "5 K BTC",
        "5 BONK k",
        "5 k BONK",
        "5个万",
        "5 千",
        "5k",
        "3w",
        "500 BONK",
    ]

    for text in texts:
        assert read_number(text, extra_units=[word]) == read_number(text)
        assert read_number(text, extra_units=[word, "BONK"]) == read_number(
            text, extra_units=["BONK"]
        )


@pytest.mark.parametrize(
    "word",
    ["万", "千", "个亿", "ku万", "u万", "兩", "\N{CJK COMPATIBILITY IDEOGRAPH-F978}", "Baby 兆"],
)
def test_word_holding_a_number_character_is_as_good_as_not_passed(word: str) -> None:
    """含表示数的字的词（如万、千、个亿、兩、`Baby 兆`），被调用方许可进来，等于没传。
    每一段话，许可前后读出的结果都一样。"""
    texts = [f"5 {word}", f"5{word}", f"5 个{word}", "5ku万", "5ku", "5 万", "5个万", "5 Baby 兆"]

    for text in texts:
        assert read_number(text, extra_units=[word]) == read_number(text)


@pytest.mark.parametrize(
    "letter",
    [
        "\N{GREEK YPOGEGRAMMENI}",
        "\N{ARABIC FATHA ISOLATED FORM}",
        "\N{ARABIC LIGATURE SHADDA WITH DAMMATAN ISOLATED FORM}",
        "\N{ARABIC LIGATURE SALLALLAHOU ALAYHE WASALLAM}",
    ],
)
def test_letter_that_comes_apart_into_gaps_and_marks_is_no_unit_even_when_allowed(
    letter: str,
) -> None:
    """有些字母换成普通字符后，会拆成空隙加符号，或几个词。
    例如希腊字母的下标 iota 和阿拉伯文的一些字形。调用方许可它们也不行，单位不认得。"""
    # 换成普通字符后，它们各自变成一个空隙加一个符号，或变成几个词。
    assert letter.isalpha()
    assert not in_ordinary_characters(letter).isalpha()

    for text in (f"5 {letter}", f"5 {letter}{letter}", f"5 个{letter}", f"5 {letter} BTC"):
        assert read_number(text, extra_units=[letter]) == Unsure(Doubt.UNKNOWN_UNIT)


def test_letter_that_comes_apart_is_no_unit_though_its_mark_is_a_letter_the_caller_allows() -> None:
    """调用方许可了希腊小写字母 iota 后，`5 ι` 读准。
    但希腊的下标 iota（ͺ）拆开后是空隙加一个小符号，不算 iota，各处都是单位不认得。"""
    # 这个字符拆出来的符号，是写在字母下面的小 iota。
    # 写成大写时，它就是字母 iota 本身。
    iota = "\N{GREEK SMALL LETTER IOTA}"
    under = "\N{GREEK YPOGEGRAMMENI}"

    assert recognised_with(f"5 {iota}", iota) == Recognised(Decimal("5"), iota)
    for text in (f"5 {under}", f"5{under}", f"5 个{under}", f"5 {under} BTC", f"5 {under}{under}"):
        assert read_number(text, extra_units=[iota]) == Unsure(Doubt.UNKNOWN_UNIT)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "   ",
        "USD.e",
        "BTC-PERP",
        "1000SATS",
        "u2",
        "BONK!",
        "\N{GREEK YPOGEGRAMMENI}",
        "\N{ARABIC FATHA ISOLATED FORM}",
        "BTC \N{GREEK YPOGEGRAMMENI}",
        "\N{COMBINING GREEK YPOGEGRAMMENI}",
        "\N{ZERO WIDTH SPACE}",
        "u\N{ZERO WIDTH SPACE}",
        "\N{CIRCLED LATIN SMALL LETTER U}",
    ],
)
def test_name_that_is_not_made_of_words_of_letters_is_not_taken_from_a_caller(name: str) -> None:
    """调用方许可的名字不是由字母词组成时，等于没传。
    例如空的、`USD.e`、`BTC-PERP`、`1000SATS`、`u2`、`BONK!`、带零宽空格的。"""
    iota = "\N{GREEK SMALL LETTER IOTA}"
    texts = [
        f"5 {name}",
        f"5{name}",
        f"5 个{name}",
        f"5 {iota}",
        f"5 {iota.upper()}",
        f"5 个{iota}",
        "5 USD",
        "5 USD e",
        "5 USDe",
        "5 u",
        "5 SATS",
        "5 BONK",
        "5 e",
        "5 2",
    ]

    for text in texts:
        assert read_number(text, extra_units=[name]) == read_number(text)


def test_currency_sign_is_taken_from_a_caller() -> None:
    """货币符号可以由调用方许可。
    不许可时 `¥700` 单位不认得；许可 `¥` 后读出 700，单位 `¥`。全角的 `￥700` 也读出 700。
    许可时 `€` 两头带空格也行，`50 €` 的单位是 `€`。"""
    assert read_number("\N{YEN SIGN}700") == Unsure(Doubt.UNKNOWN_UNIT)
    assert recognised_with("\N{YEN SIGN}700", "\N{YEN SIGN}") == Recognised(
        Decimal("700"), "\N{YEN SIGN}"
    )
    assert recognised_with("\N{FULLWIDTH YEN SIGN}700", "\N{YEN SIGN}").value == 700
    assert recognised_with("50 \N{EURO SIGN}", " \N{EURO SIGN} ").unit == "\N{EURO SIGN}"


def test_multiplier_letter_is_applied_or_doubted_the_same_whatever_the_caller_allows() -> None:
    """许可 `k` 或 `w` 不改变乘数的读法。
    `5 k`、`5 kBTC` 仍是单位不认得，`5k` 仍是 5000，`3w` 仍是 30000。"""
    assert read_number("5 k", extra_units=["k"]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("5 k BTC", extra_units=["k"]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("5 w", extra_units=["W"]) == Unsure(Doubt.UNKNOWN_UNIT)
    assert recognised_with("5k", "k") == Recognised(Decimal("5000"))
    assert recognised_with("3w", "w") == Recognised(Decimal("30000"))
    assert recognised_with("5k BONK", "k", "BONK") == Recognised(Decimal("5000"), "BONK")
    assert read_number("5 kBTC", extra_units=["k"]) == Unsure(Doubt.UNKNOWN_UNIT)


def test_name_that_only_holds_a_multiplier_letter_is_still_taken_from_a_caller() -> None:
    """名字里只是含有乘数字母（`kBONK`、`wif`、`ks`、`kk`）时，调用方照样可以许可它。
    许可后 `5 kBONK` 等读出 5，单位就是那个名字。"""
    assert recognised_with("5 kBONK", "kBONK") == Recognised(Decimal("5"), "kBONK")
    assert recognised_with("5 wif", "wif") == Recognised(Decimal("5"), "wif")
    assert recognised_with("5 ks", "ks") == Recognised(Decimal("5"), "ks")
    assert recognised_with("5 kk", "kk") == Recognised(Decimal("5"), "kk")


def test_allowed_units_given_as_one_string_are_refused() -> None:
    """把许可的单位写成一整个字符串，而不是一组词，是调用方写错了，抛 `TypeError`。"""
    with pytest.raises(TypeError, match="collection"):
        read_number("500 BONK", extra_units="BONK")


def recognised_with(text: str, *extra_units: str) -> Recognised:
    """这个函数在许可 `extra_units` 这几个单位词的情况下读 `text`，要求读准，返回读出的结果。"""
    reading = read_number(text, extra_units=extra_units)
    assert isinstance(reading, Recognised), f"{text!r} was read as {reading!r}"
    return reading


# --- 紧跟在数字后面的字母：乘数、单位，或说不清 ---


def test_multiplier_letter_alone_is_applied_and_known_units_may_follow() -> None:
    """单独的乘数字母 k 乘进数里，后面还可以跟认得的单位。
    例如 `5k` 读出 5000，`5k刀` 读出 5000、单位「刀」，许可 BONK 后 `5k BONK` 读出 5000。"""
    assert recognised("5k").value == 5000
    assert recognised("5k刀") == Recognised(Decimal("5000"), "刀")
    assert recognised("5k USDT") == Recognised(Decimal("5000"), "USDT")
    assert recognised_with("5k BONK", "BONK") == Recognised(Decimal("5000"), "BONK")


@pytest.mark.parametrize("text", ["5ku", "5wu", "5kusdt", "5wBTC", "5kU", "3w刀刀k"])
def test_multiplier_letter_glued_to_a_known_word_is_not_applied(text: str) -> None:
    """乘数字母 k 或 w 紧贴认得的词（`5ku`、`5wBTC`、`5kU`）时，不读成读准的数。
    `3w刀刀k` 末尾多了一个 k，也不读准。"""
    assert not isinstance(read_number(text), Recognised)


def test_letters_that_read_both_as_multiplier_and_word_and_as_one_word_are_a_doubt() -> None:
    """字母既能读成「乘数加词」，又能读成一个许可的词时，乘数不明确。
    例如许可 `wu` 后 `5wu`，许可 BONK 后 `5kBONK`，同时许可 `kBONK` 也一样。"""
    assert read_number("5wu", extra_units=("wu",)) == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert read_number("5kBONK", extra_units=("BONK",)) == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert read_number("5kBONK", extra_units=("BONK", "kBONK")) == Unsure(Doubt.UNCLEAR_MULTIPLIER)


def test_letters_that_only_read_as_one_allowed_word_are_a_unit() -> None:
    """`5kas` 不许可时乘数不明确。
    许可 `kas` 后，它只能读成 5 个 kas，读出 5，单位 `kas`。`5 kas` 许可 `KAS` 也一样。"""
    assert read_number("5kas") == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert recognised_with("5kas", "kas") == Recognised(Decimal("5"), "kas")
    assert recognised_with("5 kas", "KAS") == Recognised(Decimal("5"), "kas")


# --- 读准了的数只带认得的单位：随机拼的话 ---

# 认得的单位词在这里又独立列了一遍，来自它的两张表和上面的量词。
# 单位按这个文件自己的规矩切成块：在空隙处切，也在汉字和别的字符交界处切。
EVERY_UNIT_WORD_THIS_PROGRAM_KNOWS = frozenset(
    unicodedata.normalize("NFKC", word).upper()
    for word in (
        *USDT_WORDS,
        *COUNTERS,
        *(form for coin in BUILT_IN_COINS for form in (coin.symbol, coin.name, *coin.aliases)),
    )
)


def is_a_chinese_character(character: str) -> bool:
    """这个函数回答：`character` 是不是在常用汉字的那一块里。"""
    return "\N{CJK UNIFIED IDEOGRAPH-4E00}" <= character <= "\N{CJK UNIFIED IDEOGRAPH-9FFF}"


def is_an_ideograph(character: str) -> bool:
    """这个函数回答：Unicode 是不是把 `character` 叫作汉字，生僻字和兼容区的副本也算。"""
    name = unicodedata.name(character, "")
    return name.startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))


def in_ordinary_characters(text: str) -> str:
    """这个函数把 `text` 换成 Unicode 比较时用的普通写法。
    粗体 B 变 B，全角 ｕ 变 u，上标 ᵘ 变 u。"""
    return unicodedata.normalize("NFKC", text)


def blocks_of(unit: str) -> list[tuple[bool, str]]:
    """这个函数把单位 `unit` 切成块，每块换成普通字符，并标出它是不是汉字。
    在空隙处切，也在汉字和别的字符交界处切。
    「什么字算汉字」可以划窄也可以划宽，所以两种划法各切一遍，两边的块都给出来。
    先是只有常用汉字算汉字的切法，再是换成普通字符后每个汉字都算的切法。
    """
    narrowly = [
        (is_chinese, in_ordinary_characters("".join(run)))
        for word in unit.split()
        for is_chinese, run in itertools.groupby(word, key=is_a_chinese_character)
    ]
    widely = [
        (is_chinese, "".join(run))
        for word in in_ordinary_characters(unit).split()
        for is_chinese, run in itertools.groupby(word, key=is_an_ideograph)
    ]
    return narrowly + widely


NUMBERS_FOR_RANDOM_TEXTS = [
    "5",
    "0.5",
    "94,900",
    "1.2k",
    "3w",
    "8万",
    "两万三",
    "9万4",
    "三千",
    "$5",
    "５",
    "5K",
    "12.5W",
]
KNOWN_WORDS_FOR_RANDOM_TEXTS = [
    "USDT",
    "usdt",
    "u",
    "U",
    "ｕ",
    "刀",
    "美金",
    "美元",
    "dollars",
    "Tether",
    "BTC",
    "btc",
    "Eth",
    "sol",
    "DOGE",
    "ＢＴＣ",
    "比特币",
    "以太坊",
    "个",
    "個",
    "枚",
    "颗",
    "coins",
    "Token",
    "Bitcoin Cash",
    "shiba inu",
    in_bold("BTC"),
    in_bold("U"),
    in_bold("usdt"),
    USDT_IN_SUPERSCRIPT,
    "\N{MODIFIER LETTER SMALL U}",
]
UNKNOWN_WORDS_FOR_RANDOM_TEXTS = [
    "k",
    "K",
    "w",
    "W",
    "m",
    "b",
    "t",
    "g",
    "s",
    "x",
    "ks",
    "ws",
    "ms",
    "mm",
    "us",
    "千",
    "万",
    "亿",
    "兆",
    "萬",
    "million",
    "millions",
    "thousand",
    "mln",
    "wan",
    "kilo",
    "milli",
    "half",
    "sat",
    "sats",
    "wei",
    "gwei",
    "cents",
    "毛",
    "分",
    "聪",
    "成",
    "倍",
    "打",
    "块",
    "元",
    "币",
    "天",
    "тыс",
    "к",
    "μ",
    "BONK",
    "bonk",
    "WIF",
    "kas",
    "手",
    "张",
    "Cash",
    "Inu",
    "Baby",
    "们",
    in_bold("k"),
    in_bold("W"),
    in_bold("s"),
    "\N{MODIFIER LETTER SMALL K}",
    "\N{CYRILLIC SMALL LETTER KA}",
    "\N{GREEK SMALL LETTER KAPPA}",
    "\N{KATAKANA LETTER DO}\N{KATAKANA LETTER RU}",
    "\N{CJK COMPATIBILITY IDEOGRAPH-F978}",
]
WORDS_A_CALLER_MAY_ALLOW = ["BONK", "wif", "KAS", "手", "张", "Baby Doge"]
# 程序自己当成数的一部分来读的词，所以不从调用方那里收。
WORDS_NOT_TAKEN_FROM_A_CALLER = ["k", "W", "万"]
GAPS_FOR_RANDOM_TEXTS = ["", "", " ", "\N{IDEOGRAPHIC SPACE}"]


def blocks_outside(unit: str, allowed: frozenset[str]) -> list[str]:
    """这个函数列出单位 `unit` 里，既不是程序认得的、也不在 `allowed` 里的块。
    整个单位是一个认得或许可的名字时，一块也没有。
    汉字块是认得的词一个接一个时，也算在里面。
    这一点用这些词拼成的模式来问，不用被测程序自己的切法。
    """
    known = EVERY_UNIT_WORD_THIS_PROGRAM_KNOWS | allowed
    if " ".join(in_ordinary_characters(unit).upper().split()) in known:
        return []
    chinese_words = sorted(word for word in known if all(map(is_an_ideograph, word)))
    row_of_known_words = "(?:" + "|".join(map(re.escape, chinese_words)) + ")+"
    outside = [
        block
        for is_chinese, block in blocks_of(unit)
        if block.upper() not in known
        and not (is_chinese and re.fullmatch(row_of_known_words, block))
    ]
    return list(dict.fromkeys(outside))


def test_the_rule_used_to_judge_units_cuts_them_at_gaps_and_between_scripts() -> None:
    """这条测本文件自己的判单位规矩，不是被测程序。规矩在空隙处和汉字与别的字符交界处切单位。
    例如 `个 BTC` 一块也不剩，`个比特币们` 剩下一块，`Bitcoin Cashs` 剩 `Cashs`。
    粗体的 BTC 按普通字母判。"""
    nothing = frozenset[str]()

    assert blocks_outside("个 BTC", nothing) == []
    assert blocks_outside("个BTC刀", nothing) == []
    assert blocks_outside("＄", nothing) == []
    assert blocks_outside("个w刀", nothing) == ["w"]
    assert blocks_outside("BTCks", nothing) == ["BTCks"]
    assert blocks_outside("个比特币", nothing) == []
    assert blocks_outside("个比特币现金", nothing) == []
    assert blocks_outside("个比特", nothing) == ["个比特"]
    assert blocks_outside("个比特币们", nothing) == ["个比特币们"]
    assert blocks_outside("个币 BTC", nothing) == ["个币"]
    assert blocks_outside("个邦克", frozenset({"邦克"})) == []
    assert blocks_outside("BTCUSDT", nothing) == ["BTCUSDT"]
    assert blocks_outside("Bitcoin Cash", nothing) == []
    assert blocks_outside("bitcoin  cash", nothing) == []
    assert blocks_outside("Bitcoin Cashs", nothing) == ["Cashs"]
    assert blocks_outside("Cash", nothing) == ["Cash"]
    assert blocks_outside("Baby Doge", nothing) == ["Baby"]
    assert blocks_outside("Baby Doge", frozenset({"BABY DOGE"})) == []
    assert blocks_outside("Baby", frozenset({"BABY DOGE"})) == ["Baby"]
    # 别的写法的字母，按它们代表的普通字母来判。
    assert blocks_outside(in_bold("BTC"), nothing) == []
    assert blocks_outside("个" + in_bold("BTC"), nothing) == []
    assert blocks_outside(in_bold("BTCUSDT"), nothing) == ["BTCUSDT"]
    assert blocks_outside("BTC" + in_bold("U"), nothing) == ["BTCU"]
    assert blocks_outside(in_bold("UU"), nothing) == ["UU"]
    assert blocks_outside("kBONK 个", frozenset({"BONK"})) == ["kBONK"]
    assert blocks_outside("BONK 个", frozenset({"BONK"})) == []


def test_the_rule_used_to_judge_units_holds_however_rare_characters_are_counted() -> None:
    """同一条规矩，不管生僻汉字算汉字还是算字母，都两种切法各切一遍。
    两边的每一块都必须认得。例如把生僻字许可进来后，`个` 加生僻字没有剩下的块。"""
    nothing = frozenset[str]()
    doru = "\N{KATAKANA LETTER DO}\N{KATAKANA LETTER RU}"
    rare = "\N{CJK UNIFIED IDEOGRAPH-3400}"

    assert set(blocks_outside(f"{doru}个", nothing)) == {doru}
    # 一个生僻汉字，有人算汉字，有人算字母。
    # 单位两种切法都切，两边的每一块都必须认得。
    assert blocks_outside(f"个{rare}", frozenset({rare})) == []
    assert set(blocks_outside(f"{rare}{rare}", frozenset({rare}))) == {f"{rare}{rare}"}
    # 算字母时，生僻字和 x 合成一个认得的词。
    # 算汉字时，它和 x 被切开，两半都不认得。
    assert set(blocks_outside(f"个{rare}x", frozenset({f"{rare}X"}))) == {f"个{rare}", "x"}


def test_every_unit_handed_back_for_a_random_text_is_made_of_known_or_allowed_words() -> None:
    """随机拼 4 万段「数加一到三个词」的话（词有认得的、许可的、不认得的，随机种子 63）。
    每段读准后还回的单位，都必须全由认得或许可的词组成。
    读准带单位的要超过 5000 段，用到许可词的超过 500 段，被拒的超过 5000 段。"""
    dice = random.Random(63)
    # 认得的词出现得最多，不然几乎读不出单位。
    kinds_of_words = [
        KNOWN_WORDS_FOR_RANDOM_TEXTS,
        KNOWN_WORDS_FOR_RANDOM_TEXTS,
        KNOWN_WORDS_FOR_RANDOM_TEXTS,
        WORDS_A_CALLER_MAY_ALLOW,
        UNKNOWN_WORDS_FOR_RANDOM_TEXTS,
    ]
    with_a_unit = 0
    with_an_allowed_word = 0
    turned_away = 0
    offending = []
    for _ in range(40_000):
        words = [dice.choice(dice.choice(kinds_of_words)) for _ in range(dice.randint(1, 3))]
        text = dice.choice(NUMBERS_FOR_RANDOM_TEXTS) + "".join(
            dice.choice(GAPS_FOR_RANDOM_TEXTS) + word for word in words
        )
        extra_units = dice.sample(WORDS_A_CALLER_MAY_ALLOW, dice.randint(0, 2))
        allowed = frozenset(word.upper() for word in extra_units)
        # 一起传进去，但预期它们没有任何影响。
        extra_units += dice.sample(WORDS_NOT_TAKEN_FROM_A_CALLER, dice.randint(0, 1))

        reading = read_number(text, extra_units=extra_units)

        if not isinstance(reading, Recognised):
            turned_away += 1
        elif reading.unit is not None:
            with_a_unit += 1
            with_an_allowed_word += any(
                block.upper() in allowed for _, block in blocks_of(reading.unit)
            )
            if blocks_outside(reading.unit, allowed):
                offending.append((text, extra_units, reading.unit))

    assert offending == []
    # 三种话都要有，不然上面的检查什么也没说明。
    assert with_a_unit > 5_000
    assert with_an_allowed_word > 500
    assert turned_away > 5_000


def test_every_unit_handed_back_for_random_characters_is_made_of_known_words() -> None:
    """随机拼 6 万段「一个数字加一到六个字符」的话（随机种子 64）。
    字符有数字、字母、汉字和符号。读准后还回的单位都必须全由认得的词组成。
    读准带单位的要超过 1000 段。"""
    dice = random.Random(64)
    alphabet = (
        "0123456789.,kKwWmusdtUSDTbcBCeh个枚刀美金元币万千亿兆聪毛块 $¥\N{IDEOGRAPHIC SPACE}ｕｋ５"
    )
    with_a_unit = 0
    offending = []
    for _ in range(60_000):
        text = dice.choice("123456789") + "".join(
            dice.choice(alphabet) for _ in range(dice.randint(1, 6))
        )

        reading = read_number(text)

        if isinstance(reading, Recognised) and reading.unit is not None:
            with_a_unit += 1
            if blocks_outside(reading.unit, frozenset()):
                offending.append((text, reading.unit))

    assert offending == []
    assert with_a_unit > 1_000


# --- 阿拉伯数字后面的乘数 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1.2k", "1200"),
        ("3w", "30000"),
        ("8万", "80000"),
        ("8.5万", "85000"),
        ("2亿", "200000000"),
        ("1.2K", "1200"),
        ("3W", "30000"),
        ("5k", "5000"),
        ("0.5k", "500"),
        ("1.25w", "12500"),
        ("3千", "3000"),
        ("3千万", "30000000"),
        ("1.5亿", "150000000"),
        ("2.5百万", "2500000"),
        ("5十万", "500000"),
        ("1.2万亿", "1200000000000"),
        ("12000万", "120000000"),
        ("1,200万", "12000000"),
        ("8 万", "80000"),
        ("８．５万", "85000"),
        ("３ｗ", "30000"),
    ],
)
def test_multiplier_after_written_digits_is_applied(text: str, value: str) -> None:
    """阿拉伯数字后面的乘数乘进数里，没有单位。k、w 写成大写（`1.2K`）、全角（`３ｗ`）也行。
    例如 `1.2k` 读出 1200，`8.5万` 读出 85000，`1,200万` 读出 12000000。
    「万」和数字隔开的 `8 万` 也读出 80000；k、w 隔开不行（见下面 `5 k` 那组）。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit is None


@pytest.mark.parametrize(
    ("text", "value"),
    [("1.50万", "15000"), ("0.00015万", "1.5"), ("1.2345678k", "1234.5678"), ("0.0010k", "1")],
)
def test_multiplying_leaves_no_zeros_behind_after_the_point(text: str, value: str) -> None:
    """乘完以后，小数点后多余的 0 不留。
    例如 `1.50万` 读出 15000，`0.00015万` 读出 1.5，`0.0010k` 读出 1。"""
    assert written(text) == value


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("8万刀", "80000", "刀"),
        ("8 万刀", "80000", "刀"),
        ("3w刀", "30000", "刀"),
        ("3w usdt", "30000", "usdt"),
        ("1.2k美金", "1200", "美金"),
        ("1.2k u", "1200", "u"),
        ("$1.2k", "1200", "$"),
        ("2亿个", "200000000", "个"),
        ("5千 USDT", "5000", "USDT"),
    ],
)
def test_multiplier_and_unit_can_both_follow_the_digits(text: str, value: str, unit: str) -> None:
    """乘数和单位可以一起跟在数字后面。
    例如 `8万刀` 读出 80000、单位「刀」，`3w usdt` 读出 30000、单位 `usdt`。
    `$1.2k` 读出 1200、单位 `$`。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


def test_caution_and_doubt_about_the_digits_survive_a_multiplier() -> None:
    """数字本身的提醒和疑问，乘上乘数后还在。
    `1.234k` 读出 1234，带千分位的提醒。`1,5k` 和 `1,5万` 定不下，分隔符有歧义。"""
    cautious = recognised("1.234k")

    assert format(cautious.value, "f") == "1234"
    assert cautious.cautions == (Caution.POINT_MAY_BE_THOUSANDS_SEPARATOR,)
    assert read_number("1,5k") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)
    assert read_number("1,5万") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        # 有人说 m 是百万，有人说它是千分之一（像 mBTC 那样）。
        ("5m", Doubt.UNKNOWN_UNIT),
        ("5M", Doubt.UNKNOWN_UNIT),
        ("2b", Doubt.UNKNOWN_UNIT),
        ("2B", Doubt.UNKNOWN_UNIT),
        ("3t", Doubt.UNKNOWN_UNIT),
        ("2bn", Doubt.UNKNOWN_UNIT),
        ("5kk", Doubt.UNCLEAR_MULTIPLIER),
        ("1kw", Doubt.UNCLEAR_MULTIPLIER),
        ("1ku", Doubt.UNCLEAR_MULTIPLIER),
        ("1wu", Doubt.UNCLEAR_MULTIPLIER),
        ("5kas", Doubt.UNCLEAR_MULTIPLIER),
        ("3wif", Doubt.UNCLEAR_MULTIPLIER),
        ("5 k", Doubt.UNKNOWN_UNIT),
        ("5 w", Doubt.UNKNOWN_UNIT),
        ("5 m", Doubt.UNKNOWN_UNIT),
        ("5 million", Doubt.UNKNOWN_UNIT),
        ("5million", Doubt.UNKNOWN_UNIT),
        ("2 thousand", Doubt.UNKNOWN_UNIT),
        ("2thousand", Doubt.UNKNOWN_UNIT),
        ("3 billion", Doubt.UNKNOWN_UNIT),
        ("1 mil", Doubt.UNKNOWN_UNIT),
        ("3 hundred", Doubt.UNKNOWN_UNIT),
        ("5 dozen", Doubt.UNKNOWN_UNIT),
        ("5 million dollars", Doubt.UNKNOWN_UNIT),
        ("2 k usdt", Doubt.UNKNOWN_UNIT),
        ("3 usdt k", Doubt.UNKNOWN_UNIT),
        ("8万k", Doubt.UNCLEAR_MULTIPLIER),
        ("8万 w", Doubt.UNKNOWN_UNIT),
    ],
)
def test_letters_that_may_or_may_not_multiply_are_not_guessed(text: str, reason: Doubt) -> None:
    """可能是乘数也可能是单位的字母，不替用户挑，原因分两种。
    k、w 紧贴数字或「万」又读不干净的（`5kk`、`1ku`、`3wif`、`8万k`），是乘数不明确。
    别的字母或词，紧贴（`5m`、`2bn`、`5million`）或隔开（`5 k`）都只是单位不认得。"""
    # 只有紧贴的 k、w 可能是乘数，原因叫乘数不明确。
    # m、b、t、million 这些，和隔开的 k、w，只是程序不认得的单位。
    assert read_number(text) == Unsure(reason)


def test_magnitude_word_among_more_words_than_a_unit_has_is_not_a_number() -> None:
    """`5 million dollars in cash`（数后面的词比单位能有的还多）整段不是数。"""
    assert read_number("5 million dollars in cash") == NotANumber()


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("0.5btc", "0.5", "btc"),
        ("2ton", "2", "ton"),
        ("3trx", "3", "trx"),
        ("5bnb", "5", "bnb"),
    ],
)
def test_unit_that_does_not_read_as_a_multiplier_stays_a_unit(
    text: str, value: str, unit: str
) -> None:
    """字母不是乘数、而是认得的币名时，就是单位，原样还回。
    `0.5btc`、`2ton`、`3trx`、`5bnb` 的值都不乘，单位是币名。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize("text", ["3k万", "3kw刀", "1k5", "3w5", "k", "w", "万", "$k"])
def test_multiplier_out_of_place_never_yields_a_number(text: str) -> None:
    """乘数放错了位置（`3k万`、`1k5`、`3w5`），或只有乘数没有数（`k`、`万`、`$k`），不读成读准的数。"""
    assert not isinstance(read_number(text), Recognised)


# --- 用汉字说的数 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("九万四千九", "94900"),
        ("两万三", "23000"),
        ("三千五", "3500"),
        ("一百二", "120"),
        ("两千零五", "2005"),
        ("十二", "12"),
        ("五千", "5000"),
        ("零", "0"),
        ("一", "1"),
        ("两", "2"),
        ("九", "9"),
        ("十", "10"),
        ("十一", "11"),
        ("一十二", "12"),
        ("二十", "20"),
        ("二十三", "23"),
        ("九十九", "99"),
        ("一百", "100"),
        ("二百", "200"),
        ("两百", "200"),
        ("一百零五", "105"),
        ("一百一十", "110"),
        ("一百二十三", "123"),
        ("三百零五", "305"),
        ("三百五十", "350"),
        ("一千", "1000"),
        ("一千零一十", "1010"),
        ("一千零五十", "1050"),
        ("两千零五十", "2050"),
        ("两千两百", "2200"),
        ("九千九百九十九", "9999"),
        ("一万", "10000"),
        ("一万零五", "10005"),
        ("一万零五百", "10500"),
        ("一万五千", "15000"),
        ("九万四千九百", "94900"),
        ("十万", "100000"),
        ("十二万三千", "123000"),
        ("二十万", "200000"),
        ("一百万", "1000000"),
        ("一百万五千", "1005000"),
        ("一百万零五千", "1005000"),
        ("一百零五万", "1050000"),
        ("一百二十万", "1200000"),
        ("两千万", "20000000"),
        ("三千五百万", "35000000"),
        ("一亿", "100000000"),
        ("一亿五千万", "150000000"),
        ("一亿零五千", "100005000"),
        ("十亿", "1000000000"),
        ("一万亿", "1000000000000"),
        ("一万二千亿", "1200000000000"),
        ("两 万 三", "23000"),
    ],
)
def test_number_said_in_chinese_number_words_is_read(text: str, value: str) -> None:
    """用汉字说的数，读成对应的值，没有单位，没有提醒。
    例如 `九万四千九` 读出 94900，`两千零五` 读出 2005，`一亿零五千` 读出 100005000。
    字间有空格的 `两 万 三` 也读出 23000。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit is None
    assert reading.cautions == ()


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("三百五", "350"),
        ("一百一", "110"),
        ("一千一", "1100"),
        ("两千五", "2500"),
        ("一万五", "15000"),
        ("三万五千二", "35200"),
        ("十万五", "105000"),
        ("二十万五", "205000"),
        ("一百二十万五", "1205000"),
        ("十亿五", "1050000000"),
        ("十二万三", "123000"),
        ("三十五万六", "356000"),
        ("一亿五", "150000000"),
    ],
)
def test_last_digit_without_a_unit_takes_the_unit_just_below_the_one_before_it(
    text: str, value: str
) -> None:
    """口语里最后一个数字不带位时，借前一个位的下一位。
    例如 `三百五` 是 350，`两千五` 是 2500，`一百二十万五` 是 1205000。"""
    assert written(text) == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("零点五", "0.5"),
        ("零点零五", "0.05"),
        ("三点一四", "3.14"),
        ("两点五", "2.5"),
        ("十二点五", "12.5"),
        ("一百二十点五", "120.5"),
        ("零点五零", "0.50"),
        ("一点五亿", "150000000"),
        ("二点五千万", "25000000"),
        ("一点二五万", "12500"),
    ],
)
def test_number_said_with_a_decimal_point_is_read(text: str, value: str) -> None:
    """汉字说的带「点」的小数，读成对应的值。
    例如 `零点五` 是 0.5，`三点一四` 是 3.14，`零点五零` 是 0.50，`一点五亿` 是 150000000。"""
    assert written(text) == value


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("五千个", "5000", "个"),
        ("两万三刀", "23000", "刀"),
        ("一百美金", "100", "美金"),
        ("十个", "10", "个"),
        ("两个", "2", "个"),
        ("零点五个", "0.5", "个"),
        ("九万四千九 USDT", "94900", "USDT"),
        ("两万三u", "23000", "u"),
    ],
)
def test_number_said_in_chinese_number_words_may_carry_a_unit(
    text: str, value: str, unit: str
) -> None:
    """汉字说的数后面可以跟单位。
    例如 `五千个` 读出 5000、单位「个」，`两万三刀` 读出 23000、单位「刀」。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    "text",
    [
        # 两个数字挨着（「两三千」），或数字一个一个念出来。
        "两三千",
        "一二三",
        "七八",
        # 「两」只放在百、千、万、亿前面，或单独说。别处它可能是重量单位。
        "三两",
        "十两",
        "两十",
        "三万两",
        # 跳过了一位又没说「零」，这个数字可能属于任何一位。
        "一千五十",
        "两万三百",
        "一亿五千",
        # 没有跳位却说了「零」，或「零」后面什么也没有。
        "三千零五百",
        "二十零五",
        "二十零",
        "零五",
        "两千零零五",
        # 数的中间出现了借位的短写结尾。
        "三千五万",
        # 百万、千万后面的最后一个数字，可能数千，也可能数它们下面的那一位。
        "一百万五",
        "三千万五",
        "两千五百万三",
        "一百亿五",
        # 位没有数可数，或位的顺序不对。
        "万",
        "千",
        "百万",
        "千万",
        "万一",
        "一百十二",
        "三百五千",
        "一万二万",
        "一亿二亿",
        "一万万",
        "一亿亿",
        "万三",
        "万五千",
        "亿五",
        "亿三千万",
        # 点的一边什么也没有，或带着位：钟点就是这样说的。
        "点五",
        "五点",
        "九点四十",
        "零点",
        "一点两",
        # 点前面出现借位的短写结尾。
        "两万三点五",
        "一百二点五",
        # 小数后面不这样用短的乘数。
        "一点五百",
        "一点五十",
    ],
)
def test_number_words_without_a_single_reading_are_not_guessed(text: str) -> None:
    """汉字说的数凑不成唯一读法时，不替用户挑，一律说不清。
    例如 `两三千`（两个数字挨着）、`一千五十`（跳了位没说零）。
    还有 `一百万五`（可能是五千，也可能是五十万）、没有数可数的 `万`、像钟点的 `九点四十`。"""
    assert read_number(text) == Unsure(Doubt.UNCLEAR_WORDING)


def test_letter_multiplier_after_number_words_is_not_guessed() -> None:
    """汉字说的数后面再接字母乘数（`五千k`、`两w`），乘数不明确。"""
    assert read_number("五千k") == Unsure(Doubt.UNCLEAR_MULTIPLIER)
    assert read_number("两w") == Unsure(Doubt.UNCLEAR_MULTIPLIER)


# --- 阿拉伯数字和汉字数混着写 ---


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("9万4", "94000"),
        ("2万3", "23000"),
        ("一点二万", "12000"),
        ("9万4千", "94000"),
        ("9万4千9", "94900"),
        ("9万4千9百", "94900"),
        ("3千5", "3500"),
        ("3千5百", "3500"),
        ("5百", "500"),
        ("1百2", "120"),
        ("2千零5", "2005"),
        ("2万零5", "20005"),
        ("12万3", "123000"),
        ("12万3千", "123000"),
        ("50万3千", "503000"),
        ("120万3", "1203000"),
        ("120万零5百", "1200500"),
        ("9万4900", "94900"),
        ("9万4000", "94000"),
        ("1亿5千万", "150000000"),
        ("1亿5000万", "150000000"),
        ("9万四", "94000"),
        ("两万3", "23000"),
        ("9 万 4", "94000"),
        ("8 万 5", "85000"),
        ("12千", "12000"),
        ("９万４", "94000"),
    ],
)
def test_digits_mixed_with_chinese_number_words_are_read(text: str, value: str) -> None:
    """阿拉伯数字和汉字数混着写的数，读成对应的值。
    例如 `9万4` 是 94000，`9万4千9` 是 94900，`9万4900` 是 94900，`1亿5千万` 是 150000000。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit is None


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [("9万4刀", "94000", "刀"), ("2万3 USDT", "23000", "USDT"), ("$9万4", "94000", "$")],
)
def test_mixed_number_may_carry_a_unit(text: str, value: str, unit: str) -> None:
    """混着写的数后面可以跟单位。例如 `9万4刀` 读出 94000、单位「刀」，`$9万4` 的单位是 `$`。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


@pytest.mark.parametrize(
    "text",
    [
        # 9万49 是九万零四十九，还是九万四千九百？
        "9万49",
        "9万490",
        "9万40",
        "9万05",
        "9万0400",
        "2万05",
        "1亿500万",
        "1亿5千",
        "1亿5000",
        "100万3",
        "3千万5",
        # 小单位前面有好几个数字。
        "50百",
        "12百5",
        "3千500",
        # 带小数或逗号分组的数，后面不能再接更多的位。
        "8.5万3",
        "1,200万5",
        "9万4.5",
        # 点两边的数字是钟点的写法。
        "3点5",
        "0点5",
        "1点2万",
        "9点40",
        # 同一个位说了两次，或小数后面接「百」。
        "4万4万",
        "1.5百",
    ],
)
def test_mixed_wording_without_a_single_reading_is_not_guessed(text: str) -> None:
    """混着写的数有不止一种读法时，说不清。
    例如 `9万49`（九万零四十九，还是九万四千九百）、`50百`（小单位前有好几个数字）。
    还有后面不能再接位的 `8.5万3`，和像钟点的 `3点5`。"""
    assert read_number(text) == Unsure(Doubt.UNCLEAR_WORDING)


# --- 比账本能装的位数更多 ---

EIGHTEEN_PLACES = "0.123456789012345678"
NINETEEN_PLACES = "0.1234567890123456789"
FORTY_DIGITS = "1234567890" * 4


@pytest.mark.parametrize(
    "text",
    [
        NINETEEN_PLACES,
        "1.0000000000000000000",
        "0.0000000000000000001",
        NINETEEN_PLACES + " BTC",
        "$" + NINETEEN_PLACES,
        "0." + "0" * 199 + "1",
        "0." + "0" * 17 + "12345k",
    ],
)
def test_more_decimal_places_than_the_ledger_holds_are_not_rounded_away(text: str) -> None:
    """小数位数超过账本能装的 18 位时，不四舍五入，原因是小数位太多。
    例如 19 位小数的 `0.1234567890123456789`。
    `0.` 加 17 个 0 再加 `12345k` 乘完是 19 位小数，也一样。"""
    assert read_number(text) == Unsure(Doubt.TOO_MANY_DECIMAL_PLACES)


@pytest.mark.parametrize(
    "text",
    [
        FORTY_DIGITS + "1",
        "9" * 23 + "." + "9" * 18,
        "1" * 200,
        "1" * 200 + "k",
        FORTY_DIGITS[:37] + "万",
        FORTY_DIGITS + "k",
        "1" * 30 + "." + "1" * 30,
    ],
)
def test_more_digits_than_the_ledger_holds_are_not_cut_off(text: str) -> None:
    """有效数字超过账本能装的 40 位时，不截掉，原因是位数太多。
    例如 41 位的数、200 个 1、23 个 9 加小数点再加 18 个 9（共 41 位）。
    37 位数字加「万」乘完是 41 位，也一样。"""
    assert read_number(text) == Unsure(Doubt.TOO_MANY_DIGITS)


@pytest.mark.parametrize(
    "text",
    [
        EIGHTEEN_PLACES,
        "0.000000000000000001",
        FORTY_DIGITS,
        "9" * 22 + "." + "9" * 18,
    ],
)
def test_number_right_at_the_ledger_s_digit_limits_is_read_in_full(text: str) -> None:
    """正好在账本上限上的数，完整读准：18 位小数，或 40 位有效数字。
    读出的值写出来和原文一样。"""
    assert written(text) == text


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # 写出来有 19 位小数，乘完只有 15 位。
        (NINETEEN_PLACES + "万", "1234.567890123456789"),
        ("0.0000000000000000015k", "0.0000000000000015"),
        (FORTY_DIGITS[:36] + "万", FORTY_DIGITS[:36] + "0000"),
    ],
)
def test_digit_limits_apply_to_the_number_after_its_multiplier(text: str, value: str) -> None:
    """位数上限是对乘过乘数以后的数算的。
    19 位小数的数加「万」乘完只有 15 位小数，读准。36 位数字加「万」乘完正好 40 位，也读准。"""
    assert written(text) == value


# --- 范围、大概、一半和占比 ---


@pytest.mark.parametrize(
    "text",
    [
        "8 万到 8 万 5",
        "8万到8万5",
        "8万-8万5",
        "100~200",
        "100-200",
        "100\N{EN DASH}200",
        "100\N{EM DASH}200",
        "１００～２００",
        "2到3个",
        "100u-200u",
        "0.5至1",
        "2 to 3",
        "九万到十万",
        "8万刀到9万刀",
        "$100-$200",
    ],
)
def test_range_is_not_one_number(text: str) -> None:
    """两个数连在一起表示范围，不是一个数，原因是范围。
    例如 `8万到8万5`、`100-200`、`2 to 3`、`$100-$200`。"""
    assert read_number(text) == Unsure(Doubt.RANGE)


@pytest.mark.parametrize(
    "text",
    [
        "大概两万",
        "大约50",
        "约50",
        "差不多100",
        "两万左右",
        "两万上下",
        "两万多",
        "两万多刀",
        "三千来块",
        "十几个",
        "几千",
        "几个",
        "一些",
        "一百出头",
        "不到100",
        "100以上",
        "100+",
        "~100",
        "\N{ALMOST EQUAL TO}100",
        "<100",
        "about 50",
        "around 2k",
        "50 or so",
        "50ish",
        "nearly 3 BTC",
        "2 ETH maybe",
        "5 or more",
        "5 at most",
        "100 USDT approx",
        "两万 左右",
    ],
)
def test_approximate_amount_is_not_an_exact_number(text: str) -> None:
    """带「大概」意思的词说明数量不精确，原因是大概。
    例如 `大概两万`、`两万左右`、`两万多`、`十几个`、`100以上`、`about 50`、`50 or so`。"""
    assert read_number(text) == Unsure(Doubt.APPROXIMATE)


@pytest.mark.parametrize(
    "text",
    [
        "半个",
        "一半",
        "两个半",
        "一个半",
        "半",
        "半仓",
        "30%",
        "0.1%",
        "５０％",
        "50 percent",
        "50pct",
        "三成",
        "3倍",
        "8折",
        "1/2",
        "三分之一",
        "一部分",
    ],
)
def test_half_share_or_multiple_is_not_a_plain_amount(text: str) -> None:
    """半、百分比、成、倍、折、几分之几，不是一个普通数量，原因是一半、占比或倍数。
    例如 `半个`、`30%`、`50 percent`、`三成`、`3倍`、`8折`、`三分之一`。"""
    assert read_number(text) == Unsure(Doubt.HALF_OR_SHARE)


def test_doubt_about_the_number_itself_is_reported_before_doubt_about_its_wording() -> None:
    """数本身有疑问时先报它，不报「半」「左右」这类词带来的疑问。
    `十点半` 报说法说不清（「十点」凑不成数），不报一半。`1,5左右` 报分隔符有歧义，不报大概。"""
    assert read_number("十点半") == Unsure(Doubt.UNCLEAR_WORDING)
    assert read_number("1,5左右") == Unsure(Doubt.AMBIGUOUS_SEPARATOR)


@pytest.mark.parametrize("text", ["5m BTC", "5 million dollars", "2 k usdt", "1k5", "3k万"])
def test_stray_magnitude_word_never_yields_a_number(text: str) -> None:
    """放错地方的乘数词（`5m BTC`、`5 million dollars`、`1k5`、`3k万`），不读成读准的数。"""
    assert not isinstance(read_number(text), Recognised)


@pytest.mark.parametrize("text", ["很多", "好多", "多少", "大概", "左右", "about", "~", "to", "k"])
def test_vague_word_without_any_number_is_not_a_number(text: str) -> None:
    """只有含糊词、没有数的话（`很多`、`大概`、`about`、`~`、`k`），不是数。"""
    assert read_number(text) == NotANumber()


@pytest.mark.parametrize(
    ("text", "unit"),
    [("2ton", "ton"), ("3 atom", "atom"), ("5 dot", "dot")],
)
def test_unit_that_only_resembles_a_vague_word_stays_a_unit(text: str, unit: str) -> None:
    """名字长得像含糊词的币（`ton`、`atom`、`dot`），不被当成含糊说法，仍是单位。"""
    assert recognised(text).unit == unit


# --- 疑过一次的，永远不读准 ---
#
# 这些话里，单位中带着乘数、更小的单位或占比。
# 有的紧贴数字，有的隔开，有的在前，有的在后，写法各不相同。
# 它们的单位都不是程序认得的单位，所以一条都不能读准。
# 这一节只查不读准，不看是定不下还是不是数。

ONCE_DOUBTED = [
    # 单位里写进了乘数字母：紧贴认得的词，或单独一个。
    "3个w",
    "三个w",
    "3 个w",
    "两个w",
    "九个w",
    "1.5个w",
    "3个k",
    "3个W",
    "３个ｗ",
    "3个w刀",
    "3个w U",
    "3 个k刀",
    "3 w刀",
    "3 W刀",
    "3 k刀",
    "3刀k",
    "3个w币",
    "三个k刀",
    "3个m",
    "3个b",
    "3个t",
    "$3 w",
    "3 wu",
    "3 WU",
    "3 ku",
    "3个wu",
    "3个ku",
    "5 kusdt",
    "5 wUSDT",
    "5 kusd",
    "2 kbtc",
    "2 wbtc",
    "5 weth",
    "5 个 kU",
    "5g",
    "5 G",
    "5x",
    "5e",
    "5E",
    "5c",
    "5 p",
    "5 个 x",
    "5к",
    "5 mmETH",
    "5 ETHmm",
    "5 mmBTC",
    "5 kkETH",
    "5 mnSOL",
    "5 kmusdt",
    "5 mkusdt",
    "5 kkkusdt",
    "5 kilomusdt",
    "5 usdtkm",
    "5 mkbtc",
    "5 btcmk",
    "5 millikbtc",
    "100 satskm",
    "$3 times",
    "5 tenths of one btc",
    "5 kusdts",
    "5 kbtcs",
    "5 pico",
    "5 picoBTC",
    "5 μusdt",
    "5 μETH",
    "5 \N{MICRO SIGN}eth",
    # 表示数量级的词：复数、缩写，或别的语言的说法。
    "2 thousands",
    "2 THOUSANDS",
    "2 thousands DOGE",
    "5 millions",
    "5 millions PEPE",
    "3 hundreds",
    "5 grands",
    "5 dozens",
    "5 billions",
    "3 trillions",
    "2thousands",
    "5millions",
    "5 ks",
    "3 ws",
    "2 mils",
    "2 thousands of dollars",
    "5 mln",
    "5mln",
    "5 MLN",
    "2 bln",
    "2bln刀",
    "5 mill",
    "5 mio",
    "5 mia",
    "5 Mrd",
    "5 milliard",
    "5 tsd",
    "2 thou",
    "2 bil",
    "2 trn",
    "5 tril",
    "5 kilo",
    "5 kilos",
    "5 mega",
    "3 lakh",
    "3 lakhs",
    "3 lac",
    "3 crore",
    "3 crores",
    "3 wan",
    "3个wan",
    "3 个 wan",
    "3 WAN",
    "3 yi",
    "5 qian",
    "2 bai",
    "5 doz",
    "5 hundos",
    "5 pairs",
    "5 pair",
    "5 ezer",
    "5 millió",
    "5 millio",
    "5 milliárd",
    "5 mille",
    "5 mila",
    "5 тыс",
    "5 млн",
    "5 млрд",
    "3 Gs",
    "3 gs",
    "3 ts",
    "$3 t",
    "3 large",
    "3 shi",
    "3 millón",
    "3 millones",
    "3 tausend",
    "3个达不溜",
    "3 达不溜",
    "3 millionen",
    "3 milliarden",
    "3 thousandish",
    "3 milliontokens",
    "3 hundredfold",
    "3 dogethousand",
    "3 pepemillions",
    "3个XYZmillion",
    "3 mu",
    "3 mU",
    "3 musdt",
    "3 musd",
    "3 bU",
    "5 kiloUSDT",
    "5 megausdt",
    "3 mlnusdt",
    "3个mu",
    "5 kilobtc",
    "5 megaeth",
    "2 kdoge",
    "3 Uk",
    "3 uw",
    "3 USDTk",
    "3 usdtw",
    "3 usdm",
    "3 USDTwan",
    "3 btck",
    "3 BTCmln",
    "3 BTCthousand",
    "3 BTCthousands",
    "3个Uk",
    "$5 mln",
    "5 mln usdt in cash",
    "2 thousands usdt in cash",
    "3打",
    "三打",
    "3 打",
    "3打币",
    "5双",
    "5 双",
    "5对",
    "5 对",
    "3 个 打",
    "3 u 打",
    "3 U 双",
    # 用更小的钱或更小的币单位说的数额。
    "5毛",
    "五毛",
    "两毛",
    "5 毛",
    "5毛钱",
    "5角",
    "5角钱",
    "5分",
    "五分",
    "5分钱",
    "5厘",
    "十分",
    "5w毛",
    "三块五",
    "3块5",
    "5块3",
    "3块5毛",
    "三块五毛",
    "两毛五",
    "3元5角",
    "1元5",
    "十块零五毛",
    "3刀5",
    "三刀五",
    "50 cents",
    "50 cent",
    "50cents",
    "50 CENTS",
    "5 pence",
    "5 penny",
    "5 pennies",
    "100 sats",
    "100 sat",
    "100sats",
    "100 sats BTC",
    "5000 satoshis",
    "1 satoshi",
    "5 gwei",
    "5 Gwei",
    "100 wei",
    "3 lamports",
    "5 mao",
    "5 jiao",
    "5 fen",
    "$5 cents",
    "50 cents for each one",
    "5mBTC",
    "5 mBTC",
    "5mbtc",
    "5 MBTC",
    "5 mBTCs",
    "5个mBTC",
    "5uBTC",
    "5 uBTC",
    "5 UBTC",
    "5μBTC",
    "5 μBTC",
    "5 \N{MICRO SIGN}BTC",
    "$5 mBTC",
    "100sat",
    "100 SATS",
    "100 Sats",
    "1satoshi",
    "5000satoshis",
    "5000 Satoshis",
    "100聪",
    "100 聪",
    "一百聪",
    "5gwei",
    "5 GWEI",
    "100wei",
    "100 WEI",
    "5毫",
    "5 仙",
    "3个聪",
    "50便士",
    "50美分",
    "50 欧分",
    "5 finney",
    "5 szabo",
    "5 bits",
    "5 centavos",
    "5 centimes",
    "5 kopeks",
    "5kopek",
    "5kopeks",
    "5 centBTC",
    "5 BTCcent",
    "5 BTCcents",
    "5 satsBTC",
    "5 BTCsats",
    "5 Ucents",
    "5个BTCsats",
    "100 ksats",
    "21 ksats",
    "100 KSATS",
    "100 Ksat",
    "100 kSats",
    "100 ｋｓａｔｓ",
    "100个ksats",
    "100 ksat BTC",
    "100 kilosats",
    "100 kilosatoshi",
    "100 ksatoshis",
    "100 msat",
    "100 msats",
    "100 MSAT",
    "100 Msats",
    "100msat",
    "100 millisats",
    "100 millisatoshis",
    "100 megasats",
    "100 nanosats",
    "5 kwei",
    "5 Kwei",
    "5 KWEI",
    "5 mwei",
    "5 Mwei",
    "5 MWEI",
    "5mwei",
    "5 kgwei",
    "5 kGwei",
    "5 Mgwei",
    "5 microwei",
    "5 gigawei",
    "5 megagwei",
    "5 kcents",
    "5 mcent",
    "5 kpence",
    "5 klamports",
    "5 kmBTC",
    "5 mmbtc",
    "100 xyzsats",
    "5 abcwei",
    "5 个 qqqcents",
    "100 satsk",
    "100 satk",
    "5 weim",
    "5 gweik",
    "5 centkilo",
    "100 satsmilli",
    # 几分之几、占比或倍数。
    "5 thousandths",
    "5 hundredths",
    "5 tenths",
    "5 halves",
    "5 quarters",
    "5 thirds",
    "5 milli",
    "5 micro",
    "5 nano",
    "3 times",
    "3 fold",
    "5层",
    "5层仓",
    "5 bp",
    "5 bps",
    "5bps",
    "25 bips",
    "3 BTC倍",
    "3 U成",
    "3 U 成",
    "3 USDT折",
    "3 USDTpct",
    "3 pctUSDT",
    "3 btcbps",
    # 程序不读的表示数的字，和上面这些的更多写法。
    "3兆",
    "3 兆",
    "三兆",
    "两兆",
    "一兆",
    "1.5兆",
    "3兆刀",
    "3兆U",
    "3 兆 USDT",
    "3兆个",
    "3个兆",
    "3万兆",
    "3京",
    "3京U",
    "3个京",
    "3垓",
    "3 U兆",
    "3 USDT 兆",
    "3個萬",
    "3个點",
    "3个幺",
    "3卌",
    "3个陌",
    "3 阡",
    "3个壱",
    "3 弐",
    "3个打",
    "3 个双",
    "3个对",
    "3 U个打",
    "3个成",
    "3 个倍",
    "3个折",
    "3 个层",
    "3 BTC个倍",
    "3个仓位成",
    "5 tera",
    "5 peta",
    "5 teraBTC",
    "5 centi",
    "5 deciBTC",
    "5 femto",
    "5 attoFIL",
    "5 lovelace",
    "5 lovelaces",
    "5 drops",
    "5 kdrops",
    "5 kkk",
    "5 KKKK",
    "5 ww",
    "5 wk",
    "5个kkw",
    "$5 kk",
    "$5 kw",
    "3 達不溜",
    "3個雙",
    "3 對",
    "3層",
    "100聰",
    "5釐",
]


@pytest.mark.parametrize("text", ONCE_DOUBTED)
def test_text_once_doubted_for_its_unit_is_never_recognised(text: str) -> None:
    """上面那一大批话，单位里带着乘数、更小的单位、占比，或程序不读的表示数的字。
    一条都不能读成读准的数。例如 `3个w`、`5毛`、`5 kkk`、`3兆`、`100聰`。"""
    assert not isinstance(read_number(text), Recognised)


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("50u", "50", "u"),
        ("50 U", "50", "U"),
        ("5刀", "5", "刀"),
        ("5 coins", "5", "coins"),
        ("5 tether", "5", "tether"),
        ("3 bitcoin", "3", "bitcoin"),
        ("3 usdc", "3", "usdc"),
        ("3 USDT", "3", "USDT"),
        ("2 tokens", "2", "tokens"),
        ("3个u", "3", "个u"),
        ("3 个 U", "3", "个 U"),
        ("3w u", "30000", "u"),
        ("3w刀", "30000", "刀"),
        ("5K USDT", "5000", "USDT"),
        ("5k usdt", "5000", "usdt"),
        ("3 doge", "3", "doge"),
        ("3个BTC", "3", "个BTC"),
        ("3枚", "3", "枚"),
        ("5 USDC", "5", "USDC"),
        ("0.5 eth", "0.5", "eth"),
        ("5 op", "5", "op"),
    ],
)
def test_unit_with_nothing_in_it_that_changes_the_number_is_still_handed_back(
    text: str, value: str, unit: str
) -> None:
    """单位里没有任何会改变数的东西时，仍然读准，单位原样还回。
    例如 `50 U` 读出 50、单位 `U`，`3w刀` 读出 30000、单位「刀」。"""
    reading = recognised(text)

    assert format(reading.value, "f") == value
    assert reading.unit == unit


NUMBER_CHARACTERS = (
    "零〇一二三四五六七八九十百千万亿兆京垓秭穰沟涧正载极"
    "两俩仨廿卅卌皕半几幺点"
    "壹贰叁肆伍陆柒捌玖拾佰仟陌阡弌弍弎"
    "萬億兩倆貳參叄参陸溝澗載極點幾壱弐"
)

PLACES_FOR_A_NUMBER_CHARACTER = [
    "3{}",
    "3 {}",
    "3个{}",
    "3 个 {}",
    "3{}个",
    "3{}刀",
    "3{}U",
    "3 U{}",
    "3 U {}",
    "3 USDT{}",
    "3刀{}",
    "$3 {}",
    "三个{}",
]


@pytest.mark.parametrize("place", PLACES_FOR_A_NUMBER_CHARACTER)
@pytest.mark.parametrize("character", NUMBER_CHARACTERS)
def test_number_character_in_a_unit_never_leaves_the_bare_number(
    character: str, place: str
) -> None:
    """表示数的字（万、兆、半、几、点、壹等）放在 3 周围的十三个位置，每个都试。
    不能让程序把没改过的 3 读出来。
    要么按这个字改了数，要么不读成读准的数。"""
    # 程序读这个字的地方，它会改变数（「3万」是三万）。
    # 别的地方，整段就根本不是数。
    reading = read_number(place.format(character))

    assert not (isinstance(reading, Recognised) and reading.value == 3)


# 「廿」（二十）的第二种写法。
# 它单独试一遍，也在调用方许可它当词时试一遍，这样上面那张表不用改。
SECOND_FORM_OF_TWENTY = "卄"


@pytest.mark.parametrize("place", PLACES_FOR_A_NUMBER_CHARACTER)
@pytest.mark.parametrize("allowed", [(), (SECOND_FORM_OF_TWENTY,)])
def test_second_form_of_twenty_is_a_number_character_and_never_a_unit(
    place: str, allowed: tuple[str, ...]
) -> None:
    """「廿」的第二种写法「卄」也是表示数的字，放在各个位置都不读成读准的数。
    调用方许可它当词，也一样。"""
    reading = read_number(place.format(SECOND_FORM_OF_TWENTY), extra_units=allowed)

    assert not isinstance(reading, Recognised)


# 表示数的字的更多写法：「丗」是「卅」（三十），圆圈是「〇」（零）。
# 「貮」是「貳」（二），日文的「両」是「兩」，「穣」是「穰」。
# 试法和上面一样，这样上面的表不用改。
MORE_FORMS_OF_NUMBER_CHARACTERS = ("丗", "\N{WHITE CIRCLE}", "貮", "両", "穣")


@pytest.mark.parametrize("place", PLACES_FOR_A_NUMBER_CHARACTER)
@pytest.mark.parametrize("character", MORE_FORMS_OF_NUMBER_CHARACTERS)
@pytest.mark.parametrize("allowing", ["nothing", "the character"])
def test_more_forms_of_number_characters_are_never_a_unit(
    character: str, place: str, allowing: str
) -> None:
    """表示数的字的更多写法（丗、圆圈 ○、貮、両、穣），放在各个位置都不读成读准的数。
    调用方许可那个字，也一样。"""
    allowed = (character,) if allowing == "the character" else ()

    reading = read_number(place.format(character), extra_units=allowed)

    assert not isinstance(reading, Recognised)


MAGNITUDE_WORDS_IN_MANY_FORMS = [
    *("k", "K", "w", "W", "m", "M", "b", "B", "t", "g", "kk", "kw", "mm", "bn", "mn"),
    *("mil", "mill", "mln", "MLN", "mio", "mrd", "bln", "tsd", "wan", "WAN", "yi", "qian"),
    *("hundred", "hundreds", "thousand", "thousands", "Thousand", "million", "millions"),
    *("billion", "billions", "trillion", "grand", "grands", "dozen", "dozens", "lakh", "crore"),
]

PLACES_FOR_A_WORD_AWAY_FROM_THE_DIGITS = [
    "3 {}",
    "3个{}",
    "3 个{}",
    "3 个 {}",
    "三个{}",
    "两个{}",
    "1.5个{}",
    "３个{}",
    "3 {}刀",
    "3个{}刀",
    "3 {} USDT",
    "3 USDT {}",
    "3个{} U",
    "3刀{}",
    "3 {} 个",
    "$3 {}",
]

PLACES_FOR_A_WORD_RIGHT_AFTER_THE_DIGITS = ["3{}", "3{}刀", "3{} USDT", "3{}个", "$3{}"]

SMALLER_UNITS_IN_MANY_FORMS = [
    *("毛", "角", "分", "厘", "毫", "仙", "聪", "便士", "毛钱", "分钱", "美分"),
    *("cent", "cents", "Cents", "pence", "sat", "sats", "SATS", "satoshi", "satoshis"),
    *("gwei", "wei", "lamports", "mao", "fen"),
]

PLACES_FOR_A_SMALLER_UNIT = [
    "5{}",
    "5 {}",
    "五{}",
    "$5 {}",
    "5 {} BTC",
    "5 BTC {}",
    "5k{}",
    "5 个{}",
]


@pytest.mark.parametrize("place", PLACES_FOR_A_WORD_AWAY_FROM_THE_DIGITS)
@pytest.mark.parametrize("word", MAGNITUDE_WORDS_IN_MANY_FORMS)
def test_magnitude_word_anywhere_in_a_unit_never_yields_a_number(word: str, place: str) -> None:
    """表示数量级的词（k、m、million、hundred、lakh 等）出现在离数字有一段距离的单位里。
    不读成读准的数。"""
    assert not isinstance(read_number(place.format(word)), Recognised)


@pytest.mark.parametrize("place", PLACES_FOR_A_WORD_RIGHT_AFTER_THE_DIGITS)
@pytest.mark.parametrize("word", MAGNITUDE_WORDS_IN_MANY_FORMS)
def test_magnitude_word_right_after_the_digits_is_applied_or_doubted_never_dropped(
    word: str, place: str
) -> None:
    """表示数量级的词紧跟在数字后面时，不能被丢掉。
    要么乘进去，要么不读成读准的数，不会读出没乘过的 3。"""
    reading = read_number(place.format(word))

    assert not (isinstance(reading, Recognised) and reading.value == 3)


def test_only_k_and_w_right_after_the_digits_are_applied() -> None:
    """上面那张表里表示数量级的词，紧跟在 3 后面读准的只有 k、K、w、W。
    `3k` 读出 3000，`3w` 读出 30000。"""
    applied = {
        word: recognised(f"3{word}").value
        for word in MAGNITUDE_WORDS_IN_MANY_FORMS
        if isinstance(read_number(f"3{word}"), Recognised)
    }

    assert applied == {"k": 3000, "K": 3000, "w": 30000, "W": 30000}


@pytest.mark.parametrize("place", PLACES_FOR_A_SMALLER_UNIT)
@pytest.mark.parametrize("unit", SMALLER_UNITS_IN_MANY_FORMS)
def test_smaller_unit_anywhere_in_a_unit_never_yields_a_number(unit: str, place: str) -> None:
    """更小的钱或币单位（毛、分、聪、cent、sat、gwei 等）出现在单位的各个位置。
    不读成读准的数。"""
    assert not isinstance(read_number(place.format(unit)), Recognised)


# --- 不是数的话 ---


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "\n",
        "NaN",
        "nan",
        "sNaN",
        "Infinity",
        "-Infinity",
        "inf",
        "1e5",
        "1E5",
        "1e-5",
        "1.5e3",
        "1_000",
        "-5",
        "+5",
        "\N{MINUS SIGN}5",
        "(5)",
        "很多",
        "abc",
        "BTC",
        "007",
        "00.5",
        "01,234",
        "0x10",
        ".5",
        "5.",
        "5,",
        "\N{ARABIC-INDIC DIGIT ONE}\N{ARABIC-INDIC DIGIT TWO}",
        "\N{DEVANAGARI DIGIT ONE}\N{DEVANAGARI DIGIT TWO}",
        "\N{CIRCLED DIGIT ONE}",
        "5\N{SUPERSCRIPT TWO}",
        "1\N{ZERO WIDTH SPACE}000",
    ],
)
def test_text_that_is_not_a_number_is_called_that(text: str) -> None:
    """这些写法不是数，结果是「不是数」。
    例如空的、`NaN`、`Infinity`、指数 `1e5`、下划线 `1_000`、正负号 `-5`。
    还有前面多了 0 的 `007`，小数点在一头的 `.5`、`5.`，和别种文字的数字。"""
    assert read_number(text) == NotANumber()


# --- 把数写成账本的文字 ---

LEDGER_NUMBER = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def is_written_as_the_ledger_requires(text: str) -> bool:
    """这个函数回答：`text` 是不是账本要求的数字写法。这条规矩在这里独立重写，不借被测的代码。
    只有数字和至多一个小数点，没有指数、没有正负号，前面没有多余的 0。
    小数点后至多 18 位，有效数字至多 40 位，末尾的 0 也算有效数字。
    """
    if LEDGER_NUMBER.fullmatch(text) is None:
        return False
    whole, _, fraction = text.partition(".")
    significant = len((whole + fraction).lstrip("0")) or 1
    return len(fraction) <= 18 and significant <= 40


@pytest.mark.parametrize(
    "text",
    ["0", "7", "94900", "0.02", "1898.50", "0.000000033", "9" * 40, "0." + "0" * 17 + "1"],
)
def test_the_rule_used_to_judge_written_numbers_accepts_what_the_ledger_accepts(text: str) -> None:
    """这条测本文件自己重写的账本写法规矩：账本收的写法，它都接受。
    例如 `0`、`94900`、`1898.50`、40 个 9、小数点后 17 个 0 加 1。"""
    assert is_written_as_the_ledger_requires(text)


@pytest.mark.parametrize(
    "text",
    [
        "1e3",
        "1E+3",
        "3.3E-8",
        "007",
        "00.5",
        ".5",
        "5.",
        "-5",
        "-0",
        "+5",
        "1,000",
        " 5",
        "5 ",
        "",
        "NaN",
        "Infinity",
        "５",
        "0." + "0" * 18 + "1",
        "9" * 41,
    ],
)
def test_the_rule_used_to_judge_written_numbers_refuses_what_the_ledger_refuses(text: str) -> None:
    """这条测本文件自己重写的账本写法规矩：账本不收的写法，它都拒绝。
    例如指数 `1E+3`、前面带 0 的 `007`、负数 `-5`、`NaN`、19 位小数、41 位数字。"""
    assert not is_written_as_the_ledger_requires(text)


VALUES_THE_LEDGER_CAN_HOLD = [
    # 整数
    "0",
    "1",
    "7",
    "10",
    "94900",
    "1000000",
    # 小数
    "0.02",
    "0.5",
    "1898.5",
    "123456789.123456789",
    # 末尾带 0 的
    "1898.50",
    "0.020",
    "100.000",
    "1.0",
    "0.0",
    # 很大的数
    "1234567890" * 4,
    "9" * 22 + "." + "9" * 18,
    "1E+39",
    # 很小的数
    "0.000000033",
    "3.3E-8",
    "1E-7",
    "1E-18",
    "0.000000000000000001",
    # 内部用指数存的
    "1E+3",
    "1.5E+4",
    "0E-7",
    "0E+3",
    # 带符号的 0
    "-0",
    "-0.00",
]


@pytest.mark.parametrize("value", VALUES_THE_LEDGER_CAN_HOLD)
def test_written_number_has_the_form_the_ledger_requires(value: str) -> None:
    """账本能装的每一个值，`write_number` 写出来的文字都合账本的写法。"""
    assert is_written_as_the_ledger_requires(write_number(Decimal(value)))


@pytest.mark.parametrize("value", VALUES_THE_LEDGER_CAN_HOLD)
def test_written_number_reads_back_as_the_same_value(value: str) -> None:
    """`write_number` 写出来的文字读回来，值和原来一样，没有单位。"""
    text = write_number(Decimal(value))

    assert Decimal(text) == Decimal(value)
    assert recognised(text).value == Decimal(value)
    assert recognised(text).unit is None


@pytest.mark.parametrize("value", VALUES_THE_LEDGER_CAN_HOLD)
def test_writing_what_was_read_back_gives_the_same_text(value: str) -> None:
    """写出来的文字读回来再写一遍，得到同样的文字。"""
    text = write_number(Decimal(value))

    assert write_number(recognised(text).value) == text


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("94900", "94900"),
        ("0.02", "0.02"),
        ("1898.50", "1898.50"),
        ("0.020", "0.020"),
        ("1E+3", "1000"),
        ("1.5E+4", "15000"),
        ("3.3E-8", "0.000000033"),
        ("1E-18", "0.000000000000000001"),
        ("0E-7", "0.0000000"),
        ("0E+3", "0"),
        ("-0", "0"),
        ("-0.00", "0.00"),
        ("1E+39", "1" + "0" * 39),
    ],
)
def test_number_is_written_in_plain_digits_with_its_zeros_kept(value: str, text: str) -> None:
    """数一律写成普通数字，小数后的 0 照留。
    例如 `1E+3` 写成 `1000`，`3.3E-8` 写成 `0.000000033`，`-0.00` 写成 `0.00`。"""
    assert write_number(Decimal(value)) == text


def test_python_s_own_text_for_a_small_number_is_not_what_the_ledger_takes() -> None:
    """Python 自己把 0.000000033 写成带指数的文字，账本不收这种写法。
    `write_number` 写成 `0.000000033`。"""
    small = Decimal("0.000000033")

    assert not is_written_as_the_ledger_requires(str(small))
    assert write_number(small) == "0.000000033"


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "sNaN",
        "Infinity",
        "-Infinity",
        "-5",
        "-0.01",
        "0." + "0" * 18 + "1",
        "1." + "1" * 19,
        "9" * 41,
        "1E+40",
    ],
)
def test_number_the_ledger_cannot_hold_is_refused_instead_of_written(value: str) -> None:
    """账本装不下的数，不写出来，抛 `ValueError`。
    不是有限数的（`NaN`、`Infinity`）、负数的（`-5`、`-0.01`）都不写。
    还有 19 位小数、41 位数字、`1E+40` 这样超过位数上限的。"""
    with pytest.raises(ValueError, match="ledger"):
        write_number(Decimal(value))


def test_writing_does_not_depend_on_the_decimal_context_of_the_caller() -> None:
    """调用方把小数运算设成只留 3 位、向下舍入、舍入就报错时，`write_number` 不受影响。
    40 位的数照样完整写出来。"""
    hostile = decimal.Context(prec=3, rounding=decimal.ROUND_DOWN)
    hostile.traps[decimal.Inexact] = True
    hostile.traps[decimal.Rounded] = True
    long_number = Decimal("9" * 22 + "." + "9" * 18)

    with decimal.localcontext(hostile):
        text = write_number(long_number)

    assert text == "9" * 22 + "." + "9" * 18


# --- 对任何输入都成立的保证 ---

EVERY_KIND_OF_INPUT = [
    "0.02",
    "94,900",
    "1,5",
    "94.900",
    "９４９００",
    "8万刀",
    "$50",
    "1.2k",
    "5m",
    "九万四千九",
    "两三千",
    "9万4",
    "一点二万",
    NINETEEN_PLACES,
    FORTY_DIGITS + "1",
    "8万到8万5",
    "大概两万",
    "半个",
    "NaN",
    "1e5",
    "-5",
    "",
    "很多",
]

TEXT_THAT_IS_NOT_AN_AMOUNT = [
    "\x00",
    "5\x00",
    "\ud83d",
    "5\udc00",
    "\N{GRINNING FACE}",
    "5\N{ROCKET}",
    "\N{RIGHT-TO-LEFT OVERRIDE}5",
    "5\N{COMBINING ACUTE ACCENT}",
    "e\N{COMBINING ACUTE ACCENT}5",
    "\N{ROMAN NUMERAL FOUR}",
    "\N{VULGAR FRACTION ONE HALF}",
    "5\N{VULGAR FRACTION ONE HALF}",
    "\N{HANGZHOU NUMERAL FIVE}",
    "\N{IDEOGRAPHIC NUMBER ZERO}",
    "\N{CJK UNIFIED IDEOGRAPH-58F9}万",
    "bought 0.02 BTC at 94,900 at 9:40, fee 2 USDT",
    "昨天晚上 9 点 40 买了 0.02 个比特币",
    "\n\n\n",
    "1\n2",
    "0b101",
    "0o17",
    "1__0",
    "1\N{ARABIC DECIMAL SEPARATOR}5",
    "1\N{ARABIC THOUSANDS SEPARATOR}000",
    "二〇二六",
    "..",
    ",,",
    "$,",
    "k万点",
    pytest.param("\x00" * 50 + "5", id="many null characters"),
    pytest.param("1" * 20_000, id="twenty thousand digits"),
    pytest.param("1" * 20_000 + "万", id="twenty thousand digits and a multiplier"),
    pytest.param("9," * 10_000 + "9", id="ten thousand commas"),
    pytest.param("万" * 20_000, id="twenty thousand units"),
    pytest.param("一" * 20_000, id="twenty thousand number words"),
    pytest.param("零点" + "零" * 20_000 + "一", id="twenty thousand decimal places said"),
    pytest.param("5" + "u" * 20_000, id="a unit twenty thousand letters long"),
    pytest.param("5 " * 10_000, id="ten thousand separate digits"),
    pytest.param("到" * 5_000 + "5", id="five thousand range words"),
    pytest.param("5" + "到" * 5_000 + "5", id="five thousand range words between digits"),
    pytest.param("$" * 5_000, id="five thousand currency signs"),
]


@pytest.mark.parametrize("text", EVERY_KIND_OF_INPUT)
def test_same_text_always_gives_the_same_reading(text: str) -> None:
    """同一段话读两次结果相同，中间读了别的话也不受影响。"""
    first = read_number(text)
    for other in EVERY_KIND_OF_INPUT:
        read_number(other)

    assert read_number(text) == first


@pytest.mark.parametrize("text", EVERY_KIND_OF_INPUT)
def test_reading_does_not_depend_on_the_decimal_context_of_the_caller(text: str) -> None:
    """调用方把小数运算设成只留 3 位、向下舍入、舍入就报错时，读数的结果不受影响。"""
    hostile = decimal.Context(prec=3, rounding=decimal.ROUND_DOWN)
    hostile.traps[decimal.Inexact] = True
    hostile.traps[decimal.Rounded] = True

    with decimal.localcontext(hostile):
        reading = read_number(text)

    assert reading == read_number(text)


def test_long_number_is_multiplied_exactly_whatever_the_context_of_the_caller() -> None:
    """调用方把小数运算设成只留 3 位时，36 位数字加「.5万」仍然精确乘出 40 位的值，不舍入。"""
    hostile = decimal.Context(prec=3, rounding=decimal.ROUND_DOWN)

    with decimal.localcontext(hostile):
        reading = read_number(FORTY_DIGITS[:36] + "." + "5万")

    assert reading == Recognised(Decimal(FORTY_DIGITS[:36] + "5000"))


def is_a_sound_reading(reading: object) -> bool:
    """这个函数回答：`reading` 是不是三种结果之一，而且读准的值装得进账本。
    读准的值写成文字后要合账本的写法，值不变。定不下的要带一个 `Doubt`。
    """
    if isinstance(reading, Recognised):
        text = write_number(reading.value)
        return is_written_as_the_ledger_requires(text) and Decimal(text) == reading.value
    if isinstance(reading, Unsure):
        return isinstance(reading.reason, Doubt)
    return reading == NotANumber()


@pytest.mark.parametrize("text", [*EVERY_KIND_OF_INPUT, *TEXT_THAT_IS_NOT_AN_AMOUNT])
def test_no_text_makes_the_reader_raise(text: str) -> None:
    """两张表里的每一段话（含控制字符、残缺字符、几万字符的怪串），读数都不抛错。
    结果是三种之一，读准的值装得进账本。"""
    assert is_a_sound_reading(read_number(text))


@pytest.mark.parametrize("text", TEXT_THAT_IS_NOT_AN_AMOUNT)
def test_text_that_is_not_an_amount_never_becomes_a_number(text: str) -> None:
    """这些话不是数量，永远不读成读准的数。
    例如控制字符、表情、罗马数字、分数符号 ½、整句话，和几万个字符的怪串。"""
    assert not isinstance(read_number(text), Recognised)


# Python 不肯把超过几千位的数字串转成整数，这个串比那个上限还长。
MORE_DIGITS_THAN_PYTHON_TURNS_INTO_A_WHOLE_NUMBER = "4" * (sys.get_int_max_str_digits() + 700)


@pytest.mark.parametrize(
    ("place", "reason"),
    [
        ("9万{}", Doubt.UNCLEAR_WORDING),
        ("一万{}", Doubt.UNCLEAR_WORDING),
        ("1亿{}万", Doubt.UNCLEAR_WORDING),
        ("{}万三", Doubt.TOO_MANY_DIGITS),
        ("{}亿5000万", Doubt.TOO_MANY_DIGITS),
        ("{}万零五", Doubt.TOO_MANY_DIGITS),
        ("{}", Doubt.TOO_MANY_DIGITS),
        ("{}万", Doubt.TOO_MANY_DIGITS),
        ("0.{}", Doubt.TOO_MANY_DIGITS),
    ],
)
def test_count_of_thousands_of_digits_is_a_doubt_and_not_an_error(
    place: str, reason: Doubt
) -> None:
    """几千位的数字串（比 Python 能转成整数的上限还长）放进各种位置，结果是定不下，不抛错。
    接在「9万」「一万」后面，或夹在「1亿」和「万」中间，是说法说不清；别的位置是位数太多。"""
    text = place.format(MORE_DIGITS_THAN_PYTHON_TURNS_INTO_A_WHOLE_NUMBER)

    assert read_number(text) == Unsure(reason)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("5" * 36 + "万三", "5" * 36 + "3000"),
        ("12345万3", "123453000"),
        ("1亿12345678", "112345678"),
        ("1" + "0" * 35 + "万零五", "1" + "0" * 38 + "5"),
    ],
)
def test_long_count_that_the_ledger_can_hold_is_still_added_up(text: str, value: str) -> None:
    """很长的数，只要乘完装得下账本，仍然精确算出。
    例如 36 个 5 加「万三」读出 36 个 5 再加 3000，一共 40 位。"""
    assert written(text) == value


@pytest.mark.parametrize(
    "text",
    ["5" * 37 + "万三", "5" * 41 + "万三", "1" + "0" * 45 + "万零五", "1" + "0" * 40 + "万零三"],
)
def test_long_count_that_the_ledger_cannot_hold_has_too_many_digits(text: str) -> None:
    """乘完超过 40 位的长数（如 37 个 5 加「万三」），结果是位数太多。"""
    assert read_number(text) == Unsure(Doubt.TOO_MANY_DIGITS)


VERY_LONG = 50_000

# 每一段超长的话读成什么。它们读起来都不能慢。
# 用时只跟长度成正比的，只要百分之几秒。
# 要是跟长度的平方或立方成正比，就要几分钟甚至几小时。
VERY_LONG_TEXTS: dict[str, tuple[str, type]] = {
    "counters after letters that may hold a multiplier": ("5ku" + "个" * VERY_LONG, Unsure),
    "counters after a multiplier letter": ("5k" + "个" * VERY_LONG, NotANumber),
    "counters after a gap": ("5 " + "个" * VERY_LONG, NotANumber),
    "counters right after the number": ("5" + "个" * VERY_LONG, NotANumber),
    "known names one after another": ("5个" + "比特币现金" * (VERY_LONG // 5), NotANumber),
    "names that begin like other names": ("5w" + "以太坊以太" * (VERY_LONG // 5), NotANumber),
    "names with one character left over": ("5个" + "以太" * (VERY_LONG // 2) + "们", NotANumber),
    "letters after a multiplier letter": ("5k" + "u" * VERY_LONG, Unsure),
    "mathematical letters after a multiplier letter": (
        "5k" + in_bold("u") * VERY_LONG,
        Unsure,
    ),
    "mathematical letters": ("5 " + in_bold("u") * VERY_LONG, NotANumber),
    "letters and Chinese characters in turn": ("5ku" + "个u" * (VERY_LONG // 2), Unsure),
    "words": ("5 " + "u " * (VERY_LONG // 2), NotANumber),
    "gaps before a unit": ("5" + " " * VERY_LONG + "u", Recognised),
    "wide gaps before a unit": ("5" + "\N{IDEOGRAPHIC SPACE}" * VERY_LONG + "u", Recognised),
    "tabs and line breaks before a unit": ("5" + "\t\n" * (VERY_LONG // 2) + "u", Recognised),
    "gaps after the number": ("5" + " " * VERY_LONG, Recognised),
    "gaps before the number": (" " * VERY_LONG + "5", Recognised),
    "gaps and no number": (" " * VERY_LONG + "x", NotANumber),
    "gaps around a sign and no number": (
        " " * VERY_LONG + "$" + " " * VERY_LONG + "x",
        NotANumber,
    ),
    "gaps before something that is no unit": ("5" + " " * VERY_LONG + "#", NotANumber),
    "gaps around a word for a range": (
        "5" + " " * VERY_LONG + "to" + " " * VERY_LONG + "x",
        NotANumber,
    ),
    "gaps around a dash and a sign": (
        "5" + " " * VERY_LONG + "-" + " " * VERY_LONG + "$" + " " * VERY_LONG + "x",
        NotANumber,
    ),
    "gaps around a slash": ("5" + " " * VERY_LONG + "/" + " " * VERY_LONG + "x", NotANumber),
    "gaps before a share": ("5" + " " * VERY_LONG + "x成", Unsure),
    "numbers with gaps after each": (("5" + " " * 200) * (VERY_LONG // 201) + "x", Unsure),
    "number words with gaps after each": (
        ("五" + " " * 300) * (VERY_LONG // 301) + "#",
        NotANumber,
    ),
    "digits": ("5" * VERY_LONG, Unsure),
    "decimal places": ("0." + "5" * VERY_LONG, Unsure),
    "digits in groups of three": ("1" + ",000" * (VERY_LONG // 4), Unsure),
    "digits and a multiplier letter": ("5" * VERY_LONG + "k u", Unsure),
    "a count inside a number said in words": ("9万" + "4" * VERY_LONG, Unsure),
    "a count before a number said in words": ("5" * VERY_LONG + "万三", Unsure),
    "a count between 亿 and 万": ("1亿" + "5" * VERY_LONG + "万", Unsure),
    "the same number word": ("一" * VERY_LONG, Unsure),
    "thousands said again and again": ("九千" * (VERY_LONG // 2), Unsure),
    "a number said in full again and again": ("一万二千三百四十五" * (VERY_LONG // 9), Unsure),
    "zeros said": ("一" + "零" * VERY_LONG + "五", Unsure),
    "decimal places said": ("一点" + "五" * VERY_LONG, Unsure),
    "commas": ("5," * (VERY_LONG // 2), NotANumber),
    "ranges": ("5到" * (VERY_LONG // 2), Unsure),
    "vague words": ("大概" * (VERY_LONG // 2) + "5", Unsure),
    "marks on a letter": ("5 u" + "\N{COMBINING ACUTE ACCENT}" * VERY_LONG, NotANumber),
    "characters that are not seen": ("5" + "\N{ZERO WIDTH SPACE}" * VERY_LONG + "u", NotANumber),
    "letters that come apart into words": (
        "5 " + "\N{ARABIC LIGATURE SALLALLAHOU ALAYHE WASALLAM}" * VERY_LONG,
        NotANumber,
    ),
}


@pytest.mark.parametrize("name", VERY_LONG_TEXTS)
def test_very_long_text_is_answered_at_once(name: str) -> None:
    """每一种超长话（约五万到十五万个字符），两秒内读完，结果的种类和表里写的一样。
    例如连写的量词、一大串空格、几万位数字、重复的汉字数、一大堆逗号。"""
    text, kind = VERY_LONG_TEXTS[name]
    started = time.perf_counter()

    reading = read_number(text)

    seconds = time.perf_counter() - started
    assert isinstance(reading, kind)
    assert seconds < 2


def test_long_run_of_known_chinese_words_is_cut_in_time_that_grows_with_its_length() -> None:
    """调用方许可了 1 到 32 个「邦」组成的 32 个词。
    32 个「邦」连写读准，单位就是这 32 个「邦」。31 个「邦」加「们」，单位不认得。
    33 个「邦」超过单位上限，整段不是数。测试名说要看用时，这条没有计时。"""
    # 单位最多只能有 32 个字符。
    # 所以这里问调用方许可的词：一共 32 个，每一个都是下一个的开头。
    words = ["邦" * size for size in range(1, 33)]

    assert recognised_with("5" + "邦" * 32, *words).unit == "邦" * 32
    assert read_number("5" + "邦" * 31 + "们", extra_units=words) == Unsure(Doubt.UNKNOWN_UNIT)
    assert read_number("5" + "邦" * 33, extra_units=words) == NotANumber()


def test_every_short_string_of_number_characters_gets_a_sound_reading() -> None:
    """用 21 个常见字符（数字、万、千、十、零、点、k、w、空格、符号等）拼出所有一到三个字符的串。
    每一串读出来，都是三种结果之一，读准的值装得进账本。"""
    alphabet = "015., \N{IDEOGRAPHIC SPACE}万千十零两点kw$刀半-~e"
    texts = (
        "".join(letters)
        for size in (1, 2, 3)
        for letters in itertools.product(alphabet, repeat=size)
    )

    unsound = [text for text in texts if not is_a_sound_reading(read_number(text))]

    assert unsound == []


def test_recognised_number_survives_being_written_and_read_again() -> None:
    """用常见字符拼出所有一到四个字符的串。
    读准的，把它的值写成账本文字再读一遍，值不变。"""
    alphabet = "0159.,万千百十零一二两五点kw"
    texts = (
        "".join(letters)
        for size in (1, 2, 3, 4)
        for letters in itertools.product(alphabet, repeat=size)
    )
    changed = []
    for text in texts:
        reading = read_number(text)
        if isinstance(reading, Recognised):
            again = read_number(write_number(reading.value))
            if not isinstance(again, Recognised) or again.value != reading.value:
                changed.append(text)

    assert changed == []


# --- 和一种独立的说数方法对照 ---

SAID_DIGITS = "零一二三四五六七八九"


def said_below_ten_thousand(number: int) -> str:
    """这个函数把 1 到 9999 的数按规范的说法说出来，该有「零」的地方有「零」。"""
    words = ""
    skipped = False
    for size, unit in ((1000, "千"), (100, "百"), (10, "十"), (1, "")):
        digit, number = divmod(number, size)
        if digit == 0:
            skipped = bool(words)
            continue
        words += ("零" if skipped else "") + SAID_DIGITS[digit] + unit
        skipped = False
    return words


def said(number: int) -> str:
    """这个函数把小于一万亿的整数按规范的说法说出来。"""
    if number == 0:
        return "零"
    words = ""
    skipped = False
    sections = ((number // 10**8, "亿"), (number // 10**4 % 10**4, "万"), (number % 10**4, ""))
    for section, unit in sections:
        if section == 0:
            skipped = bool(words)
            continue
        needs_zero = bool(words) and (skipped or section < 1000)
        words += ("零" if needs_zero else "") + said_below_ten_thousand(section) + unit
        skipped = False
    return words.removeprefix("一") if words.startswith("一十") else words


def spread_of_whole_numbers() -> list[int]:
    """这个函数给出一批整数：0 到 12000 的每一个，再加上各种长度的、固定的一批更大的数。"""
    dice = random.Random(0)
    larger = [dice.randrange(10**size) for size in range(5, 13) for _ in range(1500)]
    rounder = [dice.randrange(1, 10**4) * 10 ** dice.randrange(1, 9) for _ in range(3000)]
    return [*range(12001), *larger, *rounder]


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (0, "零"),
        (10, "十"),
        (12, "十二"),
        (110, "一百一十"),
        (2005, "二千零五"),
        (10500, "一万零五百"),
        (100500, "十万零五百"),
        (1005000, "一百万五千"),
        (100005000, "一亿零五千"),
        (150000000, "一亿五千万"),
        (999999999999, "九千九百九十九亿九千九百九十九万九千九百九十九"),
    ],
)
def test_the_independent_way_of_saying_numbers_says_them_properly(number: int, words: str) -> None:
    """本文件自己的说数函数 `said`，说出的话和这几个已知的说法一致。
    例如 10 是「十」，2005 是「二千零五」，100005000 是「一亿零五千」。"""
    assert said(number) == words


def test_every_properly_said_whole_number_is_read_back_as_itself() -> None:
    """每个整数按规范说法说出来，读回来正好是这个数。
    范围是 0 到 12000 的每一个，加上各种长度的一万五千个固定的大数。"""
    misread = [
        number
        for number in spread_of_whole_numbers()
        if read_number(said(number)) != Recognised(Decimal(number))
    ]

    assert misread == []


def test_saying_two_as_liang_before_a_unit_changes_nothing() -> None:
    """把说法里百、千、万、亿前面的「二」换成「两」，读回来仍是同一个数。"""
    misread = []
    for number in spread_of_whole_numbers():
        words = re.sub(r"二(?=[百千万亿])", "两", said(number))
        if read_number(words) != Recognised(Decimal(number)):
            misread.append(number)

    assert misread == []


def test_dropping_the_last_unit_gives_the_same_number_or_a_doubt_never_another_number() -> None:
    """规范说法里，把末尾带位的最后一个字去掉（如「一万二千」去掉「千」）。
    读出的数要么不变，要么说不清，不能读成另一个数。读准的要超过 100 条。"""
    wrong = []
    read = 0
    for number in spread_of_whole_numbers():
        words = said(number)
        if re.search(r"[百千万亿][一二三四五六七八九][十百千]$", words) is None:
            continue
        reading = read_number(words[:-1])
        if isinstance(reading, Recognised):
            read += 1
            if reading.value != number:
                wrong.append(number)
        elif not isinstance(reading, Unsure):
            wrong.append(number)

    assert wrong == []
    assert read > 100


def test_sections_written_in_digits_give_the_same_number_or_a_doubt() -> None:
    """把整数按亿、万和剩下的几节用阿拉伯数字写（如 `9万4900`）。
    读出的数要么和原数一样，要么说不清，不能是别的数。读准的要超过 100 条。"""
    wrong = []
    read = 0
    for number in spread_of_whole_numbers():
        yi, wan, rest = number // 10**8, number // 10**4 % 10**4, number % 10**4
        if yi == 0 and wan == 0:
            continue
        # 最后一节要写满四位数字，如「9万4900」。
        # 写得少就成了借位的短写，「1万1」是一万一千。
        text = (f"{yi}亿" if yi else "") + (f"{wan}万" if wan else "") + f"{rest:04d}" * bool(rest)
        reading = read_number(text)
        if isinstance(reading, Recognised):
            read += 1
            if reading.value != number:
                wrong.append(number)
        elif not isinstance(reading, Unsure):
            wrong.append(number)

    assert wrong == []
    assert read > 100


def test_whole_number_written_with_thousands_commas_is_read_back_as_itself() -> None:
    """整数写成带千分位逗号的样子（如 `94,900`），读回来正好是这个数。"""
    misread = [
        number
        for number in spread_of_whole_numbers()
        if read_number(f"{number:,}") != Recognised(Decimal(number))
    ]

    assert misread == []
