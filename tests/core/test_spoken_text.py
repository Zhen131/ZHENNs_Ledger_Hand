"""这个文件测 `tidy_spoken`：把用户说的原话，规整成程序后面好读的写法。
测的是它改了什么、记了什么，以及哪些话它碰都不碰（没有汉字的、已经规整过的）。
它存在是为了防两种出错：该留的话被改动，或者改了却没记下来。
改动要能从原话里一处一处找回来，原话才能留给那笔买卖自己的记录用。
所有数额都是编的。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from evals.gold import DEBUG_SET, FINAL_SET, Split, load_set
from evals.voice import VOICE_SET
from evals.writings import WRITINGS_SET
from ledger_hand.core.spoken_text import SPOKEN_ZONES, Change, ChangeKind, tidy_spoken
from ledger_hand.core.zones import is_zone_name

ZONE = "Europe/Budapest"
DEMO = Path(__file__).resolve().parents[1] / "live" / "demo_sentences.json"
_CHINESE = re.compile("[一-鿿〇]")


def _english_sentences() -> list[str]:
    said = [
        sentence.text
        for path, split in (
            (DEBUG_SET, Split.DEBUG),
            (FINAL_SET, Split.FINAL),
            (VOICE_SET, Split.VOICE),
            (WRITINGS_SET, Split.WRITINGS),
        )
        for sentence in load_set(path, split)
    ]
    said += [one["said"] for one in json.loads(DEMO.read_text(encoding="utf-8"))["sentences"]]
    return [text for text in said if _CHINESE.search(text) is None]


ENGLISH = _english_sentences()


def test_there_are_english_sentences_to_try() -> None:
    """测试用的英文句子至少有 10 句，下面逐句测才有东西可测。"""
    assert len(ENGLISH) >= 10


@pytest.mark.parametrize("said", ENGLISH)
def test_words_with_no_chinese_character_are_handed_back_as_they_were(said: str) -> None:
    """没有汉字的英文句子，规整后和原话一模一样，没有任何改动记录。"""
    tidied = tidy_spoken(said, ZONE)

    assert tidied.text == said
    assert tidied.changes == ()
    assert not tidied.changed


def test_seconds_in_english_are_kept() -> None:
    """英文句子里的秒不去掉：「9:40:15」原样留着。"""
    said = "Bought 0.02 BTC at 9:40:15 on 20 November 2026"

    assert tidy_spoken(said, ZONE).text == said


def test_a_name_that_is_not_a_zone_is_a_mistake_of_the_caller() -> None:
    """传进去的时区名字不是时区（例如 `Budapest`），说明调用方写错了，报 `ValueError`。"""
    with pytest.raises(ValueError, match="not a time zone name"):
        tidy_spoken("二六年十月", "Budapest")


def test_every_spoken_zone_names_a_zone() -> None:
    """嘴上说的时区（匈牙利时间、北京时间等）指向的，都是真正存在的时区名字。"""
    assert all(is_zone_name(zone) for zone in SPOKEN_ZONES.values())


def test_each_change_says_what_it_was_where_it_was() -> None:
    """一句话里有时区、年、日期、钟点、秒、数量时，每一处改动都记下原来是什么、在哪个位置。
    这句话一共改了 8 处：时区、年、两处日期、两处钟点、秒、数量。
    """
    said = "在匈牙利时间的二六年十一月二十号下午两点十二分三十秒花了三十五 USDT"

    tidied = tidy_spoken(said, ZONE)

    assert tidied.said == said
    assert tidied.text == "在2026年11月20号下午2点12分花了35 USDT"
    assert [change.kind for change in tidied.changes] == [
        ChangeKind.ZONE,
        ChangeKind.YEAR,
        ChangeKind.DATE,
        ChangeKind.DATE,
        ChangeKind.CLOCK,
        ChangeKind.CLOCK,
        ChangeKind.SECOND,
        ChangeKind.NUMBER,
    ]
    for change in tidied.changes:
        assert said[change.start : change.end] == change.said
    assert tidied.changes[0] == Change(ChangeKind.ZONE, "匈牙利时间的", "", 1, 7)


def test_the_changes_laid_on_the_words_said_give_the_words_tidied() -> None:
    """把每一处改动按位置放回原话，拼出来的话，和规整后的话一模一样。"""
    said = "二六年的九月零七号的下午的十五点三十八分，卖了七百四十七点二七个ADA，手续费0.七五"
    tidied = tidy_spoken(said, ZONE)

    text, position = "", 0
    for change in tidied.changes:
        assert change.start >= position
        text += said[position : change.start] + change.written
        position = change.end

    assert text + said[position:] == tidied.text
    assert tidied.changed


def test_tidying_twice_changes_nothing_more() -> None:
    """已经规整过的话再规整一次，不再有任何改动。"""
    said = "二六年十一月二十号下午十四点十二分三十一秒买了零点零零五个BTC，布达佩斯时间"
    once = tidy_spoken(said, ZONE).text

    assert tidy_spoken(once, ZONE).text == once
    assert tidy_spoken(once, ZONE).changes == ()


def test_a_time_said_with_a_zone_at_the_start_loses_the_mark_after_it_too() -> None:
    """时间前面说了时区，时区后面的逗号也一起去掉，所以得「14点12分买的」。"""
    assert tidy_spoken("匈牙利时间，十四点十二分买的", ZONE).text == "14点12分买的"


def test_a_time_said_with_the_same_zone_another_way_is_tidied_the_same() -> None:
    """账本是 `Asia/Shanghai` 时，「北京时间二六年十月三号下午三点」
    规整成「2026年10月3号下午3点」，时区说法去掉。
    """
    assert tidy_spoken("北京时间二六年十月三号下午三点", "Asia/Shanghai").text == (
        "2026年10月3号下午3点"
    )


def test_a_clock_with_shi_alone_is_not_taken_for_a_time() -> None:
    """「一时半会儿卖不掉」里的「一时」不是钟点，整句原样不动。"""
    assert tidy_spoken("一时半会儿卖不掉", ZONE).text == "一时半会儿卖不掉"


def test_a_lone_day_or_month_is_left_as_it_was() -> None:
    """只说了「一号」「十二月」，没有成串的时间，原样不动：「一号钱包里有十二月买的币」。"""
    assert tidy_spoken("一号钱包里有十二月买的币", ZONE).text == "一号钱包里有十二月买的币"
