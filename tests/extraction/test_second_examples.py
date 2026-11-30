"""这个文件测第二版提示词自带的例子：守规矩，也照产品负责人自己的说话方式写。
它们要守第一版例子的规矩。
每个格子都是原话的一段，数和时间都能读，回复读回来对得上。
它们都是买，原话里一个空格也没有，每个例子至少有一笔买卖。
每种要演示的写法，都用看得见的特征查一遍。
它存在是为了防例子写歪，或抄了语音集的标准答案。不向任何模型发东西。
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
from ledger_hand.extraction.prompts.second_examples import OWNER_EXAMPLES
from ledger_hand.extraction.reply_parser import ReplyRows, read_reply
from ledger_hand.extraction.reply_table import COPIED_FIELDS, SIDE_WORDS, Field
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord
from tests.extraction.scripted_runs import NOW, ZONE

NUMBER_FIELDS = (Field.QUANTITY, Field.PRICE, Field.TOTAL, Field.FEE)
EXAMPLE_ROWS = [(example, row) for example in OWNER_EXAMPLES for row in example.rows]
# 把看法和这笔买卖的其他部分分开的标点。
APART = "，。；"
# 数不许和语音集同一栏标准答案相同的那几栏。
OWN_NUMBERS = (Field.QUANTITY, Field.PRICE, Field.FEE)
CHINESE = re.compile(r"[一-鿿]")


def rows() -> list[ExampleRow]:
    """这个函数列出全部例子里的每一行。"""
    return [row for _, row in EXAMPLE_ROWS]


def where(example: Example, row: ExampleRow, field: Field) -> int:
    """这个函数交回 `field` 那一格的片段，在原话里的起点（从 0 数）。"""
    found = Passage(example.passage).find(row[field])
    assert isinstance(found, Piece)
    return found.start


# --- 例子守规矩 ----------------------------------------------------


@pytest.mark.parametrize(("example", "row"), EXAMPLE_ROWS)
def test_every_field_of_every_example_is_a_piece_of_its_passage(
    example: Example, row: ExampleRow
) -> None:
    """每个例子的每一行里，每个要抄的格子都是它原话的一段，而且字一样。"""
    passage = Passage(example.passage)

    for field in COPIED_FIELDS:
        if row.get(field):
            found = passage.find(row[field])
            assert isinstance(found, Piece), (field, row[field])
            assert found.text == row[field], (field, row[field])


@pytest.mark.parametrize(("example", "row"), EXAMPLE_ROWS)
def test_every_side_is_one_of_the_three_words_and_every_trade_a_buy(
    example: Example, row: ExampleRow
) -> None:
    """每一行的买卖方向都是回复表认的写法，而且都是买。"""
    assert row.get(Field.SIDE, "") in SIDE_WORDS
    assert row[Field.SIDE] == "buy"


@pytest.mark.parametrize(("example", "row"), EXAMPLE_ROWS)
def test_every_number_and_time_of_every_example_is_one_the_core_reads(
    example: Example, row: ExampleRow
) -> None:
    """每个例子里的数量、成交价、成交金额、手续费都读得出数，时间也读得出。
    读数时，币名和手续费币种当作可以跟在数后面的单位词。
    """
    allowed = tuple(row[field] for field in (Field.COIN, Field.FEE_CURRENCY) if row.get(field))
    for field in NUMBER_FIELDS:
        if row.get(field):
            assert isinstance(read_number(row[field], allowed), Recognised), row[field]
    if row.get(Field.TIME):
        assert isinstance(read_time(row[Field.TIME], NOW, ZONE), TimeRecognised), row[Field.TIME]


@pytest.mark.parametrize("example", OWNER_EXAMPLES)
def test_every_example_reply_is_read_back_as_its_rows(example: Example) -> None:
    """把例子写成回复，再读回来，得到的行和例子里的行一样。"""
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
    """例子的回复里，每一行都按回复表的顺序，写满十一个栏名。"""
    for example in OWNER_EXAMPLES:
        for row in json.loads(example_reply(example))["trades"]:
            assert list(row) == [field.value for field in Field]


@pytest.mark.parametrize(("example", "row"), EXAMPLE_ROWS)
def test_every_coin_and_currency_is_one_the_built_in_table_knows(
    example: Example, row: ExampleRow
) -> None:
    """每个例子里的币，内置的币表都认得。
    成交价货币和手续费货币那两格都是空的：写在数旁边的货币，不再单独抄一遍。
    """
    assert BUILT_IN_TABLE.find(row[Field.COIN]) is not None, row[Field.COIN]
    for field in (Field.PRICE_CURRENCY, Field.FEE_CURRENCY):
        assert not row.get(field), "a currency written next to its number is not copied again"


# --- 产品负责人自己的写法 --------------------------------------------------------


def test_every_example_has_a_trade_and_none_is_an_empty_table() -> None:
    """每个例子都至少有一笔买卖，没有空表的例子。"""
    assert all(example.rows for example in OWNER_EXAMPLES)


def test_no_example_has_a_space_and_every_one_is_in_chinese_on_okx() -> None:
    """每个例子的原话里没有空白，有汉字，每一行的平台都是 OKX。"""
    for example in OWNER_EXAMPLES:
        assert not re.search(r"\s", example.passage), example.passage
        assert CHINESE.search(example.passage)
        assert all(row[Field.PLATFORM] == "OKX" for row in example.rows)


def test_no_price_quantity_or_fee_is_a_number_of_the_voice_sets_gold_for_that_field() -> None:
    """例子里的数量、成交价、手续费，都不等于语音集同一栏的标准答案。
    不许把语音集的标准答案抄进例子。
    """
    gold: dict[Field, set[Decimal]] = {field: set() for field in OWN_NUMBERS}
    for sentence in load_set(VOICE_SET, Split.VOICE):
        for trade in sentence.trades:
            for field in OWN_NUMBERS:
                value = trade.value(field)
                if isinstance(value, Decimal):
                    gold[field].add(value)
    assert all(gold.values())

    for example, row in EXAMPLE_ROWS:
        allowed = (row[Field.COIN],)
        for field in OWN_NUMBERS:
            if row.get(field):
                reading = read_number(row[field], allowed)
                assert isinstance(reading, Recognised)
                assert reading.value not in gold[field], (example.passage, field)


# --- 例子要演示的写法 -------------------------------------------------


def test_an_amount_with_u_is_the_total_with_no_quantity_after_bu_and_before_mai_le_dian() -> None:
    """「补」后面和「买了点」前面，带 U 的数是成交金额，这时没有数量。
    要有例子写「补了 N U」，有例子写「N U买了点」，还有例子写「再补」。
    """
    shown = [
        example.passage
        for example, row in EXAMPLE_ROWS
        if row.get(Field.TOTAL, "").endswith("U")
        and not row[Field.TOTAL].endswith("USDT")
        and not row.get(Field.QUANTITY)
    ]

    assert any(re.search(r"补了?\d", passage) for passage in shown)
    assert any(re.search(r"\dU买了点", passage) for passage in shown)
    assert any("再补" in example.passage for example in OWNER_EXAMPLES)


def long_opinions() -> list[tuple[Example, ExampleRow]]:
    """这个函数列出看法较长的行：看法里有逗号，还有一个不是这一行成交价的数。"""
    found = []
    for example, row in EXAMPLE_ROWS:
        opinion = row.get(Field.OPINION, "")
        numbers = re.findall(r"\d+(?:\.\d+)?%?", opinion)
        if "，" in opinion and numbers and row.get(Field.PRICE) not in numbers:
            found.append((example, row))
    return found


def test_a_long_opinion_with_another_number_is_said_before_one_trade_and_after_another() -> None:
    """看法较长、里面有别的数时，要有例子说在成交价和时间前面，也要有例子说在后面。
    说在前面的，看法后面紧跟逗号、句号或分号。
    说在后面的，前面紧跟这类标点，并在原话末尾。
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
    """每一行的看法都不是空的，开头和结尾都不带逗号、句号或分号。"""
    for _, row in EXAMPLE_ROWS:
        opinion = row.get(Field.OPINION, "")
        assert opinion and opinion[0] not in APART and opinion[-1] not in APART


def test_quantity_price_and_fee_are_written_right_against_the_chinese() -> None:
    """数量、成交价、手续费都要有紧贴汉字、中间没有空格的写法。
    例子里有「成交60.24个」「手续费0.06024ARB」「142.6一个」。
    """
    passages_rows = EXAMPLE_ROWS

    assert any(
        re.fullmatch(r"\d[\d.]*个", row.get(Field.QUANTITY, ""))
        and ("成交" + row[Field.QUANTITY]) in example.passage
        for example, row in passages_rows
    )
    assert any(
        re.fullmatch(r"\d[\d.]*[A-Z]+", row.get(Field.FEE, ""))
        and ("手续费" + row[Field.FEE]) in example.passage
        for example, row in passages_rows
    )
    assert any(
        row.get(Field.PRICE) and (row[Field.PRICE] + "一个") in example.passage
        for example, row in passages_rows
    )


@pytest.mark.parametrize("words", ["买到", "买了点", "补仓", "限价单"])
def test_the_owners_words_for_a_buy_are_each_in_an_example_of_buys(words: str) -> None:
    """产品负责人说「买」的几种说法，各有例子，四组：买到、买了点、补仓、限价单。
    用到这个说法的例子，每一行都是买。
    """
    showing = [example for example in OWNER_EXAMPLES if words in example.passage]

    assert showing
    assert all(row[Field.SIDE] == "buy" for example in showing for row in example.rows)


def test_a_limit_order_filled_is_a_buy() -> None:
    """要有一个例子是限价单触发后成交，这也算买。"""
    assert any(
        "限价单" in example.passage and "触发后成交" in example.passage
        for example in OWNER_EXAMPLES
    )


def test_two_trades_share_the_time_and_exchange_and_each_has_an_opinion_in_its_own_part() -> None:
    """两笔买卖的例子，时间和交易所只说一次，两笔共用。
    第一笔的看法在它的成交价和手续费（取靠后的）之前，第二笔的看法在其后。
    每个两笔的例子都如此，至少有一个。
    """
    shown = 0
    for example in OWNER_EXAMPLES:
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
