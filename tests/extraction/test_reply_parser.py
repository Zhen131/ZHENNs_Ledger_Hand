"""这个文件测「把模型的回复读成一行一行」：回复合乎表的形状才读。
形状对的，读出买卖行；形状不对的，只给一个原因，不抛错。
它存在是为了防两种错：把形状不对的回复硬读成买卖，或形状对的反而读不出。
回复都是编的。
"""

from __future__ import annotations

import json

import pytest

from ledger_hand.core.trade import Side
from ledger_hand.extraction.reply_parser import (
    MAX_REPLY_CHARACTERS,
    MAX_ROWS,
    ReplyProblem,
    ReplyRows,
    Unreadable,
    read_reply,
)
from ledger_hand.extraction.reply_table import COPIED_FIELDS, REPLY_TABLE, SIDE_WORDS, Field
from ledger_hand.ports import FinishReason, ModelReply, ReplyRecord

FULL_ROW = {
    "side": "buy",
    "coin": "BTC",
    "quantity": "0.02",
    "price": "94,900",
    "total": "",
    "price_currency": "",
    "fee": "2 USDT",
    "fee_currency": "",
    "time": "9:40",
    "platform": "",
    "opinion": "我觉得要涨",
}


def reply(text: str, finish: FinishReason = FinishReason.STOPPED) -> ModelReply:
    """这个函数造一条假的模型回复，`text` 是回复的文字，`finish` 是结束原因。"""
    record = ReplyRecord(
        model="scripted",
        elapsed_seconds=0.0,
        prompt_tokens=None,
        reply_tokens=None,
        finish=finish,
    )
    return ModelReply(text=text, record=record)


def rows_of(text: str) -> ReplyRows:
    """这个函数读 `text`，要求读成买卖行，交回读出的行。"""
    result = read_reply(reply(text))
    assert isinstance(result, ReplyRows), result
    return result


def problem_of(text: str, finish: FinishReason = FinishReason.STOPPED) -> ReplyProblem:
    """这个函数读 `text`，要求读不出，交回读不出的原因。"""
    result = read_reply(reply(text, finish))
    assert isinstance(result, Unreadable), result
    return result.problem


def table(*rows: object) -> str:
    """这个函数把 `rows` 装成 `{"trades": [...]}` 这样的回复文字。"""
    return json.dumps({"trades": list(rows)}, ensure_ascii=False)


# --- 回复表本身 -------------------------------------------------------


def test_the_table_is_a_list_of_flat_rows_of_text() -> None:
    """回复表是一个买卖列表，每行平平的，每个格子都是文字。
    买卖方向只能选 `buy`、`sell` 或空，别的格子是任意文字，不许多出别的栏。
    """
    row = REPLY_TABLE["properties"]["trades"]["items"]  # type: ignore[index]

    assert REPLY_TABLE["required"] == ["trades"]
    assert REPLY_TABLE["properties"]["trades"]["type"] == "array"  # type: ignore[index]
    assert list(row["properties"]) == [field.value for field in Field]
    assert row["required"] == [field.value for field in Field]
    assert row["additionalProperties"] is False
    for field in COPIED_FIELDS:
        assert row["properties"][field.value] == {"type": "string"}
    assert row["properties"]["side"] == {"type": "string", "enum": ["buy", "sell", ""]}


def test_the_field_names_are_plain_words() -> None:
    """表里的栏名依次是十一个：`side`、`coin`、`quantity` 一直到 `opinion`。
    买卖方向的写法只有三种：`buy`、`sell` 和空。
    """
    assert [field.value for field in Field] == [
        "side",
        "coin",
        "quantity",
        "price",
        "total",
        "price_currency",
        "fee",
        "fee_currency",
        "time",
        "platform",
        "opinion",
    ]
    assert set(SIDE_WORDS) == {"buy", "sell", ""}


# --- 合乎形状的回复 ---------------------------------------------


def test_a_full_row_is_read_with_its_text_as_written() -> None:
    """一行写满时，每个不空的格子都照原样读出。
    买卖方向读成买，空的格子不放进结果。
    """
    (row,) = rows_of(table(FULL_ROW)).rows

    assert row.side is Side.BUY
    assert row.cells == {
        Field.COIN: "BTC",
        Field.QUANTITY: "0.02",
        Field.PRICE: "94,900",
        Field.FEE: "2 USDT",
        Field.TIME: "9:40",
        Field.OPINION: "我觉得要涨",
    }


def test_an_empty_list_is_no_rows() -> None:
    """回复是空列表时，读出零行。"""
    assert rows_of('{"trades": []}').rows == ()


def test_rows_keep_their_order() -> None:
    """读出的行保持回复里的先后：BTC 卖、ETH、SOL。
    没写买卖方向的行，方向是空。
    """
    rows = rows_of(table({"coin": "BTC", "side": "sell"}, {"coin": "ETH"}, {"coin": "SOL"})).rows

    assert [row.cells[Field.COIN] for row in rows] == ["BTC", "ETH", "SOL"]
    assert [row.side for row in rows] == [Side.SELL, None, None]


def test_a_missing_field_counts_as_empty() -> None:
    """回复里没写的格子当成空，只留写了的那一格。"""
    (row,) = rows_of(table({"coin": "BTC"})).rows

    assert row.side is None
    assert row.cells == {Field.COIN: "BTC"}


@pytest.mark.parametrize("blank", ["", " ", "\t\n", "\N{IDEOGRAPHIC SPACE}", "\N{NO-BREAK SPACE}"])
def test_text_of_nothing_but_whitespace_counts_as_empty(blank: str) -> None:
    """只有空白的格子当成空，五组。
    空字符串、空格、制表符加换行、全角空格、不换行空格。
    """
    (row,) = rows_of(table({"coin": blank, "price": "3,420"})).rows

    assert row.cells == {Field.PRICE: "3,420"}


def test_keys_the_table_does_not_have_are_ignored() -> None:
    """表里没有的键不理：行里多出的键和最外层多出的键都放在一边。
    大写开头的 `Coin` 也算多出的键，币名仍是 BTC。
    """
    row_with_more = {**FULL_ROW, "leverage": "10x", "Coin": "ETH", "notes": ["a"], "n": 5}
    reply_with_more = {"trades": [row_with_more], "comment": "done", "count": 1}

    (row,) = rows_of(json.dumps(reply_with_more)).rows

    assert row.cells[Field.COIN] == "BTC"
    assert set(row.cells) <= set(COPIED_FIELDS)


def test_an_empty_row_is_read_and_says_it_is_empty() -> None:
    """每个格子都是空的行，读得出，并说明自己是空行。
    只写了买卖方向的行不算空行。
    """
    (row,) = rows_of(table({field.value: "" for field in Field})).rows

    assert row.is_empty
    assert not rows_of(table({"side": "buy"})).rows[0].is_empty


def test_text_with_odd_characters_is_still_text() -> None:
    """带零宽空格、表情、数学粗体字母的文字，仍是合法文字，原样读出。"""
    odd = "\N{ZERO WIDTH SPACE}BTC\N{GRINNING FACE}𝐁"

    (row,) = rows_of(table({"coin": odd})).rows

    assert row.cells == {Field.COIN: odd}


def test_the_reply_may_be_surrounded_by_whitespace() -> None:
    """回复前后有空白和换行时，仍读得出买卖行。"""
    assert rows_of("\n  " + table(FULL_ROW) + "\n").rows


# --- 不合形状的回复 --------------------------------------------


def test_a_reply_cut_off_at_the_length_limit_is_not_read() -> None:
    """回复因撞到长度上限而停时，不读，原因是「被截断」。
    两种都是：一份完整的表，和一份写到一半的表。
    """
    assert problem_of(table(FULL_ROW), FinishReason.LENGTH_LIMIT) is ReplyProblem.CUT_OFF
    assert problem_of('{"trades": [{"coin": "BT', FinishReason.LENGTH_LIMIT) is (
        ReplyProblem.CUT_OFF
    )


def test_a_reply_whose_finish_is_not_reported_is_read() -> None:
    """结束原因没有报告时，回复照常读。"""
    assert isinstance(read_reply(reply(table(FULL_ROW), FinishReason.NOT_REPORTED)), ReplyRows)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "not json at all",
        '{"trades": [',
        '{"trades": []',
        "{'trades': []}",
        '{"trades": [],}',
        '```json\n{"trades": []}\n```',
        'Here you go: {"trades": []}',
        '{"trades": []} and more',
        '{"trades": [{"coin": NaN}]}',
        '{"trades": [{"coin": Infinity}]}',
        '{"trades": [{"coin": -Infinity}]}',
        "\N{BYTE ORDER MARK}" + '{"trades": []}',
    ],
)
def test_text_that_is_not_json_is_not_read(text: str) -> None:
    """不是合法 JSON 的文字，不读，原因是「不是 JSON」，十四组。
    例如空字符串、没写完的括号、单引号、多余的逗号、代码块包着、前后多出的字。
    还有 `NaN`、`Infinity`、`-Infinity`，和开头多一个字节顺序标记。
    """
    assert problem_of(text) is ReplyProblem.NOT_JSON


def test_lists_nested_beyond_the_parser_are_not_json() -> None:
    """套得太深、超过解析器能读的层数，也算不是 JSON，不报错。
    两种：10 万层的方括号，5 万层的对象。
    """
    assert problem_of("[" * 100_000 + "]" * 100_000) is ReplyProblem.NOT_JSON
    assert problem_of('{"a":' * 50_000 + "1" + "}" * 50_000) is ReplyProblem.NOT_JSON


@pytest.mark.parametrize(
    "text",
    [
        '{"trades": [], "trades": []}',
        '{"trades": [{"coin": "BTC", "coin": "ETH"}]}',
        '{"trades": [{"coin": "BTC", "extra": {"a": 1, "a": 2}}]}',
    ],
)
def test_a_key_written_twice_is_not_read(text: str) -> None:
    """同一个对象里同一个键写了两遍，不读，原因是「键重复」。
    三组：最外层、行里、行里多出的那一栏里面。
    """
    assert problem_of(text) is ReplyProblem.REPEATED_KEY


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        json.dumps([FULL_ROW]),
        "null",
        "true",
        "5",
        '"trades"',
        "{}",
        '{"Trades": []}',
        '{"trade": []}',
        '{"trades": null}',
        '{"trades": "none"}',
        '{"trades": {"coin": "BTC"}}',
        '{"trades": 0}',
        '{"rows": [{"coin": "BTC"}]}',
    ],
)
def test_anything_but_an_object_with_a_list_of_trades_is_not_read(text: str) -> None:
    """回复不是「带 `trades` 列表的对象」时，不读，原因是「没有买卖列表」，十四组。
    例如列表、`null`、数、空对象、键名大小写不对、`trades` 不是列表。
    """
    assert problem_of(text) is ReplyProblem.NO_TRADES_LIST


def test_more_rows_than_the_limit_are_not_read() -> None:
    """行数不超过上限 `MAX_ROWS`（200）才读，多一行就不读。
    200 行读得出；201 行和 5000 行都不读，原因是行数太多。
    """
    assert len(rows_of(table(*[FULL_ROW] * MAX_ROWS)).rows) == MAX_ROWS
    assert problem_of(table(*[FULL_ROW] * (MAX_ROWS + 1))) is ReplyProblem.TOO_MANY_ROWS
    assert problem_of(table(*[{}] * 5000)) is ReplyProblem.TOO_MANY_ROWS


@pytest.mark.parametrize("item", [None, "BTC", 5, 1.5, True, [], [FULL_ROW], ["buy", "BTC"]])
def test_a_row_that_is_not_an_object_is_not_read(item: object) -> None:
    """有一行不是对象时，不读，原因是「行不是对象」，八组。
    例如 `null`、字符串、数、`true`、空列表。前面一行是好的，也一起不读。
    """
    assert problem_of(table(FULL_ROW, item)) is ReplyProblem.ROW_NOT_AN_OBJECT


@pytest.mark.parametrize("value", [None, 0, 0.02, -1, True, False, [], ["BTC"], {}, {"a": "b"}])
@pytest.mark.parametrize("field", list(Field))
def test_a_field_holding_anything_but_text_is_not_read(field: Field, value: object) -> None:
    """一个格子里装的不是文字时，不读，原因是「格子不是文字」。
    十一个栏、十种值各配一对，共 110 组，值例如 `None`、0、0.02、`True`、列表、对象。
    买卖方向这一栏也一样，不算「方向不对」。
    """
    assert problem_of(table({**FULL_ROW, field.value: value})) is ReplyProblem.CELL_NOT_TEXT


def test_a_number_of_thousands_of_digits_is_not_built() -> None:
    """格子里是几万位的数，或 `1e999999` 时，不读，原因是「格子不是文字」。
    也就是不去造出这么大的数。
    """
    huge = "9" * 50_000

    assert problem_of('{"trades": [{"price": ' + huge + "}]}") is ReplyProblem.CELL_NOT_TEXT
    assert problem_of('{"trades": [{"price": 1e999999}]}') is ReplyProblem.CELL_NOT_TEXT


@pytest.mark.parametrize("escape", ["\\ud800", "\\udfff", "\\udc80abc"])
def test_text_with_a_lone_surrogate_is_not_valid_text(escape: str) -> None:
    """文字里有只写了一半的字符编码时，算不合法的文字。
    原因是「格子不是文字」。
    三组：`\ud800`、`\udfff`、`\udc80abc`。
    """
    text = '{"trades": [{"coin": "' + escape + '"}]}'

    assert problem_of(text) is ReplyProblem.CELL_NOT_TEXT


@pytest.mark.parametrize(
    "side", ["Buy", "BUY", "sell ", " buy", "买", "卖", "long", "short", "bought", "b", " "]
)
def test_a_side_other_than_the_three_words_is_not_read(side: str) -> None:
    """买卖方向不是 `buy`、`sell` 或空时，不读，原因是「方向不允许」，十一组。
    例如大写的 `Buy`、带空格的 `sell `、中文的「买」、`long`、单独一个空格。
    """
    assert problem_of(table({**FULL_ROW, "side": side})) is ReplyProblem.SIDE_NOT_ALLOWED


def test_one_bad_row_makes_the_whole_reply_unreadable() -> None:
    """有一行不合格，整个回复都读不出：前两行好，第三行的 `coin` 是数 5。"""
    assert problem_of(table(FULL_ROW, FULL_ROW, {"coin": 5})) is ReplyProblem.CELL_NOT_TEXT


def test_a_reply_longer_than_the_limit_is_not_parsed() -> None:
    """回复的字数超过上限 `MAX_REPLY_CHARACTERS`（100 万字）时，不读。
    刚好不超上限的读得出；超了的，原因是「太长」，连不是 JSON 的一长串方括号也一样。
    """
    long_but_fine = table({"opinion": "x" * (MAX_REPLY_CHARACTERS - 100)})
    too_long = table({"opinion": "x" * MAX_REPLY_CHARACTERS})

    assert len(long_but_fine) <= MAX_REPLY_CHARACTERS
    assert isinstance(read_reply(reply(long_but_fine)), ReplyRows)
    assert problem_of(too_long) is ReplyProblem.TOO_LONG
    assert problem_of("[" * (MAX_REPLY_CHARACTERS + 1)) is ReplyProblem.TOO_LONG
