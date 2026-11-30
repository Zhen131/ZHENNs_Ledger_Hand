"""这个文件测「在原话里找模型抄出来的片段」这一步。
它查片段是不是原话的一部分。找到就交回原话自己的字。
找不到就说明原因：不在原话里，或者把一个数切开了。
它存在是为了防两种错：把写法不同的片段误当成找到，把数切开了还当成找到。
话都是编的。
"""

from __future__ import annotations

import pytest

from ledger_hand.extraction.passage import MAX_PLACES_TRIED, Passage, Piece, PieceMiss

PASSAGE = "昨天晚上 9 点 40 在币安买了 0.02 个比特币，价格 94,900，手续费 1.2 USDT，感觉还会涨"


def piece(passage: str, phrase: str) -> Piece:
    """这个函数在 `passage` 里找 `phrase`，要求找到，交回找到的那一段。"""
    found = Passage(passage).find(phrase)
    assert isinstance(found, Piece), found
    return found


def miss(passage: str, phrase: str) -> PieceMiss:
    """这个函数在 `passage` 里找 `phrase`，要求找不到，交回找不到的原因。"""
    found = Passage(passage).find(phrase)
    assert isinstance(found, PieceMiss), found
    return found


@pytest.mark.parametrize(
    "phrase", ["比特币", "0.02 个比特币", "94,900", "9 点 40", "1.2 USDT", "感觉还会涨", "币安"]
)
def test_a_phrase_written_as_in_the_passage_is_a_piece(phrase: str) -> None:
    """片段和原话写得一样时就找得到，交回的字和片段一样。
    七个片段各查一次，例如「比特币」「94,900」「1.2 USDT」。
    """
    assert piece(PASSAGE, phrase).text == phrase


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("  比特币  ", "比特币"),
        ("0.02  个比特币", "0.02 个比特币"),
        ("0.02\t个比特币", "0.02 个比特币"),
        ("9\n点\N{IDEOGRAPHIC SPACE}40", "9 点 40"),
        ("９４，９００", "94,900"),
        ("１.２ ＵＳＤＴ", "1.2 USDT"),
        ("94，900 ", "94,900"),
    ],
)
def test_width_and_whitespace_are_tidied_on_the_phrase(phrase: str, expected: str) -> None:
    """片段里的全角半角和空白会先整理再找，七组都找得到。
    例如两个空格或制表符当一个空格，全角「９４，９００」当「94,900」。
    """
    assert piece(PASSAGE, phrase).text == expected


def test_the_piece_is_the_passages_own_text() -> None:
    """原话里写全角时，交回的是原话自己的全角字，不是模型抄的半角。
    原话「买了 ０.５  ＥＴＨ」查「0.5 ETH」，交回「０.５  ＥＴＨ」。
    原话里逗号后是换行，片段写成「，价格」没有这个换行，就找不到。
    """
    passage = "买了 ０.５  ＥＴＨ，\n价格　3,420"

    assert piece(passage, "0.5 ETH").text == "０.５  ＥＴＨ"
    assert piece(passage, "价格 3,420").text == "价格　3,420"
    assert piece(passage, "， 价格").text == "，\n价格"
    assert miss(passage, "，价格") is PieceMiss.NOT_IN_PASSAGE


@pytest.mark.parametrize(
    "phrase",
    [
        "btc",
        "BTC",
        "0.02个比特币",
        "94900",
        "9点40",
        "感觉要涨",
        "\N{ZERO WIDTH SPACE}比特币",
        "比特币\N{ZERO WIDTH JOINER}",
        "𝟗𝟒,𝟗𝟎𝟎",
        "Ⅰ",
        "比特币。",
        "1.2 usdt",
        PASSAGE + "。",
    ],
)
def test_anything_else_that_differs_is_not_a_piece(phrase: str) -> None:
    """除了全角半角和空白，别的写法不同都找不到，十三组都答不在原话里。
    例如大小写、少一个空格、少一个逗号、零宽空格、多一个句号。
    """
    assert miss(PASSAGE, phrase) is PieceMiss.NOT_IN_PASSAGE


def test_any_piece_of_the_passage_counts_even_part_of_a_word() -> None:
    """片段只要是原话的一段就算找到，哪怕只是一个词的一部分。
    「比特」是「比特币」的一部分，「ETH」是「ETHW」的一部分，都找得到。
    """
    assert piece(PASSAGE, "比特").text == "比特"
    assert piece("sold 2 ETHW", "ETH").text == "ETH"


def test_letter_case_counts() -> None:
    """英文字母的大小写算数：「ETH」和「eth」互相找不到。
    原话写 `ETH` 时片段写 `eth` 找不到，反过来也找不到。
    """
    assert piece("sold 2 ETH", "ETH").text == "ETH"
    assert miss("sold 2 ETH", "eth") is PieceMiss.NOT_IN_PASSAGE
    assert miss("sold 2 eth", "ETH") is PieceMiss.NOT_IN_PASSAGE


def test_a_full_width_passage_matches_an_ordinary_phrase_and_back() -> None:
    """原话是全角、片段是半角，找得到；反过来也找得到。
    两边交回的都是原话自己的写法。
    """
    assert piece("ｓｏｌｄ ２ ＥＴＨ", "2 ETH").text == "２ ＥＴＨ"
    assert piece("sold 2 ETH", "２ ＥＴＨ").text == "2 ETH"


def test_half_width_katakana_matches_its_full_width_form() -> None:
    """原话写半角片假名「ｶﾀｶﾅ」，片段写全角「カタカナ」，找得到。"""
    assert piece("ｶﾀｶﾅ で買った", "カタカナ").text == "ｶﾀｶﾅ"


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("price 94,900", "94"),
        ("price 94,900", "900"),
        ("price 94,900", "4,9"),
        ("1.2k USDT", "1.2"),
        ("8万刀", "8"),
        ("两万三", "两万"),
        ("零点五个", "零点"),
        ("9点40", "9点"),
        ("9点40", "40"),
        ("94.900", "94"),
        ("1,5", "5"),
    ],
)
def test_a_phrase_that_cuts_a_number_in_two_is_not_a_piece(passage: str, phrase: str) -> None:
    """片段只是原话里一个数的一部分时，答「切开了数」，十一组都是。
    例如「94」在「94,900」里，「8」在「8万刀」里，「9点」在「9点40」里。
    """
    assert miss(passage, phrase) is PieceMiss.CUTS_A_NUMBER


def test_the_first_place_that_cuts_no_number_is_the_piece() -> None:
    """片段在原话里出现几次时，取第一处没切开数的位置。
    「先 94,900 后 94 收」里查「94」，前一个在数里被跳过，取后一个。
    """
    passage = "先 94,900 后 94 收"

    found = piece(passage, "94")

    assert found.text == "94"
    assert found.numbers == ("94",)


def test_a_phrase_may_hold_several_numbers_and_whole_ones_only() -> None:
    """片段里可以有好几个数，但每个数只算写全的。
    「价格 94,900，手续费 1.2 USDT」里是 94,900 和 1.2；「8万刀」里的数是「8万」。
    片段只取「刀」时没有数。
    """
    found = piece(PASSAGE, "价格 94,900，手续费 1.2 USDT")

    assert found.numbers == ("94,900", "1.2")
    assert piece("8万刀", "8万刀").numbers == ("8万",)
    assert piece("8万刀", "刀").numbers == ()


def test_numbers_inside_a_piece_are_tidied() -> None:
    """片段里的数是整理后的样子：原话的全角「０.５」交回「0.5」。"""
    assert piece("买了 ０.５ ETH", "0.5 ETH").numbers == ("0.5",)


def test_the_passage_lists_its_numbers_as_written_and_tidied() -> None:
    """原话列出自己写的每个数，每个给原来的写法和整理后的写法。
    「买 ０.５ ETH 和 1.2ｋ U，两笔」列出 ０.５、1.2ｋ 和「两」。
    """
    passage = Passage("买 ０.５ ETH 和 1.2ｋ U，两笔")

    assert passage.numbers == (("０.５", "0.5"), ("1.2ｋ", "1.2k"), ("两", "两"))


@pytest.mark.parametrize("phrase", ["", " ", "\N{IDEOGRAPHIC SPACE}\n"])
def test_an_empty_phrase_is_not_a_piece(phrase: str) -> None:
    """片段是空的，或只有空白，答不在原话里。
    三组：空字符串、一个空格、全角空格加换行。
    """
    assert miss(PASSAGE, phrase) is PieceMiss.NOT_IN_PASSAGE


def test_a_phrase_longer_than_the_passage_is_not_a_piece() -> None:
    """片段比原话长很多时，答不在原话里。
    原话是 `BTC`，片段是 `BTC` 重复 10 万遍。
    """
    assert miss("BTC", "BTC" * 100_000) is PieceMiss.NOT_IN_PASSAGE


def test_a_long_passage_and_many_phrases_are_found_quickly() -> None:
    """原话很长、查很多次时仍然找得到，不会卡住。
    原话是一句话重复 1500 遍，查 2000 次都找到；16000 个 `1` 连成一个数时，查 `1` 答切开了数。
    （测试里没有设时间上限。）
    """
    passage = Passage("买了 0.1 BTC，价格 6万；" * 1500)

    for _ in range(2000):
        assert isinstance(passage.find("0.1 BTC"), Piece)
    assert isinstance(passage.find("买了 0.1 BTC，价格 6万；" * 3), Piece)
    assert Passage("1" * 16_000).find("1") is PieceMiss.CUTS_A_NUMBER


def test_a_phrase_is_looked_for_in_a_bounded_number_of_places() -> None:
    """一个片段最多试 `MAX_PLACES_TRIED` 个位置。
    片段 `1` 前面有 255 个切开数的位置，第 256 处才落单，找得到。
    前面有 257 个切开数的位置，已经超过上限，答切开了数。
    """
    within = "12 " * (MAX_PLACES_TRIED - 1) + "1"
    beyond = "12 " * (MAX_PLACES_TRIED + 1) + "1"

    assert piece(within, "1").text == "1"
    assert miss(beyond, "1") is PieceMiss.CUTS_A_NUMBER


def test_a_phrase_looked_up_twice_gives_the_same_answer() -> None:
    """同一个片段查两遍，答案是同一个对象。
    首尾多一个空格的写法，和不带空格的写法，答案也是同一个。
    """
    passage = Passage(PASSAGE)

    assert passage.find("比特币") is passage.find(" 比特币 ")
    assert passage.find("btc") is passage.find("btc")


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("ETH 3000一个，买了 2 个", "3000"),
        ("13.2一个买了 10 个 SOL", "13.2"),
        ("150一枚，卖了 3 枚", "150"),
        ("0.42 一个", "0.42"),
        ("0.42一个", "0.42"),
        ("价格 94900一个BTC", "94900"),
        ("手续费 2 USDT一笔", "2 USDT"),
        ("3000 each", "3000"),
        ("3000 apiece", "3000"),
        ("3点5一个", "3点5"),
        ("1,234一个", "1,234"),
        ("买了 1千零5一个", "1千零5"),
    ],
)
def test_a_number_then_so_much_a_piece_is_whole(passage: str, phrase: str) -> None:
    """数字后面跟着「一个、一枚、each」这种「每个多少钱」时，数字单独抄是一个完整的片段。
    十二组，例如「ETH 3000一个」里的「3000」，「1,234一个」里的「1,234」。
    """
    assert piece(passage, phrase).text == phrase


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("94900", "9490"),
        ("94900", "4900"),
        ("3万5", "3万"),
        ("九万四千九", "九万四"),
        ("1.25", "1.2"),
        ("1,234", "1,23"),
        ("两三千", "两"),
        ("两三千", "三千"),
        ("一亿五千", "一亿五"),
        ("一亿五千", "五千"),
        ("三四十个", "三"),
        ("1,5", "1"),
        ("9万4", "9万"),
        ("5十个", "5"),
    ],
)
def test_a_number_written_in_one_kind_of_writing_is_still_not_cut(
    passage: str, phrase: str
) -> None:
    """一个数从中间切开，仍然答切开了数，十四组都是。
    例如阿拉伯数字「94900」里取「9490」，中文数「九万四千九」里取「九万四」。
    也有数字带中文位的，例如「3万5」里取「3万」，「5十个」里取「5」。
    """
    assert miss(passage, phrase) is PieceMiss.CUTS_A_NUMBER


def test_a_leading_point_is_not_a_piece_of_a_number() -> None:
    """片段「.02」是「0.02」去掉零后的一段，算切开了数。"""
    assert miss("0.02 BTC", ".02") is PieceMiss.CUTS_A_NUMBER


def test_a_place_followed_by_one_still_reads_as_one_number_a_known_limit() -> None:
    """「30万一个」里片段取「30万」，仍答切开了数，这是已知的局限。
    因为「30万一个」可能读成 301000，所以「30万」被当成这个数的一部分。
    """
    assert miss("30万一个", "30万") is PieceMiss.CUTS_A_NUMBER


@pytest.mark.parametrize(
    ("passage", "phrase"),
    [
        ("1千零5", "5"),
        ("买了 1千零5 个 DOGE", "5 个"),
        ("2万零3百", "3百"),
        ("1亿零5万", "5万"),
        ("3万零5", "5"),
        ("两千零5", "5"),
        ("一万零5", "5"),
        ("1千〇5", "5"),
        ("2三千", "三千"),
        ("2三千", "2"),
        ("3四十个", "四十个"),
        ("3四十个", "3"),
        ("两3千", "3千"),
        ("两3千", "两"),
        ("3零5", "5"),
        ("3零5", "3"),
        ("第一3000一个", "3000"),
        ("3000一个", "一个"),
        ("3000一个", "一"),
        ("3000一千", "3000"),
        ("3000一", "3000"),
        ("3000壹个", "3000"),
    ],
)
def test_any_other_mixture_of_the_two_writings_is_cut(passage: str, phrase: str) -> None:
    """阿拉伯数字和中文数字混着写时，取其中一段，答切开了数，二十二组都是。
    例如「1千零5」里取「5」，「2三千」里取「三千」，「3000一个」里取「一个」。
    """
    assert miss(passage, phrase) is PieceMiss.CUTS_A_NUMBER


def test_the_numbers_inside_a_piece_split_off_one_and_a_counter() -> None:
    """「3000一个」整段取时，里面是 3000 和「一」两个数。
    只取「3000」时，里面只有 3000 一个数。
    """
    assert piece("3000一个", "3000一个").numbers == ("3000", "一")
    assert piece("ETH 3000一个", "3000").numbers == ("3000",)
