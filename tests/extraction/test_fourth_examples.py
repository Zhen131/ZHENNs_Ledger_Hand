"""这个文件测第四版提示词新加的 7 个例子：守不守规矩，有没有演示该演示的写法。
规矩和第一版例子的一样。
每格抄自原话，数和时间核心读得出，回复读回来行数和格子都对。
还有：每个都是在 OKX 买入，手续费用所买的币付，币都是内置币表认得的。
带中文的例子一个空格也没有，因为账本主人就这样写。演示的写法每一种都有测试。
它存在是为了防例子悄悄违规，或某种该演示的写法没人演示。不向任何模型发东西。
"""

from __future__ import annotations

import json
import re
from decimal import Decimal

import pytest

from evals.gold import Split, load_set
from evals.voice import VOICE_SET
from ledger_hand.core.coins import BUILT_IN_TABLE
from ledger_hand.core.numbers import Recognised, read_number
from ledger_hand.core.timeparse import TimeRecognised, read_time
from ledger_hand.extraction.passage import Passage, Piece
from ledger_hand.extraction.prompting import Example, ExampleRow, example_reply
from ledger_hand.extraction.prompts.fourth_examples import ADDED_EXAMPLES
from ledger_hand.extraction.prompts.second_examples import OWNER_EXAMPLES
from ledger_hand.extraction.reply_parser import ReplyRows, read_reply
from ledger_hand.extraction.reply_table import COPIED_FIELDS, SIDE_WORDS, Field
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord
from tests.extraction.scripted_runs import NOW, ZONE
from tests.extraction.test_second_examples import where

NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
ADDED_ROWS = [(example, row) for example in ADDED_EXAMPLES for row in example.rows]
# 把观点和这笔买卖的其他格子分开的几个标点。
APART = "，。；"
# 这几个字段的数，不许等于语音集同一字段的标准答案。
OWN_NUMBERS = (Field.QUANTITY, Field.PRICE, Field.FEE)
CHINESE = re.compile(r"[一-鿿]")
# 只用中文数字写的数：连着两个以上，没有阿拉伯数字。
CHINESE_NUMBER = re.compile(r"[零一二两三四五六七八九十百千万]{2,}")
# 英文里说时间用的词。
ENGLISH_TIME = re.compile(r"\b(?:morning|afternoon|evening|night|tonight|today|yesterday)\b")
# 数量写成单写的数，或「数、一个空格、币的英文名」。
ENGLISH_QUANTITY = re.compile(r"\d[\d.,]*(?: (?P<coin>[A-Za-z]+))?")


def in_chinese(example: Example) -> bool:
    """这个函数查例子的原话里有没有汉字。"""
    return CHINESE.search(example.passage) is not None


def english_examples() -> list[Example]:
    """这个函数列出原话里没有汉字的新例子。"""
    return [example for example in ADDED_EXAMPLES if not in_chinese(example)]


# --- 例子守规矩 ----------------------------------------------------------


@pytest.mark.parametrize(("example", "row"), ADDED_ROWS)
def test_every_field_of_every_example_is_a_piece_of_its_passage(
    example: Example, row: ExampleRow
) -> None:
    """每个新例子的每一行里，每个非空格子都是原话里的一段，原样抄出。"""
    passage = Passage(example.passage)

    for field in COPIED_FIELDS:
        if row.get(field):
            found = passage.find(row[field])
            assert isinstance(found, Piece), (field, row[field])
            assert found.text == row[field], (field, row[field])


@pytest.mark.parametrize(("example", "row"), ADDED_ROWS)
def test_every_side_is_one_of_the_three_words_and_every_trade_a_buy(
    example: Example, row: ExampleRow
) -> None:
    """每一行的买卖方向是三个词（buy、sell、空）之一，而且每个新例子都是买入。"""
    assert row.get(Field.SIDE, "") in SIDE_WORDS
    assert row[Field.SIDE] == "buy"


@pytest.mark.parametrize(("example", "row"), ADDED_ROWS)
def test_every_number_and_time_of_every_example_is_one_the_core_reads(
    example: Example, row: ExampleRow
) -> None:
    """每一行的数量、成交价、成交金额、手续费，核心都读得成数；时间格核心读得成时刻。"""
    allowed = tuple(row[field] for field in (Field.COIN, Field.FEE_CURRENCY) if row.get(field))
    for field in NUMBER_FIELDS:
        if row.get(field):
            assert isinstance(read_number(row[field], allowed), Recognised), row[field]
    if row.get(Field.TIME):
        assert isinstance(read_time(row[Field.TIME], NOW, ZONE), TimeRecognised), row[Field.TIME]


@pytest.mark.parametrize("example", ADDED_EXAMPLES)
def test_every_example_reply_is_read_back_as_its_rows(example: Example) -> None:
    """每个新例子写成的回复，读回来行数一样，每行的买卖方向和各格也和例子一致。"""
    record = ReplyRecord(
        model="x",
        elapsed_seconds=0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=FinishReason.STOPPED,
    )
    read = read_reply(ModelReply(text=example_reply(example), record=record))

    assert isinstance(read, ReplyRows)
    assert len(read.rows) == len(example.rows)
    for written, given in zip(read.rows, example.rows, strict=True):
        assert written.side is SIDE_WORDS[given.get(Field.SIDE, "")]
        assert dict(written.cells) == {f: t for f, t in given.items() if f is not Field.SIDE}


def test_the_example_replies_name_every_field_in_every_row() -> None:
    """每个新例子回复里的每一行，都按顺序写全 11 个字段。"""
    for example in ADDED_EXAMPLES:
        for row in json.loads(example_reply(example))["trades"]:
            assert list(row) == [field.value for field in Field]


@pytest.mark.parametrize(("example", "row"), ADDED_ROWS)
def test_every_coin_and_currency_is_one_the_built_in_table_knows(
    example: Example, row: ExampleRow
) -> None:
    """每一行的币，内置币表都认得。计价的钱和手续费的钱的格子留空，因为数后面的单位不再抄一遍。"""
    assert BUILT_IN_TABLE.find(row[Field.COIN]) is not None, row[Field.COIN]
    for field in (Field.PRICE_CURRENCY, Field.FEE_CURRENCY):
        assert not row.get(field), "a currency written next to its number is not copied again"


@pytest.mark.parametrize(("example", "row"), ADDED_ROWS)
def test_no_amount_said_as_the_fee_or_the_price_of_one_coin_is_put_as_the_total(
    example: Example, row: ExampleRow
) -> None:
    """成交金额的前面紧挨着不是「手续费」「fee」「单价」「@」`at`，后面紧挨着不是「一个」`each`。
    这样，说成手续费或一个币的成交价的数，就不会被放进成交金额。
    """
    total = row.get(Field.TOTAL, "")
    if not total:
        return
    start = where(example, row, Field.TOTAL)
    before = example.passage[:start].rstrip()
    after = example.passage[start + len(total) :].lstrip()

    assert not before.endswith(("手续费", "fee", "单价", "@", "at"))
    assert not after.startswith(("一个", "each"))


def test_every_example_has_a_trade_and_none_is_an_empty_table() -> None:
    """每个新例子至少有一行，没有空表。"""
    assert all(example.rows for example in ADDED_EXAMPLES)


def test_every_example_is_a_buy_on_okx_with_the_fee_paid_in_the_coin_bought() -> None:
    """每一行都是买入，平台是 OKX，手续费的写法以所买的币名结尾。"""
    for example, row in ADDED_ROWS:
        assert row[Field.SIDE] == "buy"
        assert row[Field.PLATFORM] == "OKX"
        assert row[Field.FEE].endswith(row[Field.COIN]), (example.passage, row[Field.FEE])


def test_every_example_with_chinese_in_it_has_no_space_at_all() -> None:
    """带中文的新例子，原话里一个空白字符也没有，而且至少有一个这样的例子。"""
    written = [example for example in ADDED_EXAMPLES if in_chinese(example)]

    assert written
    for example in written:
        assert not re.search(r"\s", example.passage), example.passage


def test_no_price_quantity_or_fee_is_a_number_of_the_voice_sets_gold_for_that_field() -> None:
    """每一行的数量、成交价、手续费，都不等于语音集同一个字段的任何标准答案的数。
    这是防例子的数和测试题的答案撞上。
    """
    gold: dict[Field, set[Decimal]] = {field: set() for field in OWN_NUMBERS}
    for sentence in load_set(VOICE_SET, Split.VOICE):
        for trade in sentence.trades:
            for field in OWN_NUMBERS:
                value = trade.value(field)
                if isinstance(value, Decimal):
                    gold[field].add(value)
    assert all(gold.values())

    for example, row in ADDED_ROWS:
        allowed = (row[Field.COIN],)
        for field in OWN_NUMBERS:
            if row.get(field):
                reading = read_number(row[field], allowed)
                assert isinstance(reading, Recognised)
                assert reading.value not in gold[field], (example.passage, field)


def test_no_example_is_one_of_the_examples_of_second() -> None:
    """没有一个新例子的原话，和第二版的例子相同。"""
    taken = {example.passage for example in OWNER_EXAMPLES}

    assert not [example.passage for example in ADDED_EXAMPLES if example.passage in taken]


# --- 例子要演示的写法 ---------------------------------------------------------


def test_an_amount_with_u_is_the_total_with_no_quantity_said_with_bu_zai_bu_and_mai_le_dian() -> (
    None
):
    """带 U 的成交金额（不是 USDT）、没有数量的例子，有三种说法。
    「补了」加数，「再补」加数，数加「U买了点」。
    """
    shown = [
        example.passage
        for example, row in ADDED_ROWS
        if row.get(Field.TOTAL, "").endswith("U")
        and not row[Field.TOTAL].endswith("USDT")
        and not row.get(Field.QUANTITY)
    ]

    assert any(re.search(r"补了\d", passage) for passage in shown)
    assert any(re.search(r"再补\d", passage) for passage in shown)
    assert any(re.search(r"\dU买了点", passage) for passage in shown)


def long_opinions() -> list[tuple[Example, ExampleRow]]:
    """这个函数列出观点有逗号、含不是成交价的数的那些行。"""
    found = []
    for example, row in ADDED_ROWS:
        opinion = row.get(Field.OPINION, "")
        numbers = re.findall(r"\d+(?:\.\d+)?%?", opinion)
        if "，" in opinion and numbers and row.get(Field.PRICE) not in numbers:
            found.append((example, row))
    return found


def test_a_long_opinion_with_another_number_is_said_before_one_trade_and_after_another() -> None:
    """这类长观点，至少有一条放在自己那笔的成交价和时间之前，后面紧跟标点。
    至少有一条放在它们之后，前面有标点，并且正好是原话的结尾。
    """
    before = after = 0
    for example, row in long_opinions():
        start = where(example, row, Field.OPINION)
        end = start + len(row[Field.OPINION])
        facts = [where(example, row, f) for f in (Field.PRICE, Field.TIME) if row.get(f)]
        if end < min(facts):
            before += 1
            assert example.passage[end] in APART
        if start > max(facts):
            after += 1
            assert example.passage[start - 1] in APART
            assert end == len(example.passage)

    assert before >= 1
    assert after >= 1


def test_no_opinion_holds_the_mark_that_sets_it_apart() -> None:
    """每个观点的开头和结尾，都不是逗号、句号、分号，免得把分隔的标点抄进观点里。"""
    opinions = [row[Field.OPINION] for _, row in ADDED_ROWS if row.get(Field.OPINION)]

    assert opinions
    for opinion in opinions:
        assert opinion[0] not in APART and opinion[-1] not in APART


def test_quantity_price_and_fee_are_written_right_against_the_chinese() -> None:
    """至少各有一例：数量写成「成交」紧挨「数字加个」，手续费写成「手续费」紧挨「数字加大写币名」。
    还有成交价写成数字紧挨「一个」。这些位置都没有空格。
    """
    assert any(
        re.fullmatch(r"\d[\d.]*个", row.get(Field.QUANTITY, ""))
        and ("成交" + row[Field.QUANTITY]) in example.passage
        for example, row in ADDED_ROWS
    )
    assert any(
        re.fullmatch(r"\d[\d.]*[A-Z]+", row.get(Field.FEE, ""))
        and ("手续费" + row[Field.FEE]) in example.passage
        for example, row in ADDED_ROWS
    )
    assert any(
        row.get(Field.PRICE) and (row[Field.PRICE] + "一个") in example.passage
        for example, row in ADDED_ROWS
    )


@pytest.mark.parametrize("words", ["买到", "买了点", "补仓", "限价单"])
def test_the_owners_words_for_a_buy_are_each_in_an_example_of_buys(words: str) -> None:
    """账本主人说买入的四种话「买到」「买了点」「补仓」「限价单」，各自出现在某个例子里。
    含这些话的例子，每一行都是买入。
    """
    showing = [example for example in ADDED_EXAMPLES if words in example.passage]

    assert showing
    assert all(row[Field.SIDE] == "buy" for example in showing for row in example.rows)


def test_a_limit_order_filled_is_a_buy() -> None:
    """有一个例子同时说了「限价单」和「触发后成交」，它的每一行都是买入。"""
    assert any(
        "限价单" in example.passage
        and "触发后成交" in example.passage
        and all(row[Field.SIDE] == "buy" for row in example.rows)
        for example in ADDED_EXAMPLES
    )


def test_two_trades_share_the_time_and_exchange_and_each_has_an_opinion_in_its_own_part() -> None:
    """有两笔买卖的例子里，两笔的时间和平台相同，而且在原话里各只写一次。
    两笔的观点不同。第一笔成交价、手续费中靠后的那个位置，第一笔的观点在它之前。
    第二笔的观点在它之后。至少有一个这样的例子。
    """
    shown = 0
    for example in ADDED_EXAMPLES:
        if len(example.rows) != 2:
            continue
        one, other = example.rows
        shared = (Field.TIME, Field.PLATFORM)
        assert all(one[f] == other[f] and example.passage.count(one[f]) == 1 for f in shared)
        assert one[Field.OPINION] != other[Field.OPINION]
        own_facts = max(where(example, one, f) for f in (Field.PRICE, Field.FEE))
        assert where(example, one, Field.OPINION) < own_facts
        assert where(example, other, Field.OPINION) > own_facts
        shown += 1

    assert shown >= 1


def test_an_english_passage_has_an_english_time_copied_in_english() -> None:
    """至少有一个英文例子，时间格是纯英文词，如 `today`、`yesterday`。
    它原样抄自原话，核心读得出。
    """
    shown = [
        row[Field.TIME]
        for example in english_examples()
        for row in example.rows
        if row.get(Field.TIME)
        and row[Field.TIME].isascii()
        and ENGLISH_TIME.search(row[Field.TIME])
        and row[Field.TIME] in example.passage
        and isinstance(read_time(row[Field.TIME], NOW, ZONE), TimeRecognised)
    ]

    assert shown


def test_a_price_in_chinese_numbers_is_copied_as_written_and_read_by_the_core() -> None:
    """至少有一个例子的成交价或数量，只用中文数字写，没有阿拉伯数字。
    它原样抄自原话，核心读得出。
    """
    shown = [
        (example.passage, row[field])
        for example, row in ADDED_ROWS
        for field in (Field.PRICE, Field.QUANTITY)
        if row.get(field)
        and CHINESE_NUMBER.fullmatch(row[field])
        and not re.search(r"\d", row[field])
        and row[field] in example.passage
        and isinstance(read_number(row[field], (row[Field.COIN],)), Recognised)
    ]

    assert shown


def test_an_english_passage_has_a_quantity_bare_or_with_an_english_coin_name() -> None:
    """英文例子里，至少有一个数量是单写的数，或「数加空格加英文币名」，没有「个」。
    币名要是内置币表认得的。其中至少有一个是单写的数。
    """
    shown = []
    for example in english_examples():
        for row in example.rows:
            quantity = row.get(Field.QUANTITY, "")
            matched = ENGLISH_QUANTITY.fullmatch(quantity)
            if not matched or CHINESE.search(quantity) or "个" in quantity:
                continue
            coin = matched.group("coin")
            if coin is None or BUILT_IN_TABLE.find(coin) is not None:
                shown.append((quantity, coin))

    assert shown
    assert any(coin is None for _, coin in shown), "one quantity is a bare number"
