"""这个文件测抽取考题的 50 句和它们的标准答案：debug 集 30 句，期末考集 20 句。

它存在是为了防止考题集漏掉某种写法，或和提示词里的例子重复。
也防止标准答案自己写错。
期末考集和 debug 集一样检查：涵盖的项目、有没有照抄提示词例子、标准答案守不守规矩。
这里只读两个考题集文件，不调用任何模型。
"""

from __future__ import annotations

import pytest

from evals.cells import tidy_text
from evals.coverage import Item, coverage_table, feature_holds, items_of
from evals.gold import (
    DEBUG_SET,
    FINAL_SET,
    GoldTrade,
    Group,
    Sentence,
    Split,
    gold_draft,
    load_set,
)
from ledger_hand.core.assets import BUILT_IN_ASSETS
from ledger_hand.core.numbers import NotANumber, Recognised, Unsure, read_number
from ledger_hand.core.timeparse import TimeRecognised, read_time
from ledger_hand.core.trade import OccurredTime, TradeRecord
from ledger_hand.core.validation import DraftProblems, check_draft
from ledger_hand.extraction.prompts.first_examples import FIRST_EXAMPLES
from ledger_hand.extraction.reply_table import Field
from ledger_hand.extraction.unit_currency import currencies_in_unit, word_identity
from tests.live.test_live_extraction import PASSAGES as SMOKE_PASSAGES

DEBUG = load_set(DEBUG_SET, Split.DEBUG)
FINAL = load_set(FINAL_SET, Split.FINAL)
EVERY = DEBUG + FINAL
SCORED_TRADES = [
    pytest.param(sentence, trade, id=f"{sentence.id}-{at}")
    for sentence in EVERY
    for at, trade in enumerate(sentence.trades)
]
NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
# 两套考题集里都要点名出现：抽取已知比较难读的几种数字写法。
WRITINGS = (
    Item.PER_PIECE,
    Item.GAP_BEFORE_MULTIPLIER,
    Item.SPACE_THOUSANDS,
    Item.THOUSANDS_COMMA,
    Item.ADJACENT_NUMBERS,
)


def test_thirty_sentences_to_tune_against_and_twenty_kept_for_the_final_run() -> None:
    """debug 集有 30 句，用来调提示词；期末考集有 20 句，留到最后一次考；两边的归属标记不混。"""
    assert len(DEBUG) == 30
    assert len(FINAL) == 20
    assert {s.split for s in DEBUG} == {Split.DEBUG}
    assert {s.split for s in FINAL} == {Split.FINAL}


def test_ids_and_texts_are_unique() -> None:
    """50 句的编号各不相同，整理过的原话也各不相同。"""
    assert len({s.id for s in EVERY}) == 50
    assert len({tidy_text(s.text) for s in EVERY}) == 50


@pytest.mark.parametrize("item", list(Item), ids=lambda item: item.name)
def test_every_item_is_covered_in_both_sets(item: Item) -> None:
    """每一个涵盖项目（`Item`），在 debug 集和期末考集里都至少有 1 句涵盖。"""
    table = coverage_table(EVERY)

    assert table[item][Split.DEBUG] >= 1
    assert table[item][Split.FINAL] >= 1


@pytest.mark.parametrize("item", WRITINGS, ids=lambda item: item.name)
def test_the_hard_writings_of_numbers_are_in_both_sets(item: Item) -> None:
    """五种难读的数字写法，每一种在 debug 集和期末考集里都至少有 1 句要计分的句子用到。

    五种是：每个多少钱、倍数前有空格、千位之间有空格、千位逗号、两个数字挨着。
    """
    for sentences in (DEBUG, FINAL):
        assert any(item in items_of(s) for s in sentences if s.group is Group.SCORED)


@pytest.mark.parametrize("sentence", EVERY, ids=lambda s: s.id)
def test_every_hand_given_label_is_borne_out(sentence: Sentence) -> None:
    """每一句手工标的写法标签，这句话本身都确实具备。"""
    for feature in sentence.features:
        assert feature_holds(sentence, feature), feature


def test_the_kinds_of_trade_count_are_spread_alike() -> None:
    """一笔、两笔、三笔以上、没有买卖这四种句子，在 debug 集和期末考集里占的比例相差不超过 0.1。"""

    def share(sentences: tuple[Sentence, ...], item: Item) -> float:
        return sum(item in items_of(s) for s in sentences) / len(sentences)

    for item in (Item.ONE_TRADE, Item.TWO_TRADES, Item.THREE_OR_MORE, Item.NO_TRADE):
        assert abs(share(DEBUG, item) - share(FINAL, item)) <= 0.1, item


def test_no_sentence_repeats_a_prompt_example_or_a_smoke_passage() -> None:
    """50 句考题里没有一句和提示词里的例子、真模型冒烟测试用的句子重复。"""
    examples = {tidy_text(example.passage) for example in FIRST_EXAMPLES}
    smoke = {tidy_text(str(param.values[0])) for param in SMOKE_PASSAGES}

    for sentence in EVERY:
        assert tidy_text(sentence.text) not in examples, sentence.id
        assert tidy_text(sentence.text) not in smoke, sentence.id
        assert sentence.text not in {example.passage for example in FIRST_EXAMPLES}


def test_talk_and_passages_not_to_record_have_no_gold_trade() -> None:
    """标成「不该记录」的句子，标准答案里没有买卖，并写明是哪一类。

    debug 集有 4 句，期末考集也有 4 句。
    """
    not_to_record = [s for s in EVERY if s.group is Group.NOT_TO_RECORD]

    assert all(not s.trades and s.kind is not None for s in not_to_record)
    assert len([s for s in DEBUG if s.group is Group.NOT_TO_RECORD]) == 4
    assert len([s for s in FINAL if s.group is Group.NOT_TO_RECORD]) == 4


@pytest.mark.parametrize(("sentence", "trade"), SCORED_TRADES)
def test_the_check_of_a_draft_finds_missing_exactly_what_the_gold_answer_says(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """把每一笔标准答案当成草稿去做检查，缺什么栏正好和标准答案写的「缺」一致。

    标准答案写了缺哪几栏的，检查报的缺栏相同且没有别的违规；没写缺的，检查通过。
    """
    result = check_draft(gold_draft(trade, sentence.text), BUILT_IN_ASSETS, sentence.now)

    if trade.missing:
        assert isinstance(result, DraftProblems)
        assert result.missing == trade.missing
        assert result.violations == ()
    else:
        assert isinstance(result, TradeRecord), result


def allowed_units(trade: GoldTrade) -> tuple[str, ...]:
    """抽取交给读数字函数的单位词：这一笔的币，和手续费用的币，两个里写了的。"""
    phrases = (trade.cell(Field.COIN).phrase, trade.cell(Field.FEE_CURRENCY).phrase)
    return tuple(phrase for phrase in phrases if phrase is not None)


@pytest.mark.parametrize(("sentence", "trade"), SCORED_TRADES)
def test_every_gold_number_is_the_core_reading_of_its_phrase(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """数量、成交价、合计、手续费四栏里，标准答案的数字等于读数字函数对原话的读法。

    原话写了、标准答案的值却是空的，则读数字函数读出「拿不准」或「不是数字」。
    """
    for field in NUMBER_FIELDS:
        cell = trade.cell(field)
        if cell.phrase is None:
            continue
        reading = read_number(cell.phrase, extra_units=allowed_units(trade))
        if cell.value is None:
            assert isinstance(reading, Unsure | NotANumber), (field, reading)
        else:
            assert isinstance(reading, Recognised), (field, reading)
            assert reading.value == cell.value, field


@pytest.mark.parametrize(("sentence", "trade"), SCORED_TRADES)
def test_every_gold_time_is_the_core_reading_of_its_phrase(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """标准答案的时间，等于读时间函数在这句的考题时刻和时区下对原话的读法。

    原话写了、标准答案的值却是空的，则读时间函数没能读出确定的时间。
    """
    cell = trade.cell(Field.TIME)
    if cell.phrase is None:
        return
    reading = read_time(cell.phrase, sentence.now, sentence.zone)
    if cell.value is None:
        assert not isinstance(reading, TimeRecognised)
    else:
        assert isinstance(reading, TimeRecognised), reading
        assert isinstance(cell.value, OccurredTime)
        assert reading.time == cell.value


@pytest.mark.parametrize(("sentence", "trade"), SCORED_TRADES)
def test_every_gold_coin_and_currency_is_what_its_phrase_names(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """币、计价币种、手续费币种三栏，标准答案是原话指的那个币。

    平台和看法两栏，标准答案就是原话本身。
    """
    for field in (Field.COIN, Field.PRICE_CURRENCY, Field.FEE_CURRENCY):
        cell = trade.cell(field)
        if cell.phrase is not None:
            assert word_identity(cell.phrase, BUILT_IN_ASSETS) == cell.value, field
    for field in (Field.PLATFORM, Field.OPINION):
        cell = trade.cell(field)
        if cell.phrase is not None:
            assert cell.value == cell.phrase, field


@pytest.mark.parametrize(("sentence", "trade"), SCORED_TRADES)
def test_a_currency_written_with_a_number_is_in_the_gold_answer(
    sentence: Sentence, trade: GoldTrade
) -> None:
    """成交价、合计或手续费的数字带着币种时，标准答案对应的币种栏要正是这个币种。

    没有单独写币种时，抽取会把数字后面的单位当作币种，所以标准答案必须有。
    """
    for number_field, currency_field in (
        (Field.PRICE, Field.PRICE_CURRENCY),
        (Field.TOTAL, Field.PRICE_CURRENCY),
        (Field.FEE, Field.FEE_CURRENCY),
    ):
        phrase = trade.cell(number_field).phrase
        if phrase is None:
            continue
        reading = read_number(phrase, extra_units=allowed_units(trade))
        if not isinstance(reading, Recognised) or reading.unit is None:
            continue
        named = currencies_in_unit(reading.unit, BUILT_IN_ASSETS, allowed_units(trade))
        if named:
            assert trade.value(currency_field) == named[0].identity, number_field


@pytest.mark.parametrize("sentence", EVERY, ids=lambda s: s.id)
def test_every_gold_phrase_stands_in_the_passage(sentence: Sentence) -> None:
    """标准答案里每一栏写的原话，都真的出现在这句考题里。"""
    for trade in sentence.trades:
        for field, cell in trade.cells.items():
            if cell.phrase is not None:
                assert cell.phrase in sentence.text, field
