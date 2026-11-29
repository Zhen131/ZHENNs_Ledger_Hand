"""这个文件测 `read_phrase`：一句时间的说法（「昨天晚上 9 点 40」「last Friday 3pm」）
由哪些部分组成，每部分说什么。
它只看字面，不看日历；说法怎么变成具体的日期和时刻，在 `timeparse` 的测试里测。
它存在是为了防读错说法。
不认得的话被硬读成一个时间，或者上午下午和钟点对不上，都算出错。
"""

from __future__ import annotations

from datetime import time, timedelta

import pytest

from ledger_hand.core.time_wording import (
    MAX_PHRASE_LENGTH,
    Clock,
    DayOfMonth,
    DaysBack,
    MonthDay,
    OnADay,
    Phrase,
    Refusal,
    RightNow,
    SpanBack,
    TimeCaution,
    Weekday,
    WeekReckoning,
    read_phrase,
)

NO_HALF = (TimeCaution.NO_HALF_OF_DAY,)
ONLY_A_HALF = (TimeCaution.ONLY_A_HALF_OF_DAY,)


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("刚才", RightNow()),
        ("3 小时前", SpanBack(timedelta(hours=3))),
        ("half an hour ago", SpanBack(timedelta(minutes=30))),
        ("三天前", OnADay(DaysBack(3))),
        ("上周五", OnADay(Weekday(4, WeekReckoning.LAST_WEEK))),
        ("上个周五", OnADay(Weekday(4, WeekReckoning.LAST))),
        ("last Friday", OnADay(Weekday(4, WeekReckoning.LAST))),
        ("周日", OnADay(Weekday(6, WeekReckoning.LATEST))),
        ("去年10月2号", OnADay(MonthDay(10, 2, years_back=1))),
        ("2026-10-02", OnADay(MonthDay(10, 2, year=2026))),
        ("Oct 2", OnADay(MonthDay(10, 2))),
        ("上个月15号", OnADay(DayOfMonth(15, months_back=1))),
        ("9点40", OnADay(DaysBack(0), Clock(9, 40), cautions=NO_HALF)),
        ("晚上9点40", OnADay(DaysBack(0), Clock(21, 40))),
        ("15:05:30", OnADay(DaysBack(0), Clock(15, 5, 30))),
        ("this afternoon", OnADay(DaysBack(0), not_before=time(12), cautions=ONLY_A_HALF)),
        ("昨天晚上9点40", OnADay(DaysBack(1), Clock(21, 40))),
    ],
)
def test_what_the_words_say(text: str, phrase: Phrase) -> None:
    """每句话读出来的内容，和表里写的一样：现在、往前一段时间、哪一天、几点几分。
    例如「9点40」按 24 小时制读，带「没说上午下午」的提醒；「this afternoon」只说了半天，
    只留下日子、「不早于 12 点」和提醒。
    """
    assert read_phrase(text) == phrase


# --- 先整理成普通写法 ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("ＹＥＳＴＥＲＤＡＹ", "yesterday"),
        ("昨天\N{IDEOGRAPHIC SPACE}晚上９点", "昨天晚上9点"),
        ("yesterday\N{NO-BREAK SPACE}at\N{NO-BREAK SPACE}9pm", "yesterday at 9pm"),
        ("11 o\N{RIGHT SINGLE QUOTATION MARK}clock", "11 o'clock"),
        ("3\tdays   ago", "3 days ago"),
        ("昨 天 晚 上 9 点 40", "昨天晚上9点40"),
    ],
)
def test_text_is_read_in_its_plain_form(text: str, plain: str) -> None:
    """全角字母和数字、全角空格、不换行空格、弯撇号、多余的空白，都先整理成普通写法再读。
    读出来的和直接写普通写法的一样，不是拒绝；汉字之间夹的空格也去掉。
    """
    assert read_phrase(text) == read_phrase(plain)
    assert not isinstance(read_phrase(text), Refusal)


@pytest.mark.parametrize(
    "text",
    [
        "\N{MATHEMATICAL BOLD SMALL Y}esterday",
        "yesterday\N{ZERO WIDTH SPACE}",
        "yester\N{SOFT HYPHEN}day",
        "\N{KELVIN SIGN}",
        "3 \N{LATIN SMALL LETTER DOTLESS I}",
        "\N{ARABIC-INDIC DIGIT NINE}:40",
        "9\N{RATIO}40",
        "昨天\N{EM SPACE}晚上9点",
        "昨天\n晚上9点",
    ],
)
def test_a_character_outside_the_known_words_is_not_folded_into_one(text: str) -> None:
    """长得像普通字母、数字或空格的别种字符，不当成普通写法，整句返回「不认得」。
    例如花体的 y、零宽空格、软连字符、开尔文符号、别种文字的数字 9、em 空格、换行。
    """
    assert read_phrase(text) is Refusal.UNKNOWN_WORDING


def test_a_text_at_the_length_limit_is_read_and_one_longer_is_not() -> None:
    """「昨天」后面补空格补满字数上限时能读；再多一个字符就不读，返回「不认得」。"""
    padded = "昨天".ljust(MAX_PHRASE_LENGTH)

    assert read_phrase(padded) == OnADay(DaysBack(1))
    assert read_phrase(padded + " ") is Refusal.UNKNOWN_WORDING


# --- 每个部分都得是已知的 -----------------------------------------------------

KNOWN_PHRASES = [
    "昨天晚上 9 点 40",
    "上周五下午三点",
    "yesterday at 9:40pm",
    "last Friday 3pm",
    "2026 年 10 月 2 日 15:05:30",
    "3 days ago at 9pm",
    "on Oct 2, 3pm",
    "20 分钟前",
]

STRANGERS = ["的", "#", "\N{ZERO WIDTH SPACE}", "左右", "?"]


@pytest.mark.parametrize("stranger", STRANGERS)
@pytest.mark.parametrize("text", KNOWN_PHRASES)
def test_an_unknown_piece_anywhere_makes_the_whole_text_unknown(text: str, stranger: str) -> None:
    """8 句能读的话，在每一个位置各插进一个不认得的东西（「的」「#」零宽空格「左右」「?」）。
    插进去以后，整句都返回「不认得」。
    """
    assert not isinstance(read_phrase(text), Refusal)
    for place in range(len(text) + 1):
        changed = text[:place] + stranger + text[place:]
        assert read_phrase(changed) is Refusal.UNKNOWN_WORDING, changed


@pytest.mark.parametrize("text", KNOWN_PHRASES)
def test_a_known_phrase_said_twice_is_not_read(text: str) -> None:
    """一句能读的话连着说两遍，中间一个空格，不读，返回「不认得」。"""
    assert read_phrase(f"{text} {text}") is Refusal.UNKNOWN_WORDING


# --- 一天里的某一段，不会把钟点挪到另一段去 -----------------------------------

# 一天里的每一段，在 24 小时制里能落在哪些钟点。
HALF_WORDS = {
    "凌晨": range(7),
    "早上": range(1, 12),
    "上午": range(1, 12),
    "中午": range(11, 15),
    "下午": range(13, 24),
    "傍晚": range(16, 21),
    "晚上": range(17, 24),
    "in the morning": range(1, 12),
    "in the afternoon": range(13, 24),
    "in the evening": range(17, 24),
    "at night": range(17, 24),
}


@pytest.mark.parametrize("hour", range(26))
@pytest.mark.parametrize(("word", "span"), HALF_WORDS.items())
def test_a_half_of_the_day_puts_the_hour_inside_it_or_is_ambiguous(
    word: str, span: range, hour: int
) -> None:
    """每种一天里的说法（凌晨、上午、in the evening 等）各配 0 到 25 点。
    读成钟点的，必须落在这一段里，也不带提醒；落不进去的（例如「晚上12点」）返回「有歧义」。
    大于 23 点的只要求没读成钟点，返回哪种原因这条不管。
    """
    text = f"{word}{hour}点" if not word.isascii() else f"at {hour} {word}"

    phrase = read_phrase(text)

    if isinstance(phrase, OnADay):
        assert phrase.clock is not None
        assert phrase.clock.hour in span
        assert phrase.cautions == ()
    else:
        # 超过 23 点没有这个钟点，24 点又是第二天的 0 点。
        assert phrase is Refusal.AMBIGUOUS or hour > 23


@pytest.mark.parametrize("hour", range(26))
@pytest.mark.parametrize(("suffix", "span"), [("am", range(1, 12)), ("pm", range(12, 24))])
def test_am_and_pm_put_the_hour_in_their_half(suffix: str, span: range, hour: int) -> None:
    """钟点 0 到 25 各配 am 和 pm。读成钟点的，am 落在 1 到 11 点，pm 落在 12 到 23 点。
    「12am」说不准，返回「有歧义」；0 点和 13 以上这类说不通的，返回「不认得」。
    """
    phrase = read_phrase(f"{hour}{suffix}")

    if isinstance(phrase, OnADay):
        assert phrase.clock is not None
        assert phrase.clock.hour in span
    elif hour == 12:
        assert phrase is Refusal.AMBIGUOUS
    else:
        assert phrase is Refusal.UNKNOWN_WORDING
